"""Faz 17: kişiselleştirilmiş öğrenme rotası (kullanıcı değişkenleri → ön test → dinamik plan → görevler →
aralıklı tekrar → son test / kalıcılık → rapor). Mevcut araçlar (özet, soru-cevap, kartlar, test) yeniden yazılmaz;
görevler onlara bağlanır ve tamamlanma sunucuda gerçek kayıtlardan doğrulanır."""
import asyncio
import csv
import io
import logging
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator, model_validator

from ..auth import CurrentUser, get_current_user, require_admin
from ..config import get_settings
from ..i18n import Lang, get_lang
from ..llm import model_name
from ..quiz import SYSTEMS, QuizParseError, build_prompt as quiz_prompt, grade, parse_quiz, public_questions
from ..roadmap import metrics, service as svc, srs, topics as topics_logic
from ..roadmap.planner import PlanError, plan_roadmap
from ..store import DuplicateError, get_store
from .summaries import _owned_doc, llm_factory

log = logging.getLogger(__name__)


def _enabled() -> None:
    if not get_settings().roadmap_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu özellik şu anda kapalı")


router = APIRouter(prefix="/api", tags=["rota"], dependencies=[Depends(_enabled)])
public_router = APIRouter(prefix="/api", tags=["rota"])      # girişsiz: yalnızca abonelikten çıkma

ToolName = Literal["summary", "qa", "cards", "audio", "quiz", "read"]
GRADE_NAMES = {"tekrar": 1, "zor": 3, "iyi": 4, "kolay": 5}
GENERATE_TIMEOUT = 90
MAX_QUIZZES_PER_DOC = 20
_inflight: dict[tuple[str, str], float] = {}


# ---------------------------------------------------------------------------------------------- modeller
class PrefsIn(BaseModel):
    timezone: str | None = Field(None, max_length=64)
    reminder_mode: Literal["off", "missed", "daily"] | None = None
    reminder_hour: int | None = Field(None, ge=6, le=22)
    max_reminders_per_week: int | None = Field(None, ge=0, le=7)
    research_consent: bool | None = None


class TopicIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field("", max_length=400)
    page_from: int | None = Field(None, ge=1)
    page_to: int | None = Field(None, ge=1)
    weight: float | None = Field(None, ge=0)
    is_focus: bool = False
    prereq: list[int] = Field(default_factory=list, max_length=12)


class RoadmapVars(BaseModel):
    """Kullanıcının seçtiği tüm değişkenler (sabit süre yok)."""
    start_date: date | None = None
    exam_date: date | None = None
    total_days: int | None = Field(None, ge=1, le=180)
    study_days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7], min_length=1, max_length=7)
    daily_minutes: int = Field(45, ge=10, le=600)
    target_score: int = Field(70, ge=40, le=100)
    level: Literal["easy", "medium", "hard"] = "medium"
    preferred_tools: list[ToolName] = Field(default_factory=lambda: ["summary", "qa", "cards", "quiz"], min_length=2)
    pretest_questions: int = Field(10, ge=5, le=15)
    retention_days: list[int] = Field(default_factory=lambda: [7, 30], max_length=2)

    @field_validator("study_days")
    @classmethod
    def _days(cls, v):
        if any(not 1 <= d <= 7 for d in v):
            raise ValueError("Çalışma günleri 1-7 olmalı")
        return sorted(set(v))

    @field_validator("retention_days")
    @classmethod
    def _ret(cls, v):
        if any(not 7 <= d <= 30 for d in v):
            raise ValueError("Kalıcılık günleri 7-30 olmalı")
        return sorted(set(v))

    @field_validator("preferred_tools")
    @classmethod
    def _tools(cls, v):
        out = list(dict.fromkeys(v))
        if len(out) < 2:
            raise ValueError("En az 2 araç seçin")
        return out


class RoadmapIn(RoadmapVars):
    document_id: str
    title: str | None = Field(None, max_length=120)
    topics: list[TopicIn] = Field(min_length=1, max_length=12)
    skip_pretest: bool = False

    @model_validator(mode="after")
    def _one_end(self):
        if self.exam_date is None and self.total_days is None:
            raise ValueError("Sınav tarihi ya da toplam gün sayısı gerekli")
        return self


class RoadmapPatch(BaseModel):
    title: str | None = Field(None, max_length=120)
    exam_date: date | None = None
    study_days: list[int] | None = Field(None, min_length=1, max_length=7)
    daily_minutes: int | None = Field(None, ge=10, le=600)
    target_score: int | None = Field(None, ge=40, le=100)
    level: Literal["easy", "medium", "hard"] | None = None
    preferred_tools: list[ToolName] | None = Field(None, min_length=2)
    retention_days: list[int] | None = Field(None, max_length=2)
    focus_topics: list[int] | None = None


class PreviewIn(RoadmapVars):
    topics: list[TopicIn] = Field(min_length=1, max_length=12)


class TopicsPreviewIn(BaseModel):
    document_id: str
    regenerate: bool = False


