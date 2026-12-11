"""Hatırlatma e-postası şablonları (TR/EN, düz metin + HTML). Kısa, suçlamayan, eyleme dönük; ısrarcı dizi yok."""
from html import escape

INACTIVE_LONG_DAYS = 5

TEXTS = {
    "tr": {
        "subject_tasks": "{title} rotan: bugün {minutes} dakikalık {n} görev seni bekliyor",
        "subject_assess": "{title} rotan: ölçüm testin hazır",
        "subject_back": "{title}: planını sınav tarihine göre yeniden kuralım mı?",
        "hello": "Merhaba,",
        "missed": "Sorun değil, planını senin için yeniden dengeledik.",
        "tasks_today": "Bugünün görevleri:",
        "assess": "Ölçüm testin hazır. Birkaç dakikanı ayırman yeterli.",
        "back": "Bir süredir uğramadın. Sınav tarihine göre planını yeniden kurabiliriz; ayarlardan günlük süreni değiştirmen yeterli.",
        "button": "Rotama dön",
        "settings": "Hatırlatma ayarlarını değiştir",
        "unsub": "Bu hatırlatmaları kapat",
        "footer": "Bu e-postayı, öğrenme rotası hatırlatmalarını açık tuttuğun için aldın.",
        "min": "dk",
    },
    "en": {
        "subject_tasks": "Your {title} roadmap: {n} tasks ({minutes} min) are waiting today",
        "subject_assess": "Your {title} roadmap: your assessment is ready",
        "subject_back": "{title}: shall we rebuild your plan around your exam date?",
        "hello": "Hi,",
        "missed": "No worries, we have rebalanced your plan for you.",
        "tasks_today": "Today's tasks:",
        "assess": "Your assessment is ready. It only takes a few minutes.",
        "back": "You haven't visited for a while. We can rebuild your plan around your exam date; just change your daily time in the settings.",
        "button": "Back to my roadmap",
        "settings": "Change reminder settings",
        "unsub": "Turn these reminders off",
        "footer": "You are receiving this email because you have study reminders turned on.",
        "min": "min",
    },
}


def links(site_url: str, roadmap_id: str, token: str | None) -> dict[str, str]:
    base = site_url.rstrip("/")
    return {"roadmap": f"{base}/rota/{roadmap_id}", "settings": f"{base}/hesap",
            "unsub": f"{base}/rota/abonelik?t={token}" if token else f"{base}/hesap"}


def build(c: dict, tasks: list[dict], site_url: str, site_name: str = "yzders") -> tuple[str, str, str]:
    """c: reminder_candidates satırı; tasks: bugünün bekleyen görevleri [{tool, minutes, label}]. Döner: (konu, düz metin, html)."""
    lang = "en" if c.get("lang") == "en" else "tr"
    t = TEXTS[lang]
    title = (c.get("title") or "").strip()[:80] or "—"
    minutes = sum(int(x.get("minutes") or 0) for x in tasks)
    kind = c.get("kind")
    lk = links(site_url, str(c.get("roadmap_id")), c.get("unsubscribe_token"))
    body: list[str] = [t["hello"]]
    if kind == "assessment_due":
        subject = t["subject_assess"].format(title=title)
        body.append(t["assess"])
    elif kind == "inactive" and int(c.get("inactive_days") or 0) >= INACTIVE_LONG_DAYS:
        subject = t["subject_back"].format(title=title)
        body.append(t["back"])
    else:
        subject = t["subject_tasks"].format(title=title, n=len(tasks) or 1, minutes=minutes or 0)
        if int(c.get("missed_tasks") or 0) > 0:
            body.append(t["missed"])
        if tasks:
            body.append(t["tasks_today"])
    items = [f"- {x['label']} ({int(x['minutes'])} {t['min']})" for x in tasks] if kind not in ("assessment_due",) and not (
        kind == "inactive" and int(c.get("inactive_days") or 0) >= INACTIVE_LONG_DAYS) else []
    text = "\n".join(
        [body[0], ""] + body[1:] + ([""] + items if items else []) +
        ["", f"{t['button']}: {lk['roadmap']}", "", f"{t['settings']}: {lk['settings']}", f"{t['unsub']}: {lk['unsub']}", "", t["footer"]])
    li = "".join(f"<li>{escape(x['label'])} ({int(x['minutes'])} {t['min']})</li>" for x in tasks) if items else ""
    html = (f'<div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#1f2937;line-height:1.5">'
            f'<h2 style="font-size:18px;margin:0 0 12px">{escape(site_name)}</h2>'
            + "".join(f"<p>{escape(b)}</p>" for b in body)
            + (f"<ul>{li}</ul>" if li else "")
            + f'<p><a href="{escape(lk["roadmap"])}" style="background:#1d4ed8;color:#fff;padding:10px 16px;border-radius:6px;'
              f'text-decoration:none;display:inline-block">{escape(t["button"])}</a></p>'
            f'<p style="font-size:12px;color:#6b7280"><a href="{escape(lk["settings"])}">{escape(t["settings"])}</a> · '
            f'<a href="{escape(lk["unsub"])}">{escape(t["unsub"])}</a><br>{escape(t["footer"])}</p></div>')
    return subject, text, html


def unsub_headers(site_url: str, api_url: str, token: str | None) -> dict[str, str]:
    """RFC 8058 tek tıkla abonelikten çıkma. API adresi yapılandırılmamışsa yalnızca web bağlantısı verilir."""
    if not token:
        return {}
    web = f"{site_url.rstrip('/')}/rota/abonelik?t={token}"
    if api_url:
        one = f"{api_url.rstrip('/')}/api/reminders/unsubscribe?t={token}"
        return {"List-Unsubscribe": f"<{one}>, <{web}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return {"List-Unsubscribe": f"<{web}>"}
