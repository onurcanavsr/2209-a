"""`worker` konteynerinin giriş noktası: python -m app.jobs.runner
Her REMINDER_TICK_S saniyede (varsayılan 15 dk): kaçırılan günleri işaretle/yeniden dengele, sonra hatırlatmaları gönder.
API'den ayrı çalışır; API yeniden başlarken e-posta döngüsü bölünmez."""
import asyncio
import logging

from ..config import get_settings
from ..roadmap import reminders
from ..store import get_store

log = logging.getLogger("worker")


async def tick() -> dict:
    store = get_store()
    s = get_settings()
    if not s.roadmap_enabled:
        return {}
    missed = await reminders.mark_missed_all(store)
    res = await reminders.run_once(store)
    log.info("tur tamam: missed=%s %s", missed, res)
    return res


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    log.info("worker başladı (roadmap=%s, reminders=%s, dry_run=%s)", s.roadmap_enabled, s.reminders_enabled, s.reminder_dry_run)
    while True:
        try:
            await tick()
        except Exception:
            log.exception("tur hatası")
        await asyncio.sleep(get_settings().reminder_tick_s)


if __name__ == "__main__":
    asyncio.run(main())
