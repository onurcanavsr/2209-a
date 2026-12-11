"""Faz 17: kişiselleştirilmiş öğrenme rotası (sihirbaz, plan, görevler, ölçümler, rapor, hatırlatma tercihleri).

Tüm uç noktalar girişlidir; tek istisna abonelikten çıkmadır (jeton ile). ROADMAP_ENABLED=false iken hepsi 404 döner.
Ölçüm verisi yalnızca sunucuda yazılır (RLS: kullanıcı yalnızca okur); görev tamamlanması sunucu kanıtına dayanır."""
import asyncio
import logging
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from statistics import mean
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from ..auth import CurrentUser, get_current_user
from ..config import get_settings
from ..i18n import Lang, get_lang
from ..llm import model_name
from ..quiz import QuizParseError, build_prompt as quiz_prompt, grade, parse_quiz, public_questions
from ..quiz import SYSTEMS as QUIZ_SYSTEMS
from ..roadmap import metrics, planner as pl, service, topics as tp, verify
from ..store import get_store
from .summaries import _owned_doc, llm_factory

log = logging.getLogger(__name__)


def _enabled():
    if not get_settings().roadmap_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bulunamadı")


router = APIRouter(prefix="/api", tags=["öğrenme rotası"], dependencies=[Depends(_enabled)])
public_router = APIRouter(prefix="/api", tags=["öğrenme rotası"])   # girişsiz: yalnızca abonelikten çıkma

GENERATE_TIMEOUT = 90
ATTEMPTS = 2
INFLIGHT_TTL = 180
_inflight: dict[tuple, float] = {}
_topic_cache: dict[tuple, tuple[float, dict]] = {}
TOPIC_CACHE_TTL = 6 * 3600
TOOLS = ("summary", "qa", "cards", "quiz", "audio")
MAX_START_AHEAD = 30
MAX_SPAN = 180


# ------------------------------------------------------------------------------------------------ yardımcılar
def _uuid(value: str, msg: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, msg)


def _pub(row: dict | None, *drop: str) -> dict | None:
    if row is None:
        return None
    return {k: v for k, v in row.items() if k not in ("user_id", *drop)}


def _eq(v) -> str:
    return f"eq.{v}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _today(store, user_id: str) -> tuple[date, dict]:
    prefs = await service.get_prefs(store, user_id)
    return service.local_today(_now(), prefs.get("timezone")), prefs


async def _roadmap(store, user_id: str, rid: str) -> dict:
    rows = await store.rm_select("roadmaps", user_id, {"id": _eq(_uuid(rid, "Rota bulunamadı"))})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rota bulunamadı")
    return rows[0]


async def _task(store, user_id: str, tid: str) -> dict:
    rows = await store.rm_select("roadmap_tasks", user_id, {"id": _eq(_uuid(tid, "Görev bulunamadı"))})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görev bulunamadı")
    return rows[0]