class AssessStartIn(BaseModel):
    offset_days: int = Field(0, ge=0, le=30)


class ReviewIn(BaseModel):
    card_id: str
    grade: int = Field(ge=0, le=5)


# ---------------------------------------------------------------------------------------------- yardımcılar
def _uuid(v: str, msg: str = "Rota bulunamadı") -> str:
    try:
        return str(uuid.UUID(v))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, msg)


async def _rm(store, rid: str, uid: str) -> dict:
    rows = await store.rm_select("roadmaps", {"id": svc.eq(_uuid(rid)), "user_id": svc.eq(uid), "limit": "1"})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rota bulunamadı")
    return rows[0]


async def _topics(store, rid: str) -> list[dict]:
    return await store.rm_select("roadmap_topics", {"roadmap_id": svc.eq(rid), "order": "position.asc"})


async def _today(store, uid: str) -> tuple[date, dict]:
    prefs = await svc.get_prefs(store, uid)
    return svc.local_today(prefs.get("timezone")), prefs


def _norm_vars(v: RoadmapVars, today: date) -> dict:
    start = v.start_date or today
    exam = v.exam_date or (start + timedelta(days=v.total_days or 1))
    if exam <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi başlangıçtan sonra olmalı")
    if (exam - start).days > 180:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Rota en fazla 180 gün olabilir")
    return {"start_date": start.isoformat(), "exam_date": exam.isoformat(), "study_days": v.study_days,
            "daily_minutes": v.daily_minutes, "target_score": v.target_score, "level": v.level,
            "preferred_tools": v.preferred_tools, "pretest_questions": v.pretest_questions,
            "retention_days": v.retention_days}


def _topic_rows(items: list[TopicIn]) -> list[dict]:
    raw = [{"position": i + 1, "title": t.title.strip(), "summary": t.summary.strip(), "page_from": t.page_from,
            "page_to": t.page_to, "prereq": [p for p in t.prereq if 1 <= p <= i], "is_focus": t.is_focus,
            "weight": t.weight} for i, t in enumerate(items)]
    explicit = all(r["weight"] is not None and r["weight"] > 0 for r in raw)
    if not explicit:
        topics_logic.with_weights(raw)
    else:
        tot = sum(r["weight"] for r in raw)
        for r in raw:
            r["weight"] = round(r["weight"] / tot, 4)
    return raw


def _plan_summary(plan) -> dict:
    return {"stage_count": plan.study_day_count, "coverage": plan.coverage,
            "recommended_minutes": plan.recommended_minutes, "skipped_topics": plan.skipped_topics,
            "total_minutes": sum(s.minutes for s in plan.stages if s.kind != "retention")}


def _preview(vars_: dict, topic_items: list[dict], today: date, pretest_done: bool = True):
    from ..roadmap.planner import PlanInput, Topic
    try:
        return plan_roadmap(PlanInput(
            start=max(date.fromisoformat(vars_["start_date"]), today), exam=date.fromisoformat(vars_["exam_date"]),
            study_days=set(vars_["study_days"]), daily_minutes=vars_["daily_minutes"], target=vars_["target_score"],
            level=vars_["level"], tools=list(vars_["preferred_tools"]),
            topics=[Topic(t["position"], t["title"], t["weight"], 0.5, bool(t.get("is_focus"))) for t in topic_items],
            pretest_done=pretest_done, retention_days=list(vars_["retention_days"])))
    except PlanError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen tarih aralığında çalışma günü yok") from e


async def _detail(store, rm: dict, today: date) -> dict:
    rid = rm["id"]
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": svc.eq(rid), "order": "stage_no.asc"})
    tasks = await store.rm_select("roadmap_tasks", {"roadmap_id": svc.eq(rid), "select": "stage_id,status,required,minutes"})
    cnt: dict[str, dict] = {}
    for t in tasks:
        c = cnt.setdefault(t["stage_id"], {"done": 0, "total": 0})
        c["total"] += 1
        c["done"] += 1 if t["status"] == "done" else 0
    assess = await store.rm_select("assessments", {"roadmap_id": svc.eq(rid), "order": "scheduled_for.asc"})
    return {
        "roadmap": rm, "today": today.isoformat(), "topics": await _topics(store, rid),
        "stages": [{"stage_no": s["stage_no"], "date": s["scheduled_date"], "kind": s["kind"], "status": s["status"],
                    "planned_minutes": s["planned_minutes"], "topic_positions": s["topic_positions"],
                    "tasks_done": cnt.get(s["id"], {}).get("done", 0), "tasks_total": cnt.get(s["id"], {}).get("total", 0)}
                   for s in stages],
        "assessments": [{"kind": a["kind"], "offset_days": a["offset_days"], "scheduled_for": a["scheduled_for"],
                         "completed": bool(a.get("completed_at")), "pct": metrics.pct(a.get("score"), a.get("total"))}
                        for a in assess],
    }


