"""Öğrenme rotası iş mantığı: planı kalıcılaştırma, yeniden planlama, yeniden dengeleme, görev kanıtı, rapor.
Veritabanına yalnızca `store.rm_*` yardımcılarıyla (beyaz listeli tablolar) ve mevcut store metotlarıyla erişir."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..config import get_settings
from . import metrics
from .planner import LEARN_ORDER, Plan, PlanError, PlanInput, Topic, plan_roadmap, rebalance

log = logging.getLogger(__name__)

LEARN_TOOLS = set(LEARN_ORDER)
MIN_READ_S = 45        # özet görevi: açıldıktan sonra en az bu kadar saniye geçmeli


# ---- küçük yardımcılar ------------------------------------------------------------------------------------
def eq(v) -> str:
    return f"eq.{v}"


def in_(ids) -> str:
    return "in.(" + ",".join(str(i) for i in ids) + ")"


def tz_of(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or get_settings().default_timezone)
    except Exception:
        return ZoneInfo("Europe/Istanbul")


def local_today(tz_name: str | None, now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(tz_of(tz_name)).date()


def day_start_utc(d: date, tz_name: str | None) -> datetime:
    return datetime.combine(d, time.min, tzinfo=tz_of(tz_name)).astimezone(timezone.utc)


def as_date(v) -> date:
    return v if isinstance(v, date) and not isinstance(v, datetime) else date.fromisoformat(str(v)[:10])


def parse_ts(v) -> datetime | None:
    if not v:
        return None
    s = str(v).replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---- tercihler ---------------------------------------------------------------------------------------------
PREF_DEFAULTS = {"timezone": "Europe/Istanbul", "reminder_mode": "missed", "reminder_hour": 19,
                 "max_reminders_per_week": 3, "research_consent": False}


async def get_prefs(store, user_id: str) -> dict:
    rows = await store.rm_select("study_prefs", {"user_id": eq(user_id), "limit": "1"})
    return rows[0] if rows else {"user_id": user_id, **PREF_DEFAULTS, "unsubscribe_token": None}


async def ensure_prefs(store, user_id: str) -> dict:
    """Hatırlatma e-postalarındaki 'kapat' bağlantısı için kullanıcının tercih satırı (ve token'ı) olmalı."""
    rows = await store.rm_select("study_prefs", {"user_id": eq(user_id), "limit": "1"})
    if rows:
        return rows[0]
    try:
        return (await store.rm_insert("study_prefs", {"user_id": user_id,
                                                       "timezone": get_settings().default_timezone}))[0]
    except Exception:       # eşzamanlı istek aynı satırı eklemiş olabilir
        rows = await store.rm_select("study_prefs", {"user_id": eq(user_id), "limit": "1"})
        if rows:
            return rows[0]
        raise


# ---- konu dönüşümleri --------------------------------------------------------------------------------------
def to_planner_topics(rows: list[dict], learned: set[int] | None = None) -> list[Topic]:
    learned = learned or set()
    return [Topic(position=r["position"], title=r["title"], weight=float(r.get("weight") or 0),
                  mastery=float(r.get("mastery") if r.get("mastery") is not None else 0.5),
                  focus=bool(r.get("is_focus")), learned=r["position"] in learned)
            for r in sorted(rows, key=lambda r: r["position"])]


def plan_input(rm: dict, topics: list[Topic], start: date, *, pretest_done: bool, posttest_done: bool = False,
               first_stage_no: int = 1, include_retention: bool = True) -> PlanInput:
    return PlanInput(
        start=start, exam=as_date(rm["exam_date"]), study_days={int(x) for x in rm["study_days"]},
        daily_minutes=int(rm["daily_minutes"]), target=int(rm["target_score"]), level=rm["level"],
        tools=list(rm["preferred_tools"]), topics=topics, pretest_done=pretest_done, posttest_done=posttest_done,
        retention_days=[int(x) for x in rm["retention_days"]], first_stage_no=first_stage_no,
        include_retention=include_retention)


# ---- planı kalıcılaştırma ---------------------------------------------------------------------------------
async def persist_plan(store, rm: dict, plan: Plan) -> None:
    uid, rid = rm["user_id"], rm["id"]
    stage_rows = [{"roadmap_id": rid, "user_id": uid, "stage_no": s.no, "scheduled_date": s.day.isoformat(),
                   "kind": s.kind, "topic_positions": s.topics, "planned_minutes": s.minutes} for s in plan.stages]
    inserted = await store.rm_insert("roadmap_stages", stage_rows)
    ids = {r["stage_no"]: r["id"] for r in inserted}
    task_rows = []
    for s in plan.stages:
        for pos, t in enumerate(s.tasks):
            task_rows.append({"stage_id": ids[s.no], "roadmap_id": rid, "user_id": uid, "position": pos,
                              "tool": t.tool, "topic_position": t.topic, "minutes": t.minutes, "params": t.params,
                              "goal": t.goal, "required": t.required})
    if task_rows:
        await store.rm_insert("roadmap_tasks", task_rows)
    # Ölçüm kayıtları (son test + kalıcılık): tarihleri ölçüm tasarımının parçasıdır
    existing = {(a["kind"], a["offset_days"]): a for a in
                await store.rm_select("assessments", {"roadmap_id": eq(rid)})}
    wanted = []
    for s in plan.stages:
        for t in s.tasks:
            if t.tool == "assessment":
                k, off = t.params["kind"], int(t.params.get("offset", 0))
                if (k, off) in existing and existing[(k, off)].get("completed_at"):
                    continue
                wanted.append({"roadmap_id": rid, "user_id": uid, "kind": k, "offset_days": off,
                               "scheduled_for": s.day.isoformat()})
    if wanted:
        await store.rm_insert("assessments", wanted, upsert_on="roadmap_id,kind,offset_days")
    await store.rm_update("roadmaps", {"id": eq(rid)}, {
        "coverage": plan.coverage, "recommended_minutes": plan.recommended_minutes,
        "updated_at": datetime.now(timezone.utc).isoformat()})


async def build_initial_plan(store, rm: dict, topic_rows: list[dict], today: date, *, pretest_done: bool) -> Plan:
    start = max(as_date(rm["start_date"]), today)
    plan = plan_roadmap(plan_input(rm, to_planner_topics(topic_rows), start, pretest_done=pretest_done))
    await persist_plan(store, rm, plan)
    return plan


# ---- yeniden planlama (değişken güncelleme) ---------------------------------------------------------------
async def replan(store, rm: dict, topic_rows: list[dict], today: date) -> Plan:
    """Tamamlanan/geçmiş aşamalar korunur; bugünden itibaren kalan plan yeni değişkenlerle yeniden kurulur."""
    rid = rm["id"]
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": eq(rid), "order": "stage_no.asc"})
    tasks = await store.rm_select("roadmap_tasks", {"roadmap_id": eq(rid)})
    by_stage: dict[str, list[dict]] = {}
    for t in tasks:
        by_stage.setdefault(t["stage_id"], []).append(t)

    def keep(s: dict) -> bool:
        return (as_date(s["scheduled_date"]) < today or s["status"] == "done"
                or any(t["status"] == "done" for t in by_stage.get(s["id"], [])))

    kept = [s for s in stages if keep(s) and s["kind"] != "retention"]
    kept_ids = {s["id"] for s in kept}
    last_no = max((s["stage_no"] for s in kept), default=0)
    last_day = max((as_date(s["scheduled_date"]) for s in kept), default=None)
    start = max(today, as_date(rm["start_date"]))
    if last_day is not None and last_day >= start:
        start = last_day + timedelta(1)

    done_learn: dict[int, bool] = {}
    for s in kept:
        for t in by_stage.get(s["id"], []):
            if t["tool"] in LEARN_TOOLS and t.get("topic_position") is not None:
                p = t["topic_position"]
                done_learn[p] = done_learn.get(p, True) and t["status"] == "done"
    pending_learn = {t["topic_position"] for s in stages if s["id"] not in kept_ids
                     for t in by_stage.get(s["id"], []) if t["tool"] in LEARN_TOOLS and t.get("topic_position") is not None}
    learned = {p for p, ok in done_learn.items() if ok} - pending_learn

    assess = await store.rm_select("assessments", {"roadmap_id": eq(rid)})
    post_row = next((a for a in assess if a["kind"] == "post"), None)
    pretest_done = True        # yeniden planlama yalnızca etkin (ön testi bitmiş ya da atlanmış) rotalarda yapılır
    posttest_done = bool(post_row and post_row.get("completed_at"))
    plan = plan_roadmap(plan_input(rm, to_planner_topics(topic_rows, learned), start, pretest_done=pretest_done,
                                   posttest_done=posttest_done, first_stage_no=last_no + 1))   # PlanError: çağıran yakalar

    drop = [s["id"] for s in stages if s["id"] not in kept_ids]
    if drop:
        await store.rm_delete("roadmap_stages", {"id": in_(drop)})
    # Tamamlanmamış kalıcılık ölçümlerinden artık istenmeyenler silinir
    wanted = {int(x) for x in rm["retention_days"]}
    for a in assess:
        if a["kind"] == "retention" and not a.get("completed_at") and a["offset_days"] not in wanted:
            await store.rm_delete("assessments", {"id": eq(a["id"])})
    await persist_plan(store, rm, plan)
    await store.rm_update("roadmaps", {"id": eq(rid)}, {"plan_version": int(rm.get("plan_version") or 1) + 1})
    return plan


# ---- ilerleme: kaçırılan günleri işaretle ve yeniden dengele --------------------------------------------------
async def sync_progress(store, rm: dict, today: date) -> dict:
    if rm["status"] != "active":
        return {"missed": [], "moved": 0}
    rid = rm["id"]
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": eq(rid), "order": "stage_no.asc"})
    if not any(as_date(s["scheduled_date"]) < today and s["status"] == "open" for s in stages):
        return {"missed": [], "moved": 0}
    tasks = await store.rm_select("roadmap_tasks", {"roadmap_id": eq(rid)})
    by_stage: dict[str, list[dict]] = {}
    for t in tasks:
        by_stage.setdefault(t["stage_id"], []).append(t)
    view = [{"stage_no": s["stage_no"], "scheduled_date": as_date(s["scheduled_date"]), "kind": s["kind"],
             "status": s["status"], "id": s["id"],
             "tasks": [{"id": t["id"], "tool": t["tool"], "minutes": t["minutes"], "status": t["status"],
                        "required": t["required"], "params": t.get("params") or {}} for t in by_stage.get(s["id"], [])]}
            for s in stages]
    missed, moves = rebalance(view, today, int(rm["daily_minutes"]))
    id_of = {s["stage_no"]: s["id"] for s in stages}
    if missed:
        await store.rm_update("roadmap_stages", {"id": in_([id_of[n] for n in missed])}, {"status": "missed"})
    pos_next: dict[str, int] = {}
    for m in moves:
        sid = id_of[m.to_stage_no]
        base = pos_next.get(sid, 1000 + len(by_stage.get(sid, [])))
        pos_next[sid] = base + 1
        await store.rm_update("roadmap_tasks", {"id": eq(m.task_id)},
                              {"stage_id": sid, "position": base, "moved_from_stage": m.from_stage_no})
    return {"missed": missed, "moved": len(moves)}


# ---- görev kanıtı ----------------------------------------------------------------------------------------
async def verify_task(store, rm: dict, task: dict, doc: dict, since: datetime, lang: str = "tr") -> tuple[bool, dict]:
    """Sunucu, görevin hedefini gerçek kayıtlardan sayar. (tamamlandı mı, {have, need}) döner."""
    uid, did = task["user_id"], rm["document_id"]
    tool, goal, params = task["tool"], task.get("goal") or {}, task.get("params") or {}
    iso = since.isoformat()

    def after(rows: list[dict]) -> int:
        return sum(1 for r in rows if (parse_ts(r.get("created_at")) or since) >= since)

    if tool == "summary":
        rows = await store.list_summaries(did, None)
        want = params.get("level")
        exists = any(not want or r.get("level") == want for r in rows)
        # Özet belge düzeyindedir (konuya özgü değil): görev başlatılmış ve özet en az MIN_READ_S saniye açık kalmış olmalı
        started = parse_ts(task.get("started_at"))
        read = bool(started and (datetime.now(timezone.utc) - started).total_seconds() >= MIN_READ_S)
        ok = exists and read
        return ok, {"have": int(ok), "need": 1}
    if tool == "qa":
        need = int(goal.get("questions", 1))
        have = after(await store.list_qa(did, uid, 200))
        return have >= need, {"have": min(have, need), "need": need}
    if tool == "cards":
        need = int(goal.get("cards", 5))
        have = after(await store.study_list("flashcards", did, uid))
        return have >= need, {"have": min(have, need), "need": need}
    if tool == "review":
        need = int(goal.get("reviews", 5))
        logs = await store.rm_select("review_log", {"user_id": eq(uid), "roadmap_id": eq(rm["id"]),
                                                     "reviewed_at": f"gte.{iso}", "select": "id"})
        have = len(logs)
        due = await due_cards(store, rm, uid, limit=1)
        return (have >= need or (have >= 1 and not due)), {"have": min(have, need), "need": need}
    if tool == "quiz":
        need = int(goal.get("attempts", 1))
        quizzes = await store.rm_select("quizzes", {"document_id": eq(did), "user_id": eq(uid), "select": "id"})
        assess_q = {a["quiz_id"] for a in await store.rm_select("assessments", {"roadmap_id": eq(rm["id"])}) if a.get("quiz_id")}
        ids = [q["id"] for q in quizzes if q["id"] not in assess_q]
        have = 0
        if ids:
            have = len(await store.rm_select("quiz_attempts", {"quiz_id": in_(ids), "user_id": eq(uid),
                                                               "created_at": f"gte.{iso}", "select": "id"}))
        return have >= need, {"have": min(have, need), "need": need}
    if tool == "assessment":
        rows = await store.rm_select("assessments", {"roadmap_id": eq(rm["id"]), "kind": eq(params.get("kind")),
                                                     "offset_days": eq(int(params.get("offset", 0)))})
        ok = bool(rows and rows[0].get("completed_at"))
        return ok, {"have": int(ok), "need": 1}
    return False, {"have": 0, "need": 1, "self": True}      # audio/read: kullanıcı beyanı gerekir


async def due_cards(store, rm: dict, uid: str, limit: int = 50, topics: list[int] | None = None) -> list[dict]:
    now = datetime.now(timezone.utc).isoformat()
    params = {"user_id": eq(uid), "due_at": f"lte.{now}", "order": "due_at.asc", "limit": str(limit)}
    if rm.get("id"):
        params["roadmap_id"] = eq(rm["id"])
    rows = await store.rm_select("card_reviews", params)
    if topics:
        rows = [r for r in rows if r.get("topic_position") in topics or r.get("topic_position") is None]
    return rows


async def enroll_cards(store, rm: dict, uid: str) -> int:
    """Belgedeki henüz tekrar kuyruğunda olmayan kartları (vadesi şimdi) kuyruğa alır."""
    cards = await store.study_list("flashcards", rm["document_id"], uid)
    if not cards:
        return 0
    have = {r["card_id"] for r in await store.rm_select("card_reviews", {"user_id": eq(uid), "select": "card_id"})}
    new = [{"card_id": c["id"], "user_id": uid, "roadmap_id": rm["id"]} for c in cards if c["id"] not in have]
    if new:
        await store.rm_insert("card_reviews", new)
    return len(new)


# ---- aşama tamamlanması ---------------------------------------------------------------------------------
async def finish_stage_if_done(store, rm: dict, stage_id: str) -> dict:
    stage = (await store.rm_select("roadmap_stages", {"id": eq(stage_id), "limit": "1"}))[0]
    if stage["status"] == "done":
        return {"stage_done": True, "moved_to": None}
    tasks = await store.rm_select("roadmap_tasks", {"stage_id": eq(stage_id)})
    req = [t for t in tasks if t["required"]]
    if not req or any(t["status"] == "todo" for t in req):
        return {"stage_done": False, "moved_to": None}
    now = datetime.now(timezone.utc).isoformat()
    await store.rm_update("roadmap_stages", {"id": eq(stage_id)}, {"status": "done", "completed_at": now})
    moved_to = max(int(rm.get("character_stage") or 0), int(stage["stage_no"]))
    await store.rm_update("roadmaps", {"id": eq(rm["id"])}, {"character_stage": moved_to, "updated_at": now})
    return {"stage_done": True, "moved_to": moved_to}


async def maybe_complete_roadmap(store, rm: dict) -> bool:
    rows = await store.rm_select("assessments", {"roadmap_id": eq(rm["id"])})
    post = [a for a in rows if a["kind"] == "post"]
    if not post or not post[0].get("completed_at"):
        return False
    if any(a["kind"] == "retention" and not a.get("completed_at") for a in rows):
        return False
    await store.rm_update("roadmaps", {"id": eq(rm["id"])}, {"status": "completed"})
    return True


# ---- hata kartları -----------------------------------------------------------------------------------------
async def mistake_cards(store, uid: str, doc_id: str, questions: list[dict], answers: list[int | None],
                        max_cards: int = 200) -> int:
    """Yanlış (ya da boş) cevaplanan sorulardan 'quiz' kaynaklı kart üretir; belge başına kart sınırı korunur."""
    existing = await store.study_list("flashcards", doc_id, uid)
    seen = {c["front"] for c in existing}
    room = max(0, max_cards - len(existing))
    rows = []
    for q, a in zip(questions, answers):
        if a == q["answer"] or room <= len(rows):
            continue
        front = q["question"][:500]
        if front in seen:
            continue
        back = f"{q['options'][q['answer']]}\n\n{q.get('explanation', '')}".strip()[:1000]
        rows.append({"document_id": doc_id, "user_id": uid, "front": front, "back": back, "source": "quiz"})
        seen.add(front)
    if rows:
        await store.study_add("flashcards", rows)
    return len(rows)


# ---- rapor ----------------------------------------------------------------------------------------------
async def build_report(store, rm: dict, today: date) -> dict:
    rid, uid = rm["id"], rm["user_id"]
    assess = await store.rm_select("assessments", {"roadmap_id": eq(rid)})
    topics = await store.rm_select("roadmap_topics", {"roadmap_id": eq(rid), "order": "position.asc"})
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": eq(rid), "order": "stage_no.asc"})
    tasks = await store.rm_select("roadmap_tasks", {"roadmap_id": eq(rid)})

    def row(kind: str, off: int = 0):
        return next((a for a in assess if a["kind"] == kind and a["offset_days"] == off and a.get("completed_at")), None)

    def p(a):
        return metrics.pct(a["score"], a["total"]) if a else None

    pre, post = row("pre"), row("post")
    retention = []
    for a in sorted((a for a in assess if a["kind"] == "retention"), key=lambda a: a["offset_days"]):
        pr = p(a) if a.get("completed_at") else None
        retention.append({"offset_days": a["offset_days"], "scheduled_for": a["scheduled_for"], "pct": pr,
                          "ratio": metrics.retention_ratio(p(post), pr)})
    due_dates = {s["id"] for s in stages if as_date(s["scheduled_date"]) <= today and s["kind"] != "retention"}
    due_req = [t for t in tasks if t["stage_id"] in due_dates and t["required"]]
    done_req = sum(1 for t in due_req if t["status"] == "done")
    end = min(today, as_date(rm["exam_date"]))
    act = await store.rm_select("user_daily_activity", {"user_id": eq(uid), "local_date": f"gte.{rm['start_date']}",
                                                         "select": "local_date"})
    active_days = sum(1 for a in act if as_date(a["local_date"]) <= end)
    reviews = len(await store.rm_select("review_log", {"user_id": eq(uid), "roadmap_id": eq(rid), "select": "id"}))
    by_tool: dict[str, dict] = {}
    for t in tasks:
        d = by_tool.setdefault(t["tool"], {"done": 0, "total": 0})
        d["total"] += 1
        d["done"] += 1 if t["status"] == "done" else 0
    topic_rows = []
    for t in topics:
        k = str(t["position"])
        row_ = {"position": t["position"], "title": t["title"], "mastery": float(t["mastery"])}
        for name, a in (("pre", pre), ("post", post)):
            ts = (a or {}).get("topic_scores", {}).get(k) if a else None
            row_[name] = round(100 * ts["correct"] / ts["total"], 1) if ts and ts.get("total") else None
        topic_rows.append(row_)
    return {
        "pre": {"pct": p(pre), "score": pre and pre["score"], "total": pre and pre["total"]} if pre else None,
        "post": {"pct": p(post), "score": post and post["score"], "total": post and post["total"]} if post else None,
        "gain": metrics.raw_gain(p(pre), p(post)),
        "normalized_gain": metrics.normalized_gain(p(pre), p(post)),
        "retention": retention,
        "adherence": metrics.adherence(done_req, len(due_req)),
        "tasks_done": sum(1 for t in tasks if t["status"] == "done"), "tasks_total": len(tasks),
        "active_days": active_days, "study_days": sum(1 for s in stages if s["kind"] != "retention"),
        "reviews": reviews, "by_tool": by_tool, "topics": topic_rows,
        "coverage": rm.get("coverage"), "recommended_minutes": rm.get("recommended_minutes"),
        "target_score": rm["target_score"],
    }


__all__ = ["PlanError"]
