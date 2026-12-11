"""Arka plan işçisi (ayrı konteyner): `python -m app.jobs.runner`

15 dakikada bir: (1) dünkü açık aşamaları 'kaçırıldı' işaretle ve görevleri yeniden dengele, (2) hatırlatma e-postalarını gönder.
Ayrı süreç olduğu için API yeniden başlarken e-posta döngüsü bölünmez. Redis varsa tek işçi kilidi alınır;
Redis yoksa DB kilidi (unique(user_id, local_date)) tekrar gönderimi zaten engeller."""
import asyncio
import logging
from datetime import datetime, timezone

from ..config import get_settings
from ..roadmap import reminders, service
from ..store import get_store

log = logging.getLogger("jobs")
INTERVAL_S = 900
LOCK_TTL_S = 840
_processed: set[tuple[str, str]] = set()      # (rota, yerel tarih): günde bir kez kaçırılanları işle


async def mark_missed_and_rebalance(store, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    roadmaps = await store.list_active_roadmaps()
    prefs = {p["user_id"]: p for p in await store.prefs_for_users(sorted({r["user_id"] for r in roadmaps}))}
    changed = 0
    for r in roadmaps:
        today = service.local_today(now, prefs.get(r["user_id"], {}).get("timezone"))
        key = (r["id"], today.isoformat())
        if key in _processed:
            continue
        try:
            if await service.mark_missed(store, r["user_id"], r, today):
                await service.rebalance_roadmap(store, r["user_id"], r, today)
                changed += 1
            _processed.add(key)
        except Exception:
            log.exception("Rota işlenemedi: %s", r["id"])
    if len(_processed) > 20000:
        _processed.clear()
    return changed


async def _lock():
    """Redis kilidi (varsa). Döner: (alındı mı, kapatma işlevi)."""
    s = get_settings()
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(s.redis_url)
        ok = await r.set("jobs:reminder-lock", "1", nx=True, ex=LOCK_TTL_S)
        return bool(ok), r.aclose
    except Exception:
        log.warning("Redis kilidi alınamadı; yalnızca veritabanı kilidiyle devam ediliyor")
        return True, None


async def cycle() -> None:
    s, store = get_settings(), get_store()
    got, close = await _lock()
    try:
        if not got:
            return
        n = await mark_missed_and_rebalance(store)
        stats = await reminders.tick(store, s)
        log.info("Tur tamam: kaçıran rota=%s, e-posta=%s", n, stats)
    finally:
        if close:
            await close()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    log.info("İşçi başladı (REMINDERS_ENABLED=%s, DRY_RUN=%s)", s.reminders_enabled, s.reminder_dry_run)
    while True:
        try:
            await cycle()
        except Exception:
            log.exception("Tur hatası")
        await asyncio.sleep(INTERVAL_S)


if __name__ == "__main__":
    asyncio.run(main())
