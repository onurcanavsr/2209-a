"""Hatırlatma e-postası şablonları (TR/EN). Kısa, suçlamayan, eyleme dönük; her e-postada tek tıkla kapatma bağlantısı."""
from __future__ import annotations

from html import escape

from ..config import get_settings


def links(roadmap_id: str, token: str | None) -> tuple[str, str | None]:
    base = get_settings().site_url.rstrip("/")
    return f"{base}/rota/{roadmap_id}", (f"{base}/rota/abonelik?t={token}" if token else None)


def build(c: dict, tasks: list[dict], lang: str = "tr") -> tuple[str, str, str]:
    """c: reminder_candidates satırı; tasks: bugünün görevleri [{tool, minutes}]. → (konu, düz metin, HTML)."""
    open_url, unsub_url = links(c["roadmap_id"], c.get("unsubscribe_token"))
    title = c["title"]
    kind = c["kind"]
    n = len(tasks)
    mins = sum(t.get("minutes", 0) for t in tasks)
    tr = lang != "en"
    names = {
        "tr": {"summary": "Özet", "qa": "Belgeye soru sor", "cards": "Kartlar", "review": "Kart tekrarı", "audio": "Dinle",
               "quiz": "Test", "read": "Oku", "assessment": "Değerlendirme testi"},
        "en": {"summary": "Summary", "qa": "Ask the document", "cards": "Cards", "review": "Card review", "audio": "Listen",
               "quiz": "Quiz", "read": "Read", "assessment": "Assessment quiz"},
    }["tr" if tr else "en"]
    lines = [f"• {names.get(t['tool'], t['tool'])} ({t.get('minutes', 0)} " + ("dk" if tr else "min") + ")" for t in tasks[:8]]

    if kind == "assessment_due":
        subject = f"{title}: ölçüm testin hazır" if tr else f"{title}: your check-in quiz is ready"
        intro = ("Kısa bir değerlendirme testi seni bekliyor. Öğrendiklerinin ne kadarının kaldığını birlikte görelim." if tr
                 else "A short check-in quiz is waiting. Let's see how much has stuck.")
    elif kind == "inactive":
        subject = (f"{title}: kaldığın yerden devam edelim mi?" if tr else f"{title}: shall we pick up where you left off?")
        intro = (f"{c.get('inactive_days', 2)} gündür çalışma planına girmedin. Sorun değil, planın sınav tarihine göre "
                 "yeniden dengelendi; bugün küçük bir adımla başlayabilirsin." if tr else
                 f"You haven't opened your plan for {c.get('inactive_days', 2)} days. No worries: it has been rebalanced for your exam date. "
                 "A small step today is enough to get going.")
    elif kind == "missed_task":
        subject = (f"{title}: bugün {n} görev seni bekliyor" if tr else f"{title}: {n} tasks are waiting today")
        intro = ("Dünkü görevlerin tamamlanmadı. Sorun değil, planını senin için yeniden dengeledik." if tr else
                 "Some of yesterday's tasks weren't finished. No problem, we rebalanced your plan for you.")
    else:
        subject = (f"{title}: bugünün planı hazır ({mins} dk)" if tr else f"{title}: today's plan is ready ({mins} min)")
        intro = "Bugünkü çalışma planın hazır." if tr else "Today's study plan is ready."

    cta = "Rotama dön" if tr else "Open my plan"
    foot = ("Hatırlatmaları kapatmak için: " if tr else "Turn these reminders off: ")
    greet = "Merhaba," if tr else "Hi,"
    body_tasks = ("Bugünün görevleri:\n" if tr else "Today's tasks:\n") + "\n".join(lines) if lines else ""
    text = f"{greet}\n\n{intro}\n\n{body_tasks}\n\n{cta}: {open_url}\n" + (f"\n{foot}{unsub_url}\n" if unsub_url else "")
    html = _html(tr, intro, title, tasks[:8], names, n, mins, cta, open_url, foot, unsub_url)
    return subject, text, html


