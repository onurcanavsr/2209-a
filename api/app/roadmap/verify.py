"""Görev tamamlanma kanıtı: kaynak HER ZAMAN sunucudur. İstemci yalnızca "kontrol et" der; burada gerçek kayıtlar sayılır."""
from datetime import datetime, timedelta, timezone

VERIFIABLE = {"summary", "qa", "cards", "review", "quiz"}
SELF_COMPLETE = {"audio", "read", "notes"}


def min_seconds(minutes: int) -> int:
    """Doğrulanamayan görevlerde "Tamamladım" için en az süre: planlanan sürenin ~%25'i (en az 30 sn, en çok 5 dk)."""
    return max(30, min(300, int(minutes * 15)))


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def started_at(task: dict, stage_date: str | None) -> datetime:
    """Görevin başlangıcı: /start çağrısı damgası; yoksa aşama gününün başlangıcı (UTC) - en geç 24 saat öncesi."""
    d = _parse((task.get("evidence") or {}).get("started_at"))
    if d:
        return d
    sd = _parse(stage_date + "T00:00:00") if stage_date else None
    return sd or datetime.now(timezone.utc) - timedelta(hours=24)


def _after(rows: list[dict], since: datetime) -> int:
    n = 0
    for r in rows:
        c = _parse(r.get("created_at"))
        if c and c >= since:
            n += 1
    return n


async def collect(store, user_id: str, task: dict, roadmap: dict, stage: dict) -> dict:
    """Aracın kanıt sayaçlarını sunucu kayıtlarından toplar ve hedefle karşılaştırır.
    Döner: {"ok": bool, "evidence": {...}, "progress": (şu an, hedef)}."""
    tool, goal, params = task["tool"], task.get("goal") or {}, task.get("params") or {}
    doc_id = roadmap["document_id"]
    since = started_at(task, stage.get("scheduled_date"))
    ev: dict = {}
    extra: dict = {}
    if tool == "summary":
        level = params.get("level", "medium")
        row = await store.get_summary(doc_id, level, params.get("lang", "tr"))
        if row is None:     # arayüz dili farklı olabilir: iki dilde de ara
            row = await store.get_summary(doc_id, level, "en") or await store.get_summary(doc_id, level, "tr")
        have, need = (1 if row else 0), 1
        ev["summary_exists"] = bool(row)
    elif tool == "qa":
        have = _after(await store.list_qa(doc_id, user_id, limit=50), since)
        need = int(goal.get("questions", 1))
        ev["questions"] = have
    elif tool == "cards":
        have = _after(await store.study_list("flashcards", doc_id, user_id), since)
        need = int(goal.get("cards", 3))
        ev["cards_added"] = have
    elif tool == "review":
        have = await store.rm_count("review_log", user_id, {"roadmap_id": f"eq.{roadmap['id']}",
                                                             "reviewed_at": f"gte.{since.isoformat()}"})
        need = int(goal.get("reviews", 5))
        ev["reviews"] = have
    elif tool == "quiz":
        attempts = await store.doc_attempts_since(user_id, doc_id, since)
        have, need = len(attempts), int(goal.get("attempts", 1))
        best = max((round(100 * a["score"] / a["total"]) for a in attempts if a.get("total")), default=None)
        ev.update({"attempts": have, "best_pct": best})
        extra["attempts"] = attempts
        if goal.get("min_score") and (best is None or best < int(goal["min_score"])):
            have = 0
    else:
        return {"ok": False, "evidence": {}, "progress": (0, 1)}
    return {"ok": have >= need, "evidence": ev, "progress": (min(have, need), need), **extra}
