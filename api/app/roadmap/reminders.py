"""Hatırlatma gönderimi: adayları al → kaydı ÖNCE yaz (benzersiz kısıt = tekrar gönderim kilidi) → gönder → durumu güncelle.
Koruma katmanları: kullanıcı modu/saati/haftalık sınırı (SQL), günde en çok 1 e-posta (unique), tur başına ve günlük üst sınır,
gönderimler arası bekleme, dry-run, devre dışı hesaplara gönderim yok, her e-postada kapatma bağlantısı."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from ..config import get_settings
from ..mailer import MailError, send_mail
from ..store import DuplicateError
from . import emails, service as svc

log = logging.getLogger(__name__)


async def sent_today(store, now: datetime) -> int:
    start = svc.day_start_utc(svc.local_today(None, now), None).isoformat()
    rows = await store.rm_select("reminder_log", {"status": "in.(sent,pending)", "created_at": f"gte.{start}", "select": "id"})
    return len(rows)


async def todays_tasks(store, roadmap_id: str, local_date: str) -> list[dict]:
    stages = await store.rm_select("roadmap_stages", {"roadmap_id": svc.eq(roadmap_id), "scheduled_date": svc.eq(local_date), "limit": "1"})
    if not stages:
        return []
    tasks = await store.rm_select("roadmap_tasks", {"stage_id": svc.eq(stages[0]["id"]), "status": "eq.todo", "order": "position.asc"})
    return [{"tool": t["tool"], "minutes": t["minutes"]} for t in tasks]


async def run_once(store, mail=send_mail, now: datetime | None = None, sleep=asyncio.sleep) -> dict:
    """Bir tur. Dönüş: {'sent', 'failed', 'dry_run', 'skipped'} sayıları."""
    s = get_settings()
    now = now or datetime.now(timezone.utc)
    out = {"sent": 0, "failed": 0, "dry_run": 0, "skipped": 0}
    if not s.reminders_enabled:
        return out
    done_today = await sent_today(store, now)
    cands = await store.rpc("reminder_candidates", {"p_now": now.isoformat()})
    for c in cands[: s.reminder_max_per_run]:
        if done_today >= s.reminder_daily_cap:
            out["skipped"] += 1
            continue
        try:       # ÖNCE kaydı yaz: aynı gün ikinci kayıt benzersiz kısıtla reddedilir (tekrar gönderim yok)
            row = (await store.rm_insert("reminder_log", {"user_id": c["user_id"], "roadmap_id": c["roadmap_id"],
                                                          "kind": c["kind"], "local_date": c["local_date"]}))[0]
        except DuplicateError:
            out["skipped"] += 1
            continue
        done_today += 1
        if s.reminder_dry_run:
            await store.rm_update("reminder_log", {"id": svc.eq(row["id"])}, {"status": "dry_run"})
            out["dry_run"] += 1
            continue
        try:
            tasks = await todays_tasks(store, c["roadmap_id"], c["local_date"])
            subject, text, html = emails.build(c, tasks)
            await mail(c["email"], subject, text, html, headers=emails.unsub_headers(c))
            await store.rm_update("reminder_log", {"id": svc.eq(row["id"])},
                                  {"status": "sent", "sent_at": datetime.now(timezone.utc).isoformat()})
            out["sent"] += 1
        except MailError as e:
            await store.rm_update("reminder_log", {"id": svc.eq(row["id"])}, {"status": "failed", "error": str(e)[:100]})
            out["failed"] += 1
        except Exception as e:
            log.exception("Hatırlatma hatası")
            await store.rm_update("reminder_log", {"id": svc.eq(row["id"])}, {"status": "failed", "error": type(e).__name__})
            out["failed"] += 1
        await sleep(s.reminder_send_interval_s)
    return out


async def mark_missed_all(store, now: datetime | None = None) -> int:
    """Etkin rotalarda dünkü açık aşamaları 'missed' yapar ve görevleri yeniden dengeler (kullanıcı girmese de plan güncel kalır)."""
    now = now or datetime.now(timezone.utc)
    n = 0
    for rm in await store.rm_select("roadmaps", {"status": "eq.active"}):
        prefs = await svc.get_prefs(store, rm["user_id"])
        try:
            r = await svc.sync_progress(store, rm, svc.local_today(prefs.get("timezone"), now))
            n += len(r["missed"])
        except Exception:
            log.exception("Yeniden dengeleme hatası (%s)", rm["id"])
    return n