# ---------------------------------------------------------------------------------------------- tercihler
@router.get("/study-prefs")
async def get_study_prefs(user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    p = await svc.get_prefs(store, user.id)
    return {k: p.get(k) for k in ("timezone", "reminder_mode", "reminder_hour", "max_reminders_per_week",
                                  "research_consent", "research_consent_at", "consent_version")}


@router.put("/study-prefs")
async def put_study_prefs(body: PrefsIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    cur = await svc.ensure_prefs(store, user.id)
    values = {k: v for k, v in body.model_dump().items() if v is not None}
    if "timezone" in values:
        try:
            svc.ZoneInfo(values["timezone"])
        except Exception:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Geçersiz saat dilimi")
    if "research_consent" in values and values["research_consent"] != bool(cur.get("research_consent")):
        now = datetime.now(timezone.utc).isoformat()
        values.update({"research_consent_at": now if values["research_consent"] else None,
                       "consent_version": get_settings().research_consent_version if values["research_consent"] else None})
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    row = (await store.rm_update("study_prefs", {"user_id": svc.eq(user.id)}, values))[0]
    return {k: row.get(k) for k in ("timezone", "reminder_mode", "reminder_hour", "max_reminders_per_week",
                                    "research_consent", "research_consent_at", "consent_version")}


class UnsubIn(BaseModel):
    token: str = Field(min_length=8, max_length=64)


@public_router.post("/reminders/unsubscribe")
async def unsubscribe(body: UnsubIn, store=Depends(get_store)):
    """Girişsiz: e-postadaki bağlantıdan hatırlatmayı kapatır. Token tahmin edilemez (uuid4) ve yalnızca bunu yapabilir."""
    try:
        tok = str(uuid.UUID(body.token))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bağlantı geçersiz")
    rows = await store.rm_update("study_prefs", {"unsubscribe_token": svc.eq(tok)}, {"reminder_mode": "off"})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bağlantı geçersiz")
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- konu çıkarma
@router.post("/roadmaps/topics-preview")
async def topics_preview(body: TopicsPreviewIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                         llm=Depends(llm_factory), lang: Lang = Depends(get_lang)):
    doc = await _owned_doc(store, body.document_id, user.id)
    if doc["status"] != "ready" or not doc.get("raw_text"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Belge henüz hazır değil veya metni çıkarılamadı.")
    cached = await store.rm_select("roadmap_topic_cache", {"document_id": svc.eq(doc["id"]), "language": svc.eq(lang), "limit": "1"})
    if cached and not body.regenerate:
        return {"topics": cached[0]["topics"], "source": cached[0]["source"], "cached": True}
    s = get_settings()
    since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if await store.count_actions_since(user.id, "roadmap_topics", since) >= s.daily_roadmap_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Günlük konu çıkarma sınırına ({s.daily_roadmap_limit}) ulaştınız. Yarın tekrar deneyin.")
    await store.log_usage(user.id, "roadmap_topics", len(doc["raw_text"]))
    page_count = doc.get("page_count")
    topics_list, source = None, "ai"
    try:
        raw = await asyncio.wait_for(llm("fast").complete(
            topics_logic.SYSTEM[lang], topics_logic.build_prompt(doc["title"], doc["raw_text"], page_count, lang),
            max_tokens=2000), GENERATE_TIMEOUT)
        topics_list = topics_logic.parse_topics(raw, page_count)
    except (QuizParseError, asyncio.TimeoutError):
        log.warning("Konu çıkarma geçersiz/zaman aşımı (%s)", doc["id"])
    except Exception:
        log.exception("Konu çıkarma hatası (%s)", doc["id"])
    if not topics_list:
        topics_list, source = topics_logic.heuristic_topics(doc["title"], page_count, lang), "heuristic"
    await store.rm_insert("roadmap_topic_cache", {"document_id": doc["id"], "user_id": user.id, "language": lang,
                                                   "topics": topics_list, "source": source}, upsert_on="document_id,language")
    return {"topics": topics_list, "source": source, "cached": False}


# ---------------------------------------------------------------------------------------------- rota CRUD
@router.post("/roadmaps/preview")
async def preview(body: PreviewIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    today, _ = await _today(store, user.id)
    vars_ = _norm_vars(body, today)
    plan = _preview(vars_, _topic_rows(body.topics), today)
    return _plan_summary(plan)


@router.post("/roadmaps", status_code=status.HTTP_201_CREATED)
async def create_roadmap(body: RoadmapIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    doc = await _owned_doc(store, body.document_id, user.id)
    if doc["status"] != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "Belge henüz hazır değil veya metni çıkarılamadı.")
    today, prefs = await _today(store, user.id)
    vars_ = _norm_vars(body, today)
    topic_items = _topic_rows(body.topics)
    plan_preview = _preview(vars_, topic_items, today, pretest_done=True)     # tarih/gün hatası kayıttan önce yakalanır
    await svc.ensure_prefs(store, user.id)
    row = {"user_id": user.id, "document_id": doc["id"], "title": (body.title or doc["title"])[:120],
           "status": "active" if body.skip_pretest else "pretest", **vars_}
    try:
        rm = (await store.rm_insert("roadmaps", row))[0]
    except DuplicateError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu belge için zaten etkin bir rota var")
    await store.rm_insert("roadmap_topics", [
        {"roadmap_id": rm["id"], "user_id": user.id, "position": t["position"], "title": t["title"],
         "summary": t["summary"], "page_from": t["page_from"], "page_to": t["page_to"], "weight": t["weight"],
         "is_focus": t["is_focus"], "prereq_positions": t["prereq"]} for t in topic_items])
    if body.skip_pretest:
        await svc.build_initial_plan(store, rm, await _topics(store, rm["id"]), today, pretest_done=True)
    else:
        await store.rm_insert("assessments", {"roadmap_id": rm["id"], "user_id": user.id, "kind": "pre",
                                               "offset_days": 0, "scheduled_for": today.isoformat()})
    rm = await _rm(store, rm["id"], user.id)
    return {**(await _detail(store, rm, today)), "plan": _plan_summary(plan_preview)}


@router.get("/roadmaps")
async def list_roadmaps(user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rms = await store.rm_select("roadmaps", {"user_id": svc.eq(user.id), "order": "created_at.desc"})
    if not rms:
        return []
    stages = await store.rm_select("roadmap_stages", {"user_id": svc.eq(user.id), "select": "roadmap_id,status,kind"})
    out = []
    for r in rms:
        mine = [s for s in stages if s["roadmap_id"] == r["id"] and s["kind"] != "retention"]
        out.append({"id": r["id"], "title": r["title"], "status": r["status"], "document_id": r["document_id"],
                    "start_date": r["start_date"], "exam_date": r["exam_date"], "daily_minutes": r["daily_minutes"],
                    "character_stage": r["character_stage"], "stages_done": sum(1 for s in mine if s["status"] == "done"),
                    "stages_total": len(mine)})
    return out


@router.get("/roadmaps/{rid}")
async def get_roadmap(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    today, _ = await _today(store, user.id)
    await svc.sync_progress(store, rm, today)
    return await _detail(store, rm, today)


@router.patch("/roadmaps/{rid}")
async def patch_roadmap(rid: str, body: RoadmapPatch, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    today, _ = await _today(store, user.id)
    changes = {k: v for k, v in body.model_dump(exclude={"focus_topics"}).items() if v is not None}
    if "study_days" in changes:
        if any(not 1 <= d <= 7 for d in changes["study_days"]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Çalışma günleri 1-7 olmalı")
        changes["study_days"] = sorted(set(changes["study_days"]))
    if "retention_days" in changes:
        if any(not 7 <= d <= 30 for d in changes["retention_days"]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Kalıcılık günleri 7-30 olmalı")
        changes["retention_days"] = sorted(set(changes["retention_days"]))
    if "preferred_tools" in changes:
        changes["preferred_tools"] = list(dict.fromkeys(changes["preferred_tools"]))
    if "exam_date" in changes:
        ex = changes["exam_date"]
        if ex <= max(today, date.fromisoformat(rm["start_date"])) or (ex - date.fromisoformat(rm["start_date"])).days > 180:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sınav tarihi bugünden sonra olmalı (en fazla 180 gün)")
        changes["exam_date"] = ex.isoformat()
    if rm["status"] == "archived" or rm["status"] == "completed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Tamamlanmış rota değiştirilemez")
    topic_rows = await _topics(store, rm["id"])
    if body.focus_topics is not None:
        for t in topic_rows:
            want = t["position"] in body.focus_topics
            if bool(t["is_focus"]) != want:
                await store.rm_update("roadmap_topics", {"id": svc.eq(t["id"])}, {"is_focus": want})
                t["is_focus"] = want
    replan_needed = bool(set(changes) - {"title"}) or body.focus_topics is not None
    new_rm = {**rm, **changes}
    if replan_needed and rm["status"] == "active":
        try:                                    # önce planın kurulabildiğini doğrula; yazma sonra
            from ..roadmap.planner import available_days
            if not available_days(max(today, date.fromisoformat(rm["start_date"])), svc.as_date(new_rm["exam_date"]),
                                  {int(x) for x in new_rm["study_days"]}):
                raise PlanError("gün yok")
        except PlanError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen tarih aralığında çalışma günü yok")
    if changes:
        await store.rm_update("roadmaps", {"id": svc.eq(rm["id"])},
                              {**changes, "updated_at": datetime.now(timezone.utc).isoformat()})
    plan = None
    if replan_needed and rm["status"] == "active":
        try:
            plan = await svc.replan(store, new_rm, topic_rows, today)
        except PlanError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen tarih aralığında çalışma günü yok")
    rm = await _rm(store, rm["id"], user.id)
    out = await _detail(store, rm, today)
    if plan:
        out["plan"] = _plan_summary(plan)
    return out


@router.delete("/roadmaps/{rid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_roadmap(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    await store.rm_delete("roadmaps", {"id": svc.eq(rm["id"]), "user_id": svc.eq(user.id)})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _stage_with_tasks(store, rm: dict, stage: dict) -> dict:
    tasks = await store.rm_select("roadmap_tasks", {"stage_id": svc.eq(stage["id"]), "order": "position.asc"})
    return {"stage_no": stage["stage_no"], "date": stage["scheduled_date"], "kind": stage["kind"],
            "status": stage["status"], "planned_minutes": stage["planned_minutes"],
            "tasks": [{k: t.get(k) for k in ("id", "position", "tool", "topic_position", "minutes", "params", "goal",
                                             "required", "status", "moved_from_stage", "started_at")} for t in tasks]}


@router.get("/roadmaps/{rid}/stages/{no}")
async def get_stage(rid: str, no: int, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    rows = await store.rm_select("roadmap_stages", {"roadmap_id": svc.eq(rm["id"]), "stage_no": svc.eq(no), "limit": "1"})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aşama bulunamadı")
    return await _stage_with_tasks(store, rm, rows[0])


@router.get("/roadmaps/{rid}/today")
async def roadmap_today(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    today, _ = await _today(store, user.id)
    await svc.sync_progress(store, rm, today)
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": svc.eq(rm["id"]), "order": "stage_no.asc"})
    cur = next((s for s in stages if svc.as_date(s["scheduled_date"]) == today), None)
    nxt = next((s for s in stages if svc.as_date(s["scheduled_date"]) > today and s["status"] == "open"), None)
    return {"today": today.isoformat(), "is_study_day": cur is not None,
            "stage": await _stage_with_tasks(store, rm, cur) if cur else None,
            "next_stage": {"stage_no": nxt["stage_no"], "date": nxt["scheduled_date"], "kind": nxt["kind"]} if nxt else None}


# ---------------------------------------------------------------------------------------------- ölçümler
async def _assessment_row(store, rm: dict, kind: str, offset: int) -> dict | None:
    rows = await store.rm_select("assessments", {"roadmap_id": svc.eq(rm["id"]), "kind": svc.eq(kind),
                                                  "offset_days": svc.eq(offset), "limit": "1"})
    return rows[0] if rows else None


@router.post("/roadmaps/{rid}/assessments/{kind}/start")
async def start_assessment(rid: str, kind: Literal["pre", "post", "retention"], body: AssessStartIn | None = None,
                           user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                           llm=Depends(llm_factory), lang: Lang = Depends(get_lang)):
    body = body or AssessStartIn()
    rm = await _rm(store, rid, user.id)
    today, _ = await _today(store, user.id)
    offset = body.offset_days if kind == "retention" else 0
    a = await _assessment_row(store, rm, kind, offset)
    if kind == "pre" and rm["status"] != "pretest" and not a:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ön test bu rota için gerekli değil")
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ölçüm bulunamadı")
    if a.get("completed_at"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm zaten tamamlandı")
    if kind == "retention" and svc.as_date(a["scheduled_for"]) > today:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçümün zamanı henüz gelmedi")
    if kind == "post" and rm["status"] != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce ön testi tamamlayın")
    if a.get("quiz_id"):                         # yarım kalan ölçüm: aynı test yeniden verilir (soru değişmez)
        q = await store.get_quiz(a["quiz_id"], user.id)
        if q:
            return {"assessment_kind": kind, "offset_days": offset,
                    "quiz": {"id": q["id"], "question_count": q["question_count"], "questions": public_questions(q["questions"])}}
    doc = await _owned_doc(store, rm["document_id"], user.id)
    if doc["status"] != "ready" or not doc.get("raw_text"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Belge henüz hazır değil veya metni çıkarılamadı.")
    s = get_settings()
    since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if await store.count_actions_since(user.id, "quiz", since) >= s.daily_quiz_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Günlük test sınırına ({s.daily_quiz_limit}) ulaştınız. Yarın tekrar deneyin. "
                            "Daha önce hazırlanan testleri yine çözebilirsiniz.")
    if await store.count_quizzes(doc["id"], user.id) >= MAX_QUIZZES_PER_DOC:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Bu belge için en fazla {MAX_QUIZZES_PER_DOC} test saklanır. Yeni test için eskilerden birini silin.")
    key = (user.id, doc["id"])
    started = _inflight.get(key)
    if started is not None and time.monotonic() - started < 180:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu belge için test zaten hazırlanıyor, lütfen bekleyin.")
    _inflight[key] = time.monotonic()
    try:
        topic_rows = await _topics(store, rm["id"])
        numbered = [(t["position"], t["title"]) for t in topic_rows]
        avoid: list[str] = []
        if kind != "pre":
            for other in await store.rm_select("assessments", {"roadmap_id": svc.eq(rm["id"]), "quiz_id": "not.is.null"}):
                oq = await store.get_quiz(other["quiz_id"], user.id)
                avoid += [x["question"] for x in (oq or {}).get("questions", [])]
        count = rm["pretest_questions"]
        difficulty = rm["level"]
        await store.log_usage(user.id, "quiz", len(doc["raw_text"]))
        prompt = quiz_prompt(doc["title"], doc["raw_text"], count, difficulty, lang, topics=numbered, avoid=avoid)
        questions = None
        for attempt in range(2):
            try:
                raw = await asyncio.wait_for(llm("main").complete(SYSTEMS[lang], prompt, max_tokens=4500), GENERATE_TIMEOUT)
                questions = parse_quiz(raw, count, lang=lang, topic_numbers={p for p, _ in numbered})
                break
            except QuizParseError as e:
                log.warning("Ölçüm testi geçersiz (deneme %d): %s", attempt + 1, e)
            except asyncio.TimeoutError:
                break
            except Exception:
                log.exception("Ölçüm testi üretim hatası")
                break
        if not questions:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Test şu anda hazırlanamadı. Lütfen biraz sonra tekrar deneyin.")
        quiz = await store.create_quiz({"document_id": doc["id"], "user_id": user.id, "difficulty": difficulty,
                                        "question_count": len(questions), "questions": questions, "model": model_name("main")})
        await store.rm_update("assessments", {"id": svc.eq(a["id"])}, {"quiz_id": quiz["id"]})
        return {"assessment_kind": kind, "offset_days": offset,
                "quiz": {"id": quiz["id"], "question_count": quiz["question_count"], "questions": public_questions(quiz["questions"])}}
    finally:
        _inflight.pop(key, None)


@router.post("/roadmaps/{rid}/assessments/{kind}/complete")
async def complete_assessment(rid: str, kind: Literal["pre", "post", "retention"], body: AssessStartIn | None = None,
                              user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Testi /api/quizzes/{id}/attempts ile çözdükten sonra çağrılır; son denemeyi ölçüm olarak kaydeder."""
    body = body or AssessStartIn()
    rm = await _rm(store, rid, user.id)
    offset = body.offset_days if kind == "retention" else 0
    a = await _assessment_row(store, rm, kind, offset)
    if a is None or not a.get("quiz_id"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ölçüm bulunamadı")
    if a.get("completed_at"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm zaten tamamlandı")
    att = await store.rm_select("quiz_attempts", {"quiz_id": svc.eq(a["quiz_id"]), "user_id": svc.eq(user.id),
                                                   "order": "created_at.desc", "limit": "1"})
    if not att:
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce testi çözün")
    quiz = await store.get_quiz(a["quiz_id"], user.id)
    if not quiz:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Test bulunamadı")
    answers = att[0]["answers"]
    tscores = metrics.topic_scores(quiz["questions"], answers)
    now = datetime.now(timezone.utc).isoformat()
    await store.rm_update("assessments", {"id": svc.eq(a["id"])}, {
        "attempt_id": att[0]["id"], "score": att[0]["score"], "total": att[0]["total"],
        "topic_scores": tscores, "completed_at": now})
    # Ustalık güncelle (ön ve son testten): az sorulu konularda Laplace düzeltmesi
    if kind in ("pre", "post"):
        for t in await _topics(store, rm["id"]):
            ts = tscores.get(str(t["position"]))
            if ts:
                await store.rm_update("roadmap_topics", {"id": svc.eq(t["id"])},
                                      {"mastery": metrics.smoothed_mastery(ts["correct"], ts["total"])})
    cards = await svc.mistake_cards(store, user.id, rm["document_id"], quiz["questions"], answers)
    # Görevi tamamla
    for t in await store.rm_select("roadmap_tasks", {"roadmap_id": svc.eq(rm["id"]), "tool": "eq.assessment", "status": "eq.todo"}):
        p = t.get("params") or {}
        if p.get("kind") == kind and int(p.get("offset", 0)) == offset:
            await store.rm_update("roadmap_tasks", {"id": svc.eq(t["id"])}, {"status": "done", "completed_at": now,
                                                                              "evidence": {"assessment": kind}})
            await svc.finish_stage_if_done(store, rm, t["stage_id"])
    out = {"score": att[0]["score"], "total": att[0]["total"], "pct": metrics.pct(att[0]["score"], att[0]["total"]),
           "topic_scores": tscores, "mistake_cards": cards}
    today, _ = await _today(store, user.id)
    if kind == "pre" and rm["status"] == "pretest":
        topic_rows = await _topics(store, rm["id"])
        await store.rm_update("roadmaps", {"id": svc.eq(rm["id"])}, {"status": "active"})
        rm = await _rm(store, rm["id"], user.id)
        try:
            plan = await svc.build_initial_plan(store, rm, topic_rows, today, pretest_done=True)
        except PlanError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen tarih aralığında çalışma günü yok")
        out["plan"] = _plan_summary(plan)
    else:
        rm = await _rm(store, rm["id"], user.id)
        out["roadmap_completed"] = await svc.maybe_complete_roadmap(store, rm)
    return out


@router.post("/quizzes/{quiz_id}/mistake-cards")
async def quiz_mistake_cards(quiz_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Herhangi bir testin son denemesindeki yanlışlardan kart üretir (aralıklı tekrar kuyruğuna girer)."""
    q = await store.get_quiz(_uuid(quiz_id, "Test bulunamadı"), user.id)
    if not q:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Test bulunamadı")
    att = await store.rm_select("quiz_attempts", {"quiz_id": svc.eq(q["id"]), "user_id": svc.eq(user.id),
                                                   "order": "created_at.desc", "limit": "1"})
    if not att:
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce testi çözün")
    n = await svc.mistake_cards(store, user.id, q["document_id"], q["questions"], att[0]["answers"])
    return {"created": n}


# ---------------------------------------------------------------------------------------------- görevler
async def _task(store, task_id: str, uid: str) -> tuple[dict, dict, dict]:
    rows = await store.rm_select("roadmap_tasks", {"id": svc.eq(_uuid(task_id, "Görev bulunamadı")), "user_id": svc.eq(uid), "limit": "1"})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görev bulunamadı")
    t = rows[0]
    rm = await _rm(store, t["roadmap_id"], uid)
    stage = (await store.rm_select("roadmap_stages", {"id": svc.eq(t["stage_id"]), "limit": "1"}))[0]
    return t, rm, stage


@router.get("/roadmap-tasks/{task_id}")
async def get_task(task_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Belge ekranındaki görev şeridi için: görevin aracı, hedefi, durumu ve bağlı rota/belge."""
    t, rm, stage = await _task(store, task_id, user.id)
    topic = None
    if t.get("topic_position") is not None:
        rows = await store.rm_select("roadmap_topics", {"roadmap_id": svc.eq(rm["id"]), "position": svc.eq(t["topic_position"]), "limit": "1"})
        topic = rows[0]["title"] if rows else None
    return {**{k: t.get(k) for k in ("id", "tool", "minutes", "params", "goal", "required", "status", "started_at")},
            "topic_title": topic, "roadmap_id": rm["id"], "document_id": rm["document_id"], "stage_no": stage["stage_no"],
            "stage_date": stage["scheduled_date"]}


@router.post("/roadmap-tasks/{task_id}/start")
async def start_task(task_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    t, rm, stage = await _task(store, task_id, user.id)
    if not t.get("started_at"):
        now = datetime.now(timezone.utc).isoformat()
        t = (await store.rm_update("roadmap_tasks", {"id": svc.eq(t["id"])}, {"started_at": now}))[0]
    return {"id": t["id"], "started_at": t["started_at"]}


@router.post("/roadmap-tasks/{task_id}/check")
async def check_task(task_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                     lang: Lang = Depends(get_lang)):
    t, rm, stage = await _task(store, task_id, user.id)
    if t["status"] == "done":
        return {"done": True, "progress": {"have": 1, "need": 1}, "stage_done": stage["status"] == "done", "moved_to": None}
    prefs = await svc.get_prefs(store, user.id)
    since = svc.parse_ts(t.get("started_at")) or svc.day_start_utc(svc.as_date(stage["scheduled_date"]), prefs.get("timezone"))
    doc = await _owned_doc(store, rm["document_id"], user.id)
    ok, prog = await svc.verify_task(store, rm, t, doc, since, lang)
    out = {"done": ok, "progress": prog, "stage_done": False, "moved_to": None}
    if ok:
        now = datetime.now(timezone.utc).isoformat()
        await store.rm_update("roadmap_tasks", {"id": svc.eq(t["id"])}, {"status": "done", "completed_at": now, "evidence": prog})
        out.update(await svc.finish_stage_if_done(store, rm, t["stage_id"]))
    return out


@router.post("/roadmap-tasks/{task_id}/self-complete")
async def self_complete(task_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    """Sunucunun doğrulayamadığı görevler (dinleme, okuma): başlatılmış olmalı ve en az 1 dakika geçmiş olmalı."""
    t, rm, stage = await _task(store, task_id, user.id)
    if t["tool"] not in ("audio", "read"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu görev otomatik doğrulanır")
    if t["status"] == "done":
        return {"done": True, "stage_done": stage["status"] == "done", "moved_to": None}
    started = svc.parse_ts(t.get("started_at"))
    if not started:
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce görevi başlatın")
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    if elapsed < 60:
        raise HTTPException(status.HTTP_409_CONFLICT, "Görev çok kısa sürede tamamlanamaz; en az 1 dakika çalışın")
    now = datetime.now(timezone.utc).isoformat()
    await store.rm_update("roadmap_tasks", {"id": svc.eq(t["id"])}, {"status": "done", "completed_at": now,
                                                                       "evidence": {"self": True, "elapsed_s": int(elapsed)}})
    return {"done": True, **(await svc.finish_stage_if_done(store, rm, t["stage_id"]))}


# ---------------------------------------------------------------------------------------------- aralıklı tekrar
@router.get("/reviews/due")
async def reviews_due(roadmap_id: str, limit: int = Query(30, ge=1, le=50), user: CurrentUser = Depends(get_current_user),
                      store=Depends(get_store)):
    rm = await _rm(store, roadmap_id, user.id)
    await svc.enroll_cards(store, rm, user.id)
    due = await svc.due_cards(store, rm, user.id, limit)
    if not due:
        return {"cards": [], "total_cards": 0}
    cards = await store.rm_select("flashcards", {"id": svc.in_([d["card_id"] for d in due]), "user_id": svc.eq(user.id),
                                                  "select": "id,front,back"})
    by = {c["id"]: c for c in cards}
    return {"cards": [{"card_id": d["card_id"], "front": by[d["card_id"]]["front"], "back": by[d["card_id"]]["back"],
                       "repetitions": d["repetitions"], "due_at": d["due_at"]} for d in due if d["card_id"] in by],
            "total_cards": len(by)}


@router.post("/reviews")
async def post_review(body: ReviewIn, roadmap_id: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, roadmap_id, user.id)
    cid = _uuid(body.card_id, "Kart bulunamadı")
    rows = await store.rm_select("card_reviews", {"card_id": svc.eq(cid), "user_id": svc.eq(user.id), "limit": "1"})
    if not rows:
        card = await store.rm_select("flashcards", {"id": svc.eq(cid), "user_id": svc.eq(user.id), "document_id": svc.eq(rm["document_id"]), "select": "id"})
        if not card:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Kart bulunamadı")
        rows = await store.rm_insert("card_reviews", {"card_id": cid, "user_id": user.id, "roadmap_id": rm["id"]})
    cur = rows[0]
    now = datetime.now(timezone.utc)
    exam_at = svc.day_start_utc(svc.as_date(rm["exam_date"]), (await svc.get_prefs(store, user.id)).get("timezone"))
    ease, interval, reps, due = srs.schedule(float(cur["ease"]), int(cur["interval_days"]), int(cur["repetitions"]),
                                             body.grade, now, exam_at if now < exam_at else None)
    lapses = int(cur["lapses"]) + (1 if body.grade < 3 and int(cur["repetitions"]) > 0 else 0)
    await store.rm_update("card_reviews", {"card_id": svc.eq(cid)}, {
        "ease": ease, "interval_days": interval, "repetitions": reps, "lapses": lapses, "due_at": due.isoformat(),
        "last_grade": body.grade, "roadmap_id": rm["id"], "updated_at": now.isoformat()})
    await store.rm_insert("review_log", {"user_id": user.id, "card_id": cid, "roadmap_id": rm["id"], "grade": body.grade,
                                         "prev_interval": int(cur["interval_days"]), "new_interval": interval})
    return {"card_id": cid, "interval_days": interval, "due_at": due.isoformat(), "ease": ease}


# ---------------------------------------------------------------------------------------------- rapor ve araştırma
@router.get("/roadmaps/{rid}/report")
async def roadmap_report(rid: str, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _rm(store, rid, user.id)
    today, _ = await _today(store, user.id)
    return await svc.build_report(store, rm, today)


async def _research_rows(store) -> list[dict]:
    salt = get_settings().research_salt
    if len(salt) < 16:
        raise HTTPException(status.HTTP_409_CONFLICT, "RESEARCH_SALT ayarlanmamış (en az 16 karakter)")
    return await store.rpc("research_export", {"p_salt": salt})


@router.get("/admin/research/summary")
async def research_summary(admin: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    rows = await _research_rows(store)

    def mean(xs):
        xs = [float(x) for x in xs if x is not None]
        return round(sum(xs) / len(xs), 1) if xs else None
    pairs = [(r["pre_pct"], r["post_pct"]) for r in rows if r.get("pre_pct") is not None and r.get("post_pct") is not None]
    gains = [metrics.normalized_gain(float(a), float(b)) for a, b in pairs]
    return {"enrolled": len(rows), "pre_done": sum(1 for r in rows if r.get("pre_pct") is not None),
            "post_done": sum(1 for r in rows if r.get("post_pct") is not None),
            "ret7_done": sum(1 for r in rows if r.get("ret7_pct") is not None),
            "ret30_done": sum(1 for r in rows if r.get("ret30_pct") is not None),
            "mean_pre": mean(a for a, _ in pairs), "mean_post": mean(b for _, b in pairs),
            "mean_normalized_gain": (round(sum(valid) / len(valid), 3) if (valid := [g for g in gains if g is not None]) else None)}


@router.get("/admin/research/export.csv")
async def research_export(admin: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    rows = await _research_rows(store)
    cols = ["pid", "roadmap_id", "days", "daily_minutes", "target", "level", "pre_pct", "post_pct", "ret7_pct",
            "ret30_pct", "tasks_done", "tasks_total", "reviews", "active_days", "status"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols + ["normalized_gain"])
    for r in rows:
        g = metrics.normalized_gain(float(r["pre_pct"]), float(r["post_pct"])) if r.get("pre_pct") is not None and r.get("post_pct") is not None else None
        w.writerow([r.get(c) for c in cols] + [g])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sentez-arastirma.csv"'})
