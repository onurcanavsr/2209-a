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
    li = "".join(f"<li>{escape(x[2:])}</li>" for x in lines)
    html = (f"<p>{greet}</p><p>{escape(intro)}</p>"
            + (f"<p><strong>{'Bugünün görevleri' if tr else 'Today' + chr(39) + 's tasks'}</strong></p><ul>{li}</ul>" if li else "")
            + f'<p><a href="{escape(open_url)}">{cta}</a></p>'
            + (f'<p style="color:#666;font-size:13px">{foot}<a href="{escape(unsub_url)}">{"kapat" if tr else "unsubscribe"}</a></p>' if unsub_url else ""))
    return subject, text, html


def unsub_headers(c: dict) -> dict[str, str] | None:
    _, url = links(c["roadmap_id"], c.get("unsubscribe_token"))
    if not url:
        return None
    return {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
