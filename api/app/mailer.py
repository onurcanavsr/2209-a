"""SMTP ile e-posta gönderimi (standart kütüphane; ek bağımlılık yok). Brevo, Mailgun, Gmail, Mailpit vb. ile çalışır.
Senkron smtplib iş parçacığında çalıştırılır; olay döngüsünü bloklamaz."""
import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from .config import get_settings

log = logging.getLogger(__name__)


class MailError(Exception):
    pass


def _send_sync(to: str, subject: str, text: str, html: str | None, headers: dict[str, str] | None = None) -> None:
    s = get_settings()
    if not s.smtp_host:
        raise MailError("SMTP yapılandırılmamış")
    if any(c in to for c in "\r\n,;<>"):    # başlık enjeksiyonu / çoklu alıcı engeli
        raise MailError("Geçersiz alıcı")
    msg = EmailMessage()
    msg["From"] = formataddr((s.smtp_from_name, s.smtp_from))
    msg["To"] = to
    msg["Subject"] = subject
    for k, v in (headers or {}).items():     # ör. List-Unsubscribe; satır sonu içeren değer reddedilir
        if any(c in k + v for c in "\r\n"):
            raise MailError("Geçersiz başlık")
        msg[k] = v
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    try:
        if s.smtp_ssl:    # 465: baştan TLS
            smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_s, context=ctx)
        else:             # 587: STARTTLS
            smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_s)
        with smtp:
            if not s.smtp_ssl and s.smtp_starttls:
                smtp.starttls(context=ctx)
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(type(e).__name__) from e   # ayrıntı (kimlik bilgisi içerebilir) günlüğe taşınmaz


async def send_mail(to: str, subject: str, text: str, html: str | None = None,
                    headers: dict[str, str] | None = None) -> None:
    await asyncio.to_thread(_send_sync, to, subject, text, html, headers)
