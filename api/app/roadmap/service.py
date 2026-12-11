"""Rota iş mantığı (veritabanı katmanıyla konuşur; API ve işçi paylaşır): plan kaydetme, yeniden planlama,
kaçırılanları işaretleme ve yeniden dengeleme, aşama/rota tamamlama, hata kartları, kart eşitleme."""
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..qa import normalize
from . import planner as pl

log = logging.getLogger(__name__)

DEFAULT_TZ = "Europe/Istanbul"
MAX_CARDS_PER_DOC = 200
LEARN_TOOLS = ("summary", "qa", "cards", "quiz", "audio", "read")


def local_today(now: datetime, tz_name: str | None) -> date:
    try:
        tz = ZoneInfo(tz_name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(DEFAULT_TZ)
    return now.astimezone(tz).date()


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def eq(v) -> str:
    return f"eq.{v}"


# ----------------------------------------------------------------------------------------------- tercihler
async def get_prefs(store, user_id: str) -> dict:
    """Tercih satırı yoksa varsayılanlarla oluşturur (abonelikten çıkma jetonu da böylece üretilir)."""
    rows = await store.rm_select("study_prefs", user_id)
    if rows:
        return rows[0]
    await store.rm_insert("study_prefs", [{"user_id": user_id}], on_conflict="user_id", ignore_duplicates=True)
    rows = await store.rm_select("study_prefs", user_id)
    return rows[0] if rows else {"user_id": user_id, "timezone": DEFAULT_TZ, "reminder_mode": "missed",
                                 "reminder_hour": 19, "max_reminders_per_week": 3, "research_consent": False}


# ----------------------------------------------------------------------------------------------- plan
def planner_topics(rows: list[dict], studied: set[int] | None = None) -> list[pl.Topic]:
    studied = studied or set()
    out = []
    for r in rows:
        m = float(r.get("mastery") if r.get("mastery") is not None else 0.5)
        if r["position"] in studied:        # yeniden planlamada zaten öğrenilmiş konu: yalnızca tekrar ağırlığı kalsın
            m = max(m, 0.75)
        out.append(pl.Topic(r["position"], r["title"], float(r.get("weight") or 0), m, bool(r.get("is_focus")),
                            r.get("page_from"), r.get("page_to")))
    return out


def plan_input(roadmap: dict, topics: list[pl.Topic], start: date, first_stage_no: int = 1) -> pl.PlanInput:
    return pl.PlanInput(start=start, exam=_d(roadmap["exam_date"]), study_days=[int(x) for x in roadmap["study_days"]],
                        daily_minutes=int(roadmap["daily_minutes"]), topics=topics, target=int(roadmap["target_score"]),
                        level=roadmap["level"], tools=list(roadmap["preferred_tools"]),
                        retention_days=[int(x) for x in roadmap["retention_days"]],
                        assess_questions=int(roadmap["pretest_questions"]), first_stage_no=first_stage_no)


async def persist_plan(store, user_id: str, roadmap: dict, result: pl.PlanResult) -> None:
    rid = roadmap["id"]
    stage_rows = [{"roadmap_id": rid, "user_id": user_id, "stage_no": s.stage_no, "scheduled_date": s.date.isoformat(),
                   "kind": s.kind, "topic_positions": s.topic_positions, "planned_minutes": s.planned_minutes,
                   "status": "open"} for s in result.stages]
    created = await store.rm_insert("roadmap_stages", stage_rows)
    by_no = {r["stage_no"]: r["id"] for r in created}
    task_rows = []
    for s in result.stages:
        for t in s.tasks:
            task_rows.append({"stage_id": by_no[s.stage_no], "roadmap_id": rid, "user_id": user_id, "position": t.position,
                              "tool": t.tool, "topic_position": t.topic_position, "minutes": max(1, t.minutes),
                              "params": t.params, "goal": t.goal, "required": t.required, "status": "todo"})
    await store.rm_insert("roadmap_tasks", task_rows)
    # ölçüm kayıtları: son test (son çalışma günü) ve kalıcılık testleri (sınavdan d gün sonra)
    study = [s for s in result.stages if s.kind != "retention"]
    ass = [{"roadmap_id": rid, "user_id": user_id, "kind": "post", "offset_days": 0, "scheduled_for": study[-1].date.isoformat()}]
    for s in result.stages:
        if s.kind == "retention":
            ass.append({"roadmap_id": rid, "user_id": user_id, "kind": "retention",
                        "offset_days": s.tasks[0].params["offset_days"], "scheduled_for": s.date.isoformat()})
    await store.rm_insert("assessments", ass, on_conflict="roadmap_id,kind,offset_days", ignore_duplicates=True)
    await store.rm_update("roadmaps", user_id, {"id": eq(rid)}, {
        "coverage": result.coverage, "updated_at": datetime.now(timezone.utc).isoformat()})


async def mark_missed(store, user_id: str, roadmap: dict, today: date) -> int:
    """Dünden önceki açık çalışma aşamalarını kapatır: zorunlu görevi kalmadıysa done, kaldıysa missed.
    Son test ve kalıcılık aşamaları 'missed' olmaz (ölçüm hep açık kalır)."""
    stages = await store.rm_select("roadmap_stages", user_id, {"roadmap_id": eq(roadmap["id"]), "status": eq("open")})
    n = 0
    for s in stages:
        if _d(s["scheduled_date"]) >= today or s["kind"] in ("posttest", "retention"):
            continue
        todo = await store.rm_count("roadmap_tasks", user_id, {"stage_id": eq(s["id"]), "status": eq("todo"), "required": "eq.true"})
        await store.rm_update("roadmap_stages", user_id, {"id": eq(s["id"])},
                              {"status": "missed" if todo else "done",
                               **({} if todo else {"completed_at": datetime.now(timezone.utc).isoformat()})})
        n += bool(todo)
    return n


async def rebalance_roadmap(store, user_id: str, roadmap: dict, today: date) -> pl.RebalanceResult:
    """Kaçırılan görevleri bugünden itibaren açık aşamaların boş kapasitesine kaydırır (bkz. planner.rebalance)."""
    stages = await store.rm_select("roadmap_stages", user_id, {"roadmap_id": eq(roadmap["id"])}, order="stage_no.asc")
    tasks = await store.rm_select("roadmap_tasks", user_id, {"roadmap_id": eq(roadmap["id"])})
    cap = int(int(roadmap["daily_minutes"]) * pl.OVERSHOOT)
    by_stage: dict[str, list[dict]] = {}
    for t in tasks:
        by_stage.setdefault(t["stage_id"], []).append(t)
    rb = []
    for s in stages:
        open_future = s["status"] == "open" and _d(s["scheduled_date"]) >= today
        status = "missed" if s["status"] == "missed" else ("open" if open_future else "done")
        rb.append(pl.RbStage(s["stage_no"], status, s["kind"], cap,
                             [pl.RbTask(t["id"], t["minutes"], t["tool"], t["required"], t["status"])
                              for t in by_stage.get(s["id"], [])]))
    res = pl.rebalance(rb)
    no_to_id = {s["stage_no"]: s["id"] for s in stages}
    id_to_no = {s["id"]: s["stage_no"] for s in stages}
    task_by_id = {t["id"]: t for t in tasks}
    for tid, dest_no in res.moves:
        t = task_by_id[tid]
        await store.rm_update("roadmap_tasks", user_id, {"id": eq(tid)},
                              {"stage_id": no_to_id[dest_no], "moved_from_stage": id_to_no[t["stage_id"]]})
    for tid in res.dropped:
        await store.rm_update("roadmap_tasks", user_id, {"id": eq(tid)},
                              {"status": "skipped", "evidence": {"dropped": "rebalance"}})
    return res


async def replan(store, user_id: str, roadmap: dict, today: date) -> pl.PlanResult:
    """Değişkenler güncellendiyse planı BUGÜNDEN itibaren yeniden kurar; tamamlanan aşama ve görevler korunur."""
    rid = roadmap["id"]
    await mark_missed(store, user_id, roadmap, today)
    stages = await store.rm_select("roadmap_stages", user_id, {"roadmap_id": eq(rid)})
    tasks = await store.rm_select("roadmap_tasks", user_id, {"roadmap_id": eq(rid)})
    done_stage_ids = {t["stage_id"] for t in tasks if t["status"] == "done"}
    keep = [s for s in stages if not (s["status"] == "open" and _d(s["scheduled_date"]) >= today and s["id"] not in done_stage_ids)]
    for s in stages:
        if s not in keep:
            await store.rm_delete("roadmap_stages", user_id, {"id": eq(s["id"])})
    await store.rm_delete("assessments", user_id, {"roadmap_id": eq(rid), "kind": "in.(post,retention)", "completed_at": "is.null"})
    start = max(today, _d(roadmap["start_date"]))
    future_kept = [_d(s["scheduled_date"]) for s in keep if s["kind"] != "retention" and _d(s["scheduled_date"]) >= start]
    if future_kept:
        start = max(future_kept) + timedelta(days=1)
    studied = {t["topic_position"] for t in tasks if t["status"] == "done" and t["tool"] in LEARN_TOOLS and t["topic_position"]}
    topics = await store.rm_select("roadmap_topics", user_id, {"roadmap_id": eq(rid)}, order="position.asc")
    first_no = max((s["stage_no"] for s in keep), default=0) + 1
    result = pl.plan_roadmap(plan_input(roadmap, planner_topics(topics, studied), start, first_no))
    await persist_plan(store, user_id, roadmap, result)
    await rebalance_roadmap(store, user_id, roadmap, today)
    return result


# ----------------------------------------------------------------------------------------------- tamamlama
async def finish_stage_if_done(store, user_id: str, roadmap: dict, stage_id: str) -> dict | None:
    """Aşamanın tüm zorunlu görevleri bittiyse aşamayı kapatır, karakteri ilerletir. Döner: {"stage_no", "moved_to"} ya da None."""
    stages = await store.rm_select("roadmap_stages", user_id, {"id": eq(stage_id)})
    if not stages or stages[0]["status"] == "done":
        return None
    stage = stages[0]
    tasks = await store.rm_select("roadmap_tasks", user_id, {"stage_id": eq(stage_id)})
    req = [t for t in tasks if t["required"]]
    if not req or any(t["status"] == "todo" for t in req):
        return None
    now = datetime.now(timezone.utc).isoformat()
    await store.rm_update("roadmap_stages", user_id, {"id": eq(stage_id)}, {"status": "done", "completed_at": now})
    allst = await store.rm_select("roadmap_stages", user_id, {"roadmap_id": eq(roadmap["id"])}, order="stage_no.asc")
    nxt = next((s["stage_no"] for s in allst if s["stage_no"] > stage["stage_no"] and s["status"] != "done"), None)
    new_char = max(int(roadmap.get("character_stage") or 0), stage["stage_no"])
    await store.rm_update("roadmaps", user_id, {"id": eq(roadmap["id"])}, {"character_stage": new_char, "updated_at": now})
    roadmap["character_stage"] = new_char
    return {"stage_no": stage["stage_no"], "moved_to": nxt}


async def maybe_complete_roadmap(store, user_id: str, roadmap: dict) -> bool:
    ass = await store.rm_select("assessments", user_id, {"roadmap_id": eq(roadmap["id"])})
    if ass and all(a.get("completed_at") for a in ass if a["kind"] in ("post", "retention")) and any(
            a["kind"] == "post" and a.get("completed_at") for a in ass):
        await store.rm_update("roadmaps", user_id, {"id": eq(roadmap["id"])},
                              {"status": "completed", "updated_at": datetime.now(timezone.utc).isoformat()})
        return True
    return False


async def complete_task(store, user_id: str, roadmap: dict, task: dict, evidence: dict, ref_id: str | None = None) -> dict | None:
    now = datetime.now(timezone.utc).isoformat()
    ev = {**(task.get("evidence") or {}), **evidence}
    await store.rm_update("roadmap_tasks", user_id, {"id": eq(task["id"])},
                          {"status": "done", "completed_at": now, "evidence": ev, **({"ref_id": ref_id} if ref_id else {})})
    return await finish_stage_if_done(store, user_id, roadmap, task["stage_id"])


# ----------------------------------------------------------------------------------------------- kartlar
async def sync_cards(store, user_id: str, roadmap: dict) -> int:
    """Rotanın belgesindeki tüm kartların aralıklı tekrar kaydı olsun (yeni kartlar hemen vadesi gelmiş sayılır)."""
    cards = await store.study_list("flashcards", roadmap["document_id"], user_id)
    have = {r["card_id"]: r for r in await store.rm_select("card_reviews", user_id, select="card_id,roadmap_id")}
    now = datetime.now(timezone.utc).isoformat()
    new = [{"card_id": c["id"], "user_id": user_id, "roadmap_id": roadmap["id"], "due_at": now}
           for c in cards if c["id"] not in have]
    if new:
        await store.rm_insert("card_reviews", new, on_conflict="card_id", ignore_duplicates=True)
    for c in cards:
        row = have.get(c["id"])
        if row and row.get("roadmap_id") != roadmap["id"]:
            await store.rm_update("card_reviews", user_id, {"card_id": eq(c["id"])}, {"roadmap_id": roadmap["id"]})
    return len(new)


async def make_error_cards(store, user_id: str, roadmap: dict, questions: list[dict], answers: list[int | None],
                           topic_fallback: int | None = None) -> int:
    """Yanlış/boş cevaplanan her soru için 'hata kartı' (source='quiz'); vadesi hemen gelir, belge başına 200 kart sınırı korunur."""
    doc_id = roadmap["document_id"]
    existing = {normalize(c["front"]) for c in await store.study_list("flashcards", doc_id, user_id)}
    room = MAX_CARDS_PER_DOC - await store.study_count("flashcards", doc_id, user_id)
    rows, topics = [], []
    for q, a in zip(questions, answers):
        if room <= 0:
            break
        if a == q.get("answer"):
            continue
        front = q["question"][:500]
        if normalize(front) in existing:
            continue
        existing.add(normalize(front))
        back = f"{q['options'][q['answer']]}\n{q.get('explanation', '')}".strip()[:1000]
        rows.append({"document_id": doc_id, "user_id": user_id, "front": front, "back": back, "source": "quiz"})
        topics.append(q.get("topic") or topic_fallback)
        room -= 1
    if not rows:
        return 0
    created = await store.study_add("flashcards", rows)
    now = datetime.now(timezone.utc).isoformat()
    await store.rm_insert("card_reviews", [{"card_id": c["id"], "user_id": user_id, "roadmap_id": roadmap["id"],
                                            "topic_position": tp, "due_at": now} for c, tp in zip(created, topics)],
                          on_conflict="card_id", ignore_duplicates=True)
    return len(created)