def _plan_error(e: pl.PlanError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


def _feasibility(res: pl.PlanResult, daily: int) -> dict:
    return {"coverage": res.coverage, "needed_minutes": res.needed_minutes, "recommended_minutes": res.recommended_minutes,
            "deferred_topics": res.deferred_topics, "study_days": res.study_day_count, "daily_minutes": daily}


# ------------------------------------------------------------------------------------------------ tercihler
class PrefsIn(BaseModel):
    timezone: str | None = Field(None, max_length=64)
    lang: Literal["tr", "en"] | None = None
    reminder_mode: Literal["off", "missed", "daily"] | None = None
    reminder_hour: int | None = Field(None, ge=6, le=22)
    max_reminders_per_week: int | None = Field(None, ge=0, le=7)
    research_consent: bool | None = None


def _prefs_out(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in ("user_id", "unsubscribe_token")}


@router.get("/study-prefs")
async def get_study_prefs(user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    return _prefs_out(await service.get_prefs(store, user.id))


@router.put("/study-prefs")
async def put_study_prefs(body: PrefsIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    cur = await service.get_prefs(store, user.id)
    values = body.model_dump(exclude_none=True)
    if "timezone" in values:
        try:
            ZoneInfo(values["timezone"])
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Geçersiz saat dilimi")
    if "research_consent" in values:
        if values["research_consent"] and not cur.get("research_consent"):
            values["research_consent_at"] = _now().isoformat()
            values["consent_version"] = get_settings().research_consent_version
        elif not values["research_consent"]:
            values["research_consent_at"] = None      # onay geri çekildi: sonraki dışa aktarımlarda görünmez
    values["updated_at"] = _now().isoformat()
    rows = await store.rm_update("study_prefs", user.id, {}, values)
    return _prefs_out(rows[0] if rows else {**cur, **values})


class UnsubIn(BaseModel):
    token: str | None = None


@public_router.post("/reminders/unsubscribe")
async def unsubscribe(body: UnsubIn | None = None, t: str | None = Query(None, max_length=64), store=Depends(get_store)):
    """Girişsiz, tek tıkla: jeton ile yalnızca reminder_mode='off' yapar (e-postadaki RFC 8058 bağlantısı da bunu çağırır)."""
    raw = t or (body.token if body else None) or ""
    try:
        token = str(uuid.UUID(raw))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bağlantı geçersiz")
    if not await store.unsubscribe_by_token(token):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bağlantı geçersiz")
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ konu çıkarma
class TopicsPreviewIn(BaseModel):
    document_id: str


@router.post("/roadmaps/topics-preview")
async def topics_preview(body: TopicsPreviewIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                         llm=Depends(llm_factory), lang: Lang = Depends(get_lang)):
    doc = await _owned_doc(store, body.document_id, user.id)
    if doc["status"] != "ready" or not doc.get("raw_text"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Belge henüz hazır değil veya metni çıkarılamadı.")
    key = (user.id, doc["id"], lang, len(doc["raw_text"]))
    hit = _topic_cache.get(key)
    if hit and time.monotonic() - hit[0] < TOPIC_CACHE_TTL:
        return {**hit[1], "cached": True}
    s = get_settings()
    since = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    if await store.count_actions_since(user.id, "roadmap_topics", since) >= s.daily_roadmap_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Günlük konu çıkarma sınırına ({s.daily_roadmap_limit}) ulaştınız. Yarın tekrar deneyin.")
    lock = ("topics", user.id, doc["id"])
    if time.monotonic() - _inflight.get(lock, -INFLIGHT_TTL) < INFLIGHT_TTL:
        raise HTTPException(status.HTTP_409_CONFLICT, "Konular zaten çıkarılıyor, lütfen bekleyin.")
    _inflight[lock] = time.monotonic()
    try:
        source, n_pages = tp.source_with_pages(doc)
        await store.log_usage(user.id, "roadmap_topics", len(source))
        prompt = tp.build_prompt(doc["title"], source, lang)
        topics = None
        for attempt in range(ATTEMPTS):
            try:
                raw = await asyncio.wait_for(llm("fast").complete(tp.SYSTEMS[lang], prompt, max_tokens=2500), GENERATE_TIMEOUT)
                topics = tp.parse_topics(raw, n_pages)
                break
            except QuizParseError as e:
                log.warning("Konu çıktısı geçersiz (deneme %d, %s): %s", attempt + 1, doc["id"], e)
            except asyncio.TimeoutError:
                log.warning("Konu çıkarma zaman aşımı (%s)", doc["id"])
                break
            except Exception:
                log.exception("Konu çıkarma hatası (%s)", doc["id"])
                break
        if not topics:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Konular şu anda çıkarılamadı. Lütfen biraz sonra tekrar deneyin.")
        out = {"topics": topics, "page_count": n_pages, "model": model_name("fast")}
        if len(_topic_cache) > 256:
            _topic_cache.clear()
        _topic_cache[key] = (time.monotonic(), out)
        return {**out, "cached": False}
    finally:
        _inflight.pop(lock, None)


# ------------------------------------------------------------------------------------------------ rota oluşturma
class TopicIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field("", max_length=400)
    page_from: int | None = Field(None, ge=1, le=5000)
    page_to: int | None = Field(None, ge=1, le=5000)
    weight: float = Field(0.0, ge=0, le=1)
    is_focus: bool = False
    prereq_positions: list[int] = Field(default_factory=list, max_length=15)


class RoadmapIn(BaseModel):
    document_id: str
    title: str | None = Field(None, max_length=120)
    start_date: date | None = None
    exam_date: date
    study_days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7], min_length=1, max_length=7)
    daily_minutes: int = Field(45, ge=10, le=600)
    target_score: int = Field(70, ge=40, le=100)
    level: Literal["easy", "medium", "hard"] = "medium"
    preferred_tools: list[str] = Field(default_factory=lambda: ["summary", "qa", "cards", "quiz"], min_length=2, max_length=5)
    pretest_questions: int = Field(15, ge=10, le=30)
    retention_days: list[int] = Field(default_factory=lambda: [7, 30], max_length=2)
    topics: list[TopicIn] = Field(min_length=1, max_length=tp.MAX_TOPICS)

    @field_validator("study_days")
    @classmethod
    def _days(cls, v):
        if any(not 1 <= d <= 7 for d in v):
            raise ValueError("Çalışma günü 1-7 olmalı")
        return sorted(set(v))

    @field_validator("preferred_tools")
    @classmethod
    def _tools(cls, v):
        v = [t for t in dict.fromkeys(v)]
        if any(t not in TOOLS for t in v) or len(v) < 2:
            raise ValueError("En az iki geçerli araç seçin")
        return v

    @field_validator("retention_days")
    @classmethod
    def _ret(cls, v):
        if any(not 7 <= d <= 30 for d in v):
            raise ValueError("Kalıcılık günü 7-30 arasında olmalı")
        return sorted(set(v))


def _topic_rows(user_id: str, rid: str, topics: list[TopicIn]) -> list[dict]:
    total = sum(t.weight for t in topics) or 0.0
    rows = []
    for i, t in enumerate(topics, 1):
        w = (t.weight / total) if total > 0 else 1.0 / len(topics)
        pf, pt = t.page_from, t.page_to
        if pf and (pt is None or pt < pf):
            pt = pf
        if not pf:
            pt = None
        rows.append({"roadmap_id": rid, "user_id": user_id, "position": i, "title": t.title.strip()[:120],
                     "summary": t.summary.strip()[:400], "page_from": pf, "page_to": pt, "weight": round(w, 4),
                     "is_focus": t.is_focus, "mastery": 0.5,
                     "prereq_positions": sorted({p for p in t.prereq_positions if 1 <= p < i})})
    return rows


def _check_dates(start: date, exam: date, today: date) -> None:
    if start < today:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Başlangıç tarihi geçmişte olamaz")
    if start > today + timedelta(days=MAX_START_AHEAD):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Başlangıç tarihi bugünden en çok 30 gün sonra olabilir")
    if exam <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi başlangıç tarihinden sonra olmalı")
    if exam > start + timedelta(days=MAX_SPAN):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi başlangıçtan en çok 180 gün sonra olabilir")


def _dry_run(roadmap: dict, topic_rows: list[dict], today: date) -> pl.PlanResult:
    start = max(today, service._d(roadmap["start_date"]))
    return pl.plan_roadmap(service.plan_input(roadmap, service.planner_topics(topic_rows), start))


@router.post("/roadmaps", status_code=status.HTTP_201_CREATED)
async def create_roadmap(body: RoadmapIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    doc = await _owned_doc(store, body.document_id, user.id)
    if doc["status"] != "ready" or not doc.get("raw_text"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Belge henüz hazır değil veya metni çıkarılamadı.")
    today, _ = await _today(store, user.id)
    start = body.start_date or today
    _check_dates(start, body.exam_date, today)
    live = await store.rm_select("roadmaps", user.id, {"document_id": _eq(doc["id"]), "status": "in.(draft,pretest,active)"})
    if live:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu belge için devam eden bir rota zaten var")
    row = {"user_id": user.id, "document_id": doc["id"], "title": (body.title or doc["title"])[:120], "status": "draft",
           "start_date": start.isoformat(), "exam_date": body.exam_date.isoformat(), "study_days": body.study_days,
           "daily_minutes": body.daily_minutes, "target_score": body.target_score, "level": body.level,
           "preferred_tools": body.preferred_tools, "pretest_questions": body.pretest_questions,
           "retention_days": body.retention_days}
    trows = _topic_rows(user.id, "", body.topics)
    try:   # kaydetmeden önce uygulanabilirlik: hiç plan çıkmıyorsa rota oluşturulmaz
        feas = _dry_run({**row, "id": "dry"}, trows, today)
    except pl.PlanError as e:
        raise _plan_error(e)
    created = (await store.rm_insert("roadmaps", [row]))[0]
    for r in trows:
        r["roadmap_id"] = created["id"]
    await store.rm_insert("roadmap_topics", trows)
    return {"roadmap": _pub(created), "topics": [_pub(r) for r in trows], "feasibility": _feasibility(feas, body.daily_minutes)}


@router.get("/roadmaps")
async def list_roadmaps(user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rms = await store.rm_select("roadmaps", user.id, order="created_at.desc", limit=50)
    stages = await store.rm_select("roadmap_stages", user.id, select="roadmap_id,status,kind", limit=2000)
    out = []
    for r in rms:
        mine = [s for s in stages if s["roadmap_id"] == r["id"] and s["kind"] != "retention"]
        out.append({**_pub(r), "stages_total": len(mine), "stages_done": sum(s["status"] == "done" for s in mine)})
    return out


def _stage_pub(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "stage_no", "scheduled_date", "kind", "status", "planned_minutes", "topic_positions", "completed_at")}


@router.get("/roadmaps/{rid}")
async def get_roadmap(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    today, _ = await _today(store, user.id)
    stages = await store.rm_select("roadmap_stages", user.id, {"roadmap_id": _eq(rm["id"])}, order="stage_no.asc")
    topics = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])}, order="position.asc")
    ass = await store.rm_select("assessments", user.id, {"roadmap_id": _eq(rm["id"])},
                                select="id,kind,offset_days,scheduled_for,score,total,completed_at,topic_scores")
    near = [s["id"] for s in stages if abs((service._d(s["scheduled_date"]) - today).days) <= 2]
    tasks = (await store.rm_select("roadmap_tasks", user.id, {"stage_id": "in.(" + ",".join(near) + ")"},
                                   order="position.asc")) if near else []
    today_stage = next((s["stage_no"] for s in stages if service._d(s["scheduled_date"]) == today), None)
    return {"roadmap": _pub(rm), "today": today.isoformat(), "today_stage": today_stage,
            "stages": [_stage_pub(s) for s in stages], "topics": [_pub(t) for t in topics],
            "assessments": [_pub(a) for a in ass], "tasks": [_pub(t) for t in tasks]}


@router.get("/roadmaps/{rid}/stages/{n}")
async def get_stage(rid: str, n: int, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    rows = await store.rm_select("roadmap_stages", user.id, {"roadmap_id": _eq(rm["id"]), "stage_no": _eq(n)})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aşama bulunamadı")
    tasks = await store.rm_select("roadmap_tasks", user.id, {"stage_id": _eq(rows[0]["id"])}, order="position.asc")
    return {"stage": _stage_pub(rows[0]), "tasks": [_pub(t) for t in tasks]}


class RoadmapPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    exam_date: date | None = None
    study_days: list[int] | None = Field(None, min_length=1, max_length=7)
    daily_minutes: int | None = Field(None, ge=10, le=600)
    target_score: int | None = Field(None, ge=40, le=100)
    level: Literal["easy", "medium", "hard"] | None = None
    preferred_tools: list[str] | None = Field(None, min_length=2, max_length=5)
    retention_days: list[int] | None = Field(None, max_length=2)
    focus_positions: list[int] | None = Field(None, max_length=tp.MAX_TOPICS)

    @field_validator("study_days")
    @classmethod
    def _days(cls, v):
        if v is not None and any(not 1 <= d <= 7 for d in v):
            raise ValueError("Çalışma günü 1-7 olmalı")
        return sorted(set(v)) if v else v

    @field_validator("preferred_tools")
    @classmethod
    def _tools(cls, v):
        if v is None:
            return v
        v = list(dict.fromkeys(v))
        if any(t not in TOOLS for t in v) or len(v) < 2:
            raise ValueError("En az iki geçerli araç seçin")
        return v

    @field_validator("retention_days")
    @classmethod
    def _ret(cls, v):
        if v is not None and any(not 7 <= d <= 30 for d in v):
            raise ValueError("Kalıcılık günü 7-30 arasında olmalı")
        return sorted(set(v)) if v is not None else v


PLAN_FIELDS = ("exam_date", "study_days", "daily_minutes", "target_score", "level", "preferred_tools", "retention_days")


@router.patch("/roadmaps/{rid}")
async def patch_roadmap(rid: str, body: RoadmapPatch, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    if rm["status"] in ("completed", "archived"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Tamamlanan rota değiştirilemez")
    today, _ = await _today(store, user.id)
    values = body.model_dump(exclude_none=True, exclude={"focus_positions"})
    if "exam_date" in values:
        start = service._d(rm["start_date"])
        if values["exam_date"] <= max(today, start):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi başlangıç tarihinden sonra olmalı")
        if values["exam_date"] > start + timedelta(days=MAX_SPAN):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi başlangıçtan en çok 180 gün sonra olabilir")
        values["exam_date"] = values["exam_date"].isoformat()
    plan_changed = any(k in values and values[k] != rm.get(k) for k in PLAN_FIELDS)
    if body.focus_positions is not None:
        focus = set(body.focus_positions)
        for t in await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])}):
            want = t["position"] in focus
            if want != t["is_focus"]:
                await store.rm_update("roadmap_topics", user.id, {"id": _eq(t["id"])}, {"is_focus": want})
                plan_changed = True
    if plan_changed:
        values["plan_version"] = int(rm["plan_version"]) + 1
    values["updated_at"] = _now().isoformat()
    upd = (await store.rm_update("roadmaps", user.id, {"id": _eq(rm["id"])}, values) or [{**rm, **values}])[0]
    feas = None
    if plan_changed and upd["status"] == "active":
        try:
            feas = _feasibility(await service.replan(store, user.id, upd, today), int(upd["daily_minutes"]))
        except pl.PlanError as e:
            await store.rm_update("roadmaps", user.id, {"id": _eq(rm["id"])},       # eski değerleri geri yükle
                                  {k: rm[k] for k in (*PLAN_FIELDS, "plan_version")})
            raise _plan_error(e)
    elif plan_changed:
        topics = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])})
        try:
            feas = _feasibility(_dry_run(upd, topics, today), int(upd["daily_minutes"]))
        except pl.PlanError as e:
            await store.rm_update("roadmaps", user.id, {"id": _eq(rm["id"])}, {k: rm[k] for k in (*PLAN_FIELDS, "plan_version")})
            raise _plan_error(e)
    fresh = (await store.rm_select("roadmaps", user.id, {"id": _eq(rm["id"])}))[0]
    return {"roadmap": _pub(fresh), "feasibility": feas}


