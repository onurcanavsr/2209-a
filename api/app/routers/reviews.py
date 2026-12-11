"""Faz 17: aralıklı tekrar oturumu (SM-2). Kartlar mevcut flashcards tablosundadır; zamanlama card_reviews'ta tutulur."""
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..auth import CurrentUser, get_current_user
from ..roadmap import service, srs
from ..store import get_store
from .roadmap import _enabled, _roadmap

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["aralıklı tekrar"], dependencies=[Depends(_enabled)])

MAX_DUE = 50


class ReviewIn(BaseModel):
    card_id: str
    grade: int = Field(ge=0, le=5)      # arayüz: Tekrar=1, Zor=3, İyi=4, Kolay=5


@router.get("/reviews/due")
async def due(roadmap_id: str = Query(...), user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    rm = await _roadmap(store, user.id, roadmap_id)
    await service.sync_cards(store, user.id, rm)
    rows = await store.due_cards(user.id, rm["id"], datetime.now(timezone.utc), limit=MAX_DUE)
    return [{"card_id": r["card_id"], "front": r["front"], "back": r["back"], "topic_position": r.get("topic_position"),
             "repetitions": r["repetitions"]} for r in rows]


@router.post("/reviews")
async def review(body: ReviewIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    try:
        cid = str(uuid.UUID(body.card_id))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kart bulunamadı")
    rows = await store.rm_select("card_reviews", user.id, {"card_id": f"eq.{cid}"})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kart bulunamadı")
    cr = rows[0]
    exam_at = None
    if cr.get("roadmap_id"):
        rms = await store.rm_select("roadmaps", user.id, {"id": f"eq.{cr['roadmap_id']}"})
        if rms:
            d = service._d(rms[0]["exam_date"])
            exam_at = datetime(d.year, d.month, d.day, 6, 0, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    ease, interval, reps, due_at = srs.schedule(float(cr["ease"]), int(cr["interval_days"]), int(cr["repetitions"]),
                                                body.grade, now, exam_at)
    lapses = int(cr["lapses"]) + (1 if body.grade < 3 else 0)
    await store.rm_update("card_reviews", user.id, {"card_id": f"eq.{cid}"}, {
        "ease": ease, "interval_days": interval, "repetitions": reps, "lapses": lapses, "due_at": due_at.isoformat(),
        "last_grade": body.grade, "updated_at": now.isoformat()})
    await store.rm_insert("review_log", [{"user_id": user.id, "card_id": cid, "roadmap_id": cr.get("roadmap_id"),
                                          "grade": body.grade, "prev_interval": int(cr["interval_days"]),
                                          "new_interval": interval, "reviewed_at": now.isoformat()}])
    if cr.get("roadmap_id") and cr.get("topic_position"):     # ustalık küçük adımlarla güncellenir
        ts = await store.rm_select("roadmap_topics", user.id, {"roadmap_id": f"eq.{cr['roadmap_id']}",
                                                                "position": f"eq.{cr['topic_position']}"})
        if ts:
            m = float(ts[0]["mastery"]) + (0.03 if body.grade >= 4 else -0.04 if body.grade < 3 else 0.0)
            await store.rm_update("roadmap_topics", user.id, {"id": f"eq.{ts[0]['id']}"}, {"mastery": round(min(1.0, max(0.0, m)), 3)})
    return {"interval_days": interval, "due_at": due_at.isoformat(), "repetitions": reps}
