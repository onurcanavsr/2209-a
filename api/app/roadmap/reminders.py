"""Hatırlatma e-postaları: adayları al → günlüğe yaz (kilit) → e-postayı kur → gönder → durumu güncelle.

Koruma katmanları: kullanıcının seçtiği mod/saat/haftalık sınır (SQL adayları süzer); unique(user_id, local_date) ile
günde en çok bir e-posta ve ÖNCE kayıt sonra gönderim; tur başına ve günlük toplam üst sınır; gönderimler arası bekleme;
REMINDER_DRY_RUN; devre dışı hesaplara gönderim yok (SQL); her e-postada tek tıkla kapatma."""
import asyncio
import logging
from datetime import date

from ..mailer import MailError, send_mail
from . import emails, service

log = logging.getLogger(__name__)

TOOL_LABEL = {
    "tr": {"summary": "Özet oku", "audio": "Sesli dinle", "qa": "Soru sor", "cards": "Kart çalış", "quiz": "Mini test çöz",
           "review": "Kart tekrarı", "assessment": "Ölçüm testi", "read": "Metni oku", "notes": "Not al"},
    "en": {"summary": "Read the summary", "audio": "Listen", "qa": "Ask questions", "cards": "Study cards", "quiz": "Take a mini quiz",
           "review": "Card review", "assessment": "Assessment", "read": "Read the text", "notes": "Take notes"},
}


async def todays_tasks(store, c: dict) -> list[dict]:
    """Aday için bugünün (yerel tarih) bekleyen görevleri: [{tool, minutes, label}]."""
    uid, rid = c["user_id"], c["roadmap_id"]
    lang = "en" if c.get("lang") == "en" else "tr"
    stages = await store.rm_select("roadmap_stages", uid, {"roadmap_id": f"eq.{rid}", "scheduled_date": f"eq.{c['local_date']}"})
    if not stages:
        return []
    topics = {t["position"]: t["title"] for t in await store.rm_select("roadmap_topics", uid, {"roadmap_id": f"eq.{rid}"})}
    out = []
    for s in stages:
        for t in await store.rm_select("roadmap_tasks", uid, {"stage_id": f"eq.{s['id']}", "status": "eq.todo"}, order="position.asc"):
            label = TOOL_LABEL[lang].get(t["tool"], t["tool"])
            if t.get("topic_position") in topics:
                label += f" – {topics[t['topic_position']]}"
            out.append({"tool": t["tool"], "minutes": t["minutes"], "label": label})
    return out


async def tick(store, s, send=send_mail, sleep=asyncio.sleep) -> dict:
    """Bir hatırlatma turu. Döner: {"sent", "dry_run", "failed", "skipped"} sayaçları."""
    stats = {"sent": 0, "dry_run": 0, "failed": 0, "skipped": 0}
    if not s.reminders_enabled:
        return stats
    sent_today = await store.count_reminders_sent_today()
    for c in await store.reminder_candidates(limit=s.reminder_max_per_run):
        if sent_today >= s.reminder_daily_cap:          # SMTP planının günlük sınırı
            break
        tasks = await todays_tasks(store, c)
        if c["kind"] in ("daily_plan", "missed_task") and not tasks and not int(c.get("missed_tasks") or 0):
            stats["skipped"] += 1                       # bugün yapılacak bir şey yok: e-posta gönderme
            continue
        if not await store.claim_reminder(c["user_id"], c["roadmap_id"], c["kind"], str(c["local_date"])):
            stats["skipped"] += 1                       # başka tur/işçi aldı: tekrar gönderim yok
            continue
        if s.reminder_dry_run:
            await store.finish_reminder(c["user_id"], str(c["local_date"]), "dry_run")
            stats["dry_run"] += 1
            continue
        try:
            token = c.get("unsubscribe_token") or (await service.get_prefs(store, c["user_id"])).get("unsubscribe_token")
            c = {**c, "unsubscribe_token": token}
            subject, text, html = emails.build(c, tasks, s.site_url, s.site_name)
            await send(c["email"], subject, text, html, headers=emails.unsub_headers(s.site_url, s.api_public_url, token))
            await store.finish_reminder(c["user_id"], str(c["local_date"]), "sent")
            stats["sent"] += 1
            sent_today += 1
        except MailError as e:
            await store.finish_reminder(c["user_id"], str(c["local_date"]), "failed", str(e)[:100])
            stats["failed"] += 1
        except Exception as e:
            log.exception("Hatırlatma gönderilemedi")
            await store.finish_reminder(c["user_id"], str(c["local_date"]), "failed", type(e).__name__)
            stats["failed"] += 1
        await sleep(s.reminder_send_interval_s)          # SMTP'ye yumuşak hız
    return stats