@router.delete("/roadmaps/{rid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_roadmap(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    await store.rm_delete("roadmaps", user.id, {"id": _eq(rm["id"])})      # aşama, görev, ölçüm kayıtları cascade silinir


async def _activate(store, user_id: str, rm: dict, today: date) -> dict:
    """Ustalık değerleriyle planı üretip kaydeder ve rotayı etkinleştirir."""
    topics = await store.rm_select("roadmap_topics", user_id, {"roadmap_id": _eq(rm["id"])}, order="position.asc")
    start = max(today, service._d(rm["start_date"]))
    try:
        res = pl.plan_roadmap(service.plan_input(rm, service.planner_topics(topics), start))
    except pl.PlanError as e:
        raise _plan_error(e)
    await store.rm_delete("roadmap_stages", user_id, {"roadmap_id": _eq(rm["id"])})
    await service.persist_plan(store, user_id, rm, res)
    await store.rm_update("roadmaps", user_id, {"id": _eq(rm["id"])}, {"status": "active", "updated_at": _now().isoformat()})
    return _feasibility(res, int(rm["daily_minutes"]))


@router.post("/roadmaps/{rid}/activate")
async def activate_roadmap(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Ön testi atla: tüm konular 0,5 ustalıkla sayılır, plan hemen kurulur (rapora ön test olmadan girer)."""
    rm = await _roadmap(store, user.id, rid)
    if rm["status"] not in ("draft", "pretest"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Rota zaten etkin")
    today, _ = await _today(store, user.id)
    return {"feasibility": await _activate(store, user.id, rm, today)}


# ------------------------------------------------------------------------------------------------ ölçümler
class AnswersIn(BaseModel):
    answers: list[int | None] = Field(max_length=30)


def _assess_public(a: dict) -> dict:
    return {"id": a["id"], "kind": a["kind"], "offset_days": a["offset_days"], "total": len(a.get("questions") or []),
            "questions": public_questions(a["questions"])}


async def _find_assessment(store, user_id: str, rm: dict, kind: str, offset: int) -> dict | None:
    rows = await store.rm_select("assessments", user_id, {"roadmap_id": _eq(rm["id"]), "kind": _eq(kind), "offset_days": _eq(offset)})
    return rows[0] if rows else None


@router.post("/roadmaps/{rid}/assessments/{kind}/start")
async def start_assessment(rid: str, kind: Literal["pre", "post", "retention"], offset_days: int = Query(0, ge=0, le=30),
                           user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                           llm=Depends(llm_factory), lang: Lang = Depends(get_lang)):
    rm = await _roadmap(store, user.id, rid)
    today, _ = await _today(store, user.id)
    if kind == "pre":
        offset_days = 0
        if rm["status"] not in ("draft", "pretest"):
            raise HTTPException(status.HTTP_409_CONFLICT, "Ön test yalnızca rota başlamadan önce çözülebilir")
    elif rm["status"] != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce ön testi tamamlayın ya da atlayın")
    if kind == "post":
        offset_days = 0
    if kind == "retention" and offset_days not in [int(x) for x in rm["retention_days"]]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ölçüm bulunamadı")
    a = await _find_assessment(store, user.id, rm, kind, offset_days)
    if a is None and kind == "pre":
        a = (await store.rm_insert("assessments", [{"roadmap_id": rm["id"], "user_id": user.id, "kind": "pre",
                                                    "offset_days": 0, "scheduled_for": today.isoformat()}]))[0]
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ölçüm bulunamadı")
    if a.get("completed_at"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm zaten tamamlandı")
    if kind == "retention" and service._d(a["scheduled_for"]) > today:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm henüz açılmadı")
    if a.get("questions"):                       # yarım kalan ölçüm: aynı sorularla devam
        return _assess_public(a)

    doc = await _owned_doc(store, rm["document_id"], user.id)
    topics = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])}, order="position.asc")
    n = int(rm["pretest_questions"]) if kind != "retention" else max(5, -(-int(rm["pretest_questions"]) * 2 // 3))
    dist = tp.distribute(n, topics)
    previous = await store.rm_select("assessments", user.id, {"roadmap_id": _eq(rm["id"]), "questions": "not.is.null"},
                                     select="questions")
    avoid = [q["question"] for p in previous for q in (p.get("questions") or [])]      # paralel form: aynı soru yok
    lock = ("assess", user.id, rm["id"], kind, offset_days)
    if time.monotonic() - _inflight.get(lock, -INFLIGHT_TTL) < INFLIGHT_TTL:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ölçüm testi zaten hazırlanıyor, lütfen bekleyin.")
    _inflight[lock] = time.monotonic()
    try:
        source = tp.assessment_source(doc, topics)
        await store.log_usage(user.id, "quiz", len(source))     # maliyet tahmini test üretimiyle aynı
        prompt = quiz_prompt(doc["title"], doc["raw_text"], n, rm["level"], lang, topics=dist, avoid=avoid, source=source)
        questions = None
        for attempt in range(ATTEMPTS):
            try:
                raw = await asyncio.wait_for(llm("main").complete(QUIZ_SYSTEMS[lang], prompt, max_tokens=7000), GENERATE_TIMEOUT)
                questions = parse_quiz(raw, n, lang=lang, n_topics=len(topics))
                break
            except QuizParseError as e:
                log.warning("Ölçüm testi çıktısı geçersiz (deneme %d, %s): %s", attempt + 1, rm["id"], e)
            except asyncio.TimeoutError:
                break
            except Exception:
                log.exception("Ölçüm testi üretim hatası (%s)", rm["id"])
                break
        if not questions:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Ölçüm testi şu anda hazırlanamadı. Lütfen biraz sonra tekrar deneyin.")
        rows = await store.rm_update("assessments", user.id, {"id": _eq(a["id"])},
                                     {"questions": questions, "started_at": _now().isoformat()})
        if kind == "pre":
            await store.rm_update("roadmaps", user.id, {"id": _eq(rm["id"])}, {"status": "pretest"})
        return _assess_public(rows[0] if rows else {**a, "questions": questions})
    finally:
        _inflight.pop(lock, None)


@router.post("/roadmaps/{rid}/assessments/{kind}/complete")
async def complete_assessment(rid: str, kind: Literal["pre", "post", "retention"], body: AnswersIn,
                              offset_days: int = Query(0, ge=0, le=30), user: CurrentUser = Depends(get_current_user),
                              store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    offset = offset_days if kind == "retention" else 0
    a = await _find_assessment(store, user.id, rm, kind, offset)
    if a is None or not a.get("questions"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ölçüm testi henüz başlatılmadı")
    if a.get("completed_at"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm zaten tamamlandı")
    qs = a["questions"]
    if len(body.answers) != len(qs):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{len(qs)} sorunun hepsi için bir yanıt gönderilmeli (boş için null).")
    if any(x is not None and not 0 <= x < 4 for x in body.answers):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Geçersiz şık numarası.")
    result = grade(qs, body.answers)
    scores = metrics.topic_scores(qs, body.answers)
    await store.rm_update("assessments", user.id, {"id": _eq(a["id"])}, {
        "score": result["score"], "total": result["total"], "topic_scores": scores, "answers": body.answers,
        "completed_at": _now().isoformat()})
    topics = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])})
    for t in topics:                                    # ustalık: ön testte doğrudan, sonrakilerde eski değerle harmanlı
        sc = scores.get(str(t["position"]))
        if not sc:
            continue
        m = (metrics.mastery_from(sc["correct"], sc["total"]) if kind == "pre"
             else metrics.mastery_after(float(t["mastery"]), sc["correct"], sc["total"]))
        await store.rm_update("roadmap_topics", user.id, {"id": _eq(t["id"])}, {"mastery": m})
    cards = await service.make_error_cards(store, user.id, rm, qs, body.answers)
    out = {**result, "topic_scores": scores, "error_cards": cards, "pct": metrics.pct(result["score"], result["total"])}
    if kind == "pre":
        today, _ = await _today(store, user.id)
        out["feasibility"] = await _activate(store, user.id, (await _roadmap(store, user.id, rid)), today)
    else:
        tasks = await store.rm_select("roadmap_tasks", user.id, {"roadmap_id": _eq(rm["id"]), "tool": _eq("assessment"),
                                                                  "status": _eq("todo")})
        for t in tasks:
            p = t.get("params") or {}
            if p.get("kind") == kind and int(p.get("offset_days", 0)) == offset:
                done = await service.complete_task(store, user.id, rm, t, {"score": result["score"], "total": result["total"]})
                out["moved_to"] = done and done["moved_to"]
        out["roadmap_completed"] = await service.maybe_complete_roadmap(store, user.id, rm)
    return out


# ------------------------------------------------------------------------------------------------ bugün ve görevler
@router.get("/roadmaps/{rid}/today")
async def today_view(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    today, _ = await _today(store, user.id)
    stages = await store.rm_select("roadmap_stages", user.id, {"roadmap_id": _eq(rm["id"])}, order="stage_no.asc")
    cur = next((s for s in stages if service._d(s["scheduled_date"]) == today), None)
    upcoming = next((s for s in stages if service._d(s["scheduled_date"]) > today and s["status"] == "open"), None)
    tasks = (await store.rm_select("roadmap_tasks", user.id, {"stage_id": _eq(cur["id"])}, order="position.asc")) if cur else []
    missed = await store.rm_count("roadmap_tasks", user.id, {"roadmap_id": _eq(rm["id"]), "status": _eq("todo"), "required": "eq.true",
                                                            "stage_id": "in.(" + ",".join(s["id"] for s in stages if s["status"] == "missed") + ")"}
                                  ) if any(s["status"] == "missed" for s in stages) else 0
    due = len(await store.due_cards(user.id, rm["id"], _now(), limit=50)) if rm["status"] == "active" else 0
    return {"date": today.isoformat(), "stage": _stage_pub(cur) if cur else None, "tasks": [_pub(t) for t in tasks],
            "next_stage": _stage_pub(upcoming) if upcoming else None, "missed_tasks": missed, "due_cards": due,
            "character_stage": rm["character_stage"]}


async def _task_context(store, user_id: str, tid: str):
    task = await _task(store, user_id, tid)
    rm = await _roadmap(store, user_id, task["roadmap_id"])
    stages = await store.rm_select("roadmap_stages", user_id, {"id": _eq(task["stage_id"])})
    return task, rm, (stages[0] if stages else {})


@router.post("/roadmap-tasks/{tid}/start")
async def start_task(tid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Görev ekranı açılınca çağrılır: sayaçlar bu andan sonraki etkinliği sayar. Süre ölçümü için de başlangıç damgasıdır."""
    task, rm, _ = await _task_context(store, user.id, tid)
    ev = dict(task.get("evidence") or {})
    if "started_at" not in ev:
        ev["started_at"] = _now().isoformat()
        await store.rm_update("roadmap_tasks", user.id, {"id": _eq(task["id"])}, {"evidence": ev})
    return {"id": task["id"], "status": task["status"], "started_at": ev["started_at"]}


@router.post("/roadmap-tasks/{tid}/check")
async def check_task(tid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    task, rm, stage = await _task_context(store, user.id, tid)
    if task["status"] == "done":
        return {"done": True, "progress": [1, 1], "moved_to": None}
    if task["tool"] not in verify.VERIFIABLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu görev bu şekilde tamamlanamaz")
    res = await verify.collect(store, user.id, task, rm, stage)
    out = {"done": res["ok"], "progress": list(res["progress"]), "moved_to": None, "evidence": res["evidence"], "cards_made": 0}
    if res["ok"]:
        if task["tool"] == "quiz" and res.get("attempts"):
            att = res["attempts"][0]                      # en son deneme: yanlışlardan hata kartı
            quiz = await store.get_quiz(att["quiz_id"], user.id)
            if quiz:
                out["cards_made"] = await service.make_error_cards(store, user.id, rm, quiz["questions"], att["answers"],
                                                                   task.get("topic_position"))
        fin = await service.complete_task(store, user.id, rm, task, res["evidence"])
        out["moved_to"] = fin["moved_to"] if fin else None
        out["stage_done"] = bool(fin)
    return out


@router.post("/roadmap-tasks/{tid}/self-complete")
async def self_complete(tid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Doğrulanamayan görevler (dinleme, okuma, not): kullanıcı beyanı + en az süre."""
    task, rm, _ = await _task_context(store, user.id, tid)
    if task["status"] == "done":
        return {"done": True, "moved_to": None}
    if task["tool"] not in verify.SELF_COMPLETE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu görev bu şekilde tamamlanamaz")
    started = verify.started_at(task, None)
    elapsed = (_now() - started).total_seconds()
    if "started_at" not in (task.get("evidence") or {}) or elapsed < verify.min_seconds(int(task["minutes"])):
        raise HTTPException(status.HTTP_409_CONFLICT, "Görevi tamamlamak için biraz daha çalışmanız gerekiyor")
    fin = await service.complete_task(store, user.id, rm, task, {"self_reported": True, "elapsed_s": int(elapsed)})
    return {"done": True, "moved_to": fin["moved_to"] if fin else None, "stage_done": bool(fin)}


# ------------------------------------------------------------------------------------------------ rapor
@router.get("/roadmaps/{rid}/report")
async def report(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, rid)
    today, _ = await _today(store, user.id)
    ass = await store.rm_select("assessments", user.id, {"roadmap_id": _eq(rm["id"])})
    topics = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": _eq(rm["id"])}, order="position.asc")
    tasks = await store.rm_select("roadmap_tasks", user.id, {"roadmap_id": _eq(rm["id"])}, select="id,required,status,minutes,tool")
    stages = await store.rm_select("roadmap_stages", user.id, {"roadmap_id": _eq(rm["id"])}, select="scheduled_date,kind,status")

    def one(kind, off=0):
        return next((a for a in ass if a["kind"] == kind and a["offset_days"] == off and a.get("completed_at")), None)

    pre, post = one("pre"), one("post")
    pre_p = metrics.pct(pre["score"], pre["total"]) if pre else None
    post_p = metrics.pct(post["score"], post["total"]) if post else None
    ret = {}
    for d in rm["retention_days"]:
        a = one("retention", int(d))
        p = metrics.pct(a["score"], a["total"]) if a else None
        ret[str(d)] = {"pct": p, "ratio": metrics.retention_ratio(p, post_p)}
    heat = []
    for t in topics:
        k = str(t["position"])
        def tp_pct(a):
            sc = (a or {}).get("topic_scores", {}).get(k)
            return metrics.pct(sc["correct"], sc["total"]) if sc else None
        heat.append({"position": t["position"], "title": t["title"], "mastery": float(t["mastery"]),
                     "pre_pct": tp_pct(pre), "post_pct": tp_pct(post)})
    req = [t for t in tasks if t["required"] and t["status"] != "skipped"]
    done_req = sum(t["status"] == "done" for t in req)
    past = [s for s in stages if s["kind"] != "retention" and service._d(s["scheduled_date"]) <= today]
    act = await store.rm_select("user_daily_activity", user.id,
                                {"local_date": f"gte.{rm['start_date']}"}, select="local_date,study_minutes")
    window = {s["scheduled_date"] for s in past}
    return {"pre_pct": pre_p, "post_pct": post_p, "gain": None if pre_p is None or post_p is None else round(post_p - pre_p, 1),
            "hake_g": metrics.hake_g(pre_p, post_p), "retention": ret, "topics": heat,
            "adherence": metrics.adherence(done_req, len(req)),
            "active_days": sum(1 for a in act if str(a["local_date"]) in window), "study_days_so_far": len(window),
            "minutes_done": sum(t["minutes"] for t in tasks if t["status"] == "done"),
            "reviews": await store.rm_count("review_log", user.id, {"roadmap_id": _eq(rm["id"])}),
            "coverage": rm.get("coverage"), "status": rm["status"]}