# E-posta istemcileri (Gmail, Outlook) <style>/flex/grid'i güvenilir işlemez: tablo + satır içi stil kullanılır.
_PRI, _TXT, _MUT, _BG, _BD = "#2B6B70", "#14262E", "#5A6B73", "#F1F4F6", "#D3DCE0"


def _html(tr, intro, title, tasks, names, n, mins, cta, open_url, foot, unsub_url) -> str:
    site = escape(get_settings().site_name)
    base = escape(get_settings().site_url.rstrip("/"))
    dk = "dk" if tr else "min"
    rows = "".join(
        f'<tr><td style="padding:10px 0;border-bottom:1px solid {_BD};font-size:15px;color:{_TXT}">'
        f'<span style="color:{_PRI};font-size:12px">&#9679;</span>&nbsp;&nbsp;{escape(names.get(t["tool"], t["tool"]))}</td>'
        f'<td align="right" style="padding:10px 0;border-bottom:1px solid {_BD};font-size:14px;color:{_MUT};white-space:nowrap">'
        f'{int(t.get("minutes", 0))} {dk}</td></tr>'
        for t in tasks
    )
    chip = ""
    if n:
        label = (f"{n} görev &middot; {mins} dk" if tr else f"{n} tasks &middot; {mins} min")
        chip = (f'<p style="margin:0 0 20px"><span style="display:inline-block;background:#E4EEF0;color:{_PRI};'
                f'font-size:13px;font-weight:bold;padding:5px 12px;border-radius:999px">{label}</span></p>')
    task_block = ""
    if rows:
        task_block = (f'<p style="margin:0 0 4px;font-size:13px;font-weight:bold;letter-spacing:.04em;text-transform:uppercase;color:{_MUT}">'
                      f'{"Bugünün görevleri" if tr else "Today" + chr(39) + "s tasks"}</p>'
                      f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 28px">{rows}</table>')
    unsub = (f'<p style="margin:12px 0 0;font-size:12px;color:{_MUT}">{escape(foot)}'
             f'<a href="{escape(unsub_url)}" style="color:{_MUT};text-decoration:underline">{"kapat" if tr else "unsubscribe"}</a></p>') if unsub_url else ""
    return (
        f'<!doctype html><html lang="{"tr" if tr else "en"}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        f'<body style="margin:0;padding:0;background:{_BG}">'
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(intro)}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{_BG};padding:24px 12px"><tr><td align="center">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border:1px solid {_BD};border-radius:14px;overflow:hidden;font-family:Segoe UI,Helvetica,Arial,sans-serif;color:{_TXT}">'
        f'<tr><td style="background:{_PRI};padding:18px 28px"><a href="{base}" style="color:#ffffff;text-decoration:none;font-size:20px;font-weight:bold">{site}</a></td></tr>'
        f'<tr><td style="padding:28px 28px 8px">'
        f'<p style="margin:0 0 6px;font-size:13px;color:{_MUT}">{escape(title)}</p>'
        f'<p style="margin:0 0 6px;font-size:22px;line-height:1.3;font-weight:bold">{"Merhaba," if tr else "Hi,"}</p>'
        f'<p style="margin:0 0 20px;font-size:16px;line-height:1.6">{escape(intro)}</p>'
        f'{chip}{task_block}'
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 8px"><tr><td style="background:{_PRI};border-radius:10px">'
        f'<a href="{escape(open_url)}" style="display:inline-block;padding:14px 28px;color:#ffffff;font-size:16px;font-weight:bold;text-decoration:none">{cta}</a>'
        f'</td></tr></table></td></tr>'
        f'<tr><td style="padding:20px 28px 26px;border-top:1px solid {_BD}">'
        f'<p style="margin:0;font-size:12px;line-height:1.5;color:{_MUT}">{"Bu e-posta, öğrenme rotanız için gönderildi." if tr else "This email was sent for your study plan."}</p>{unsub}</td></tr>'
        f'</table></td></tr></table></body></html>'
    )


def unsub_headers(c: dict) -> dict[str, str] | None:
    _, url = links(c["roadmap_id"], c.get("unsubscribe_token"))
    if not url:
        return None
    return {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
