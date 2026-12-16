"""Herkese açık iletişim formu: ileti veritabanına yazılmaz, CONTACT_EMAIL adresine e-postayla gönderilir."""
import logging
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..config import get_settings
from ..mailer import send_mail

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/contact", tags=["contact"])

EMAIL_RE = re.compile(r"^[^@\s,;<>\"]+@[^@\s,;<>\".]+(?:\.[^@\s,;<>\".]+)+$")   # alan adı parçaları nokta içermez (ReDoS önlemi)
WINDOW_S = 3600
PER_IP = 3      # bir adresten saatte
TOTAL = 20      # toplam saatte (SMTP kotası giriş kodlarına da lazım)
_sent: list[tuple[float, str]] = []


class ContactIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=200)
    message: str = Field(min_length=10, max_length=3000)
    website: str = Field(default="", max_length=200)   # bot tuzağı: insanlar bu alanı görmez


def mailer():
    return send_mail


def _ip(request: Request) -> str:
    # Caddy gerçek istemci adresini X-Forwarded-For'un sonuna yazar
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[-1].strip() or (request.client.host if request.client else "?")


@router.post("")
async def contact(body: ContactIn, request: Request, send=Depends(mailer)):
    if body.website:
        return {"sent": True}
    name = " ".join(body.name.split())
    email = body.email.strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Geçerli bir e-posta adresi girin.")

    now, ip = time.monotonic(), _ip(request)
    _sent[:] = [(t, i) for t, i in _sent if now - t < WINDOW_S]
    if len(_sent) >= TOTAL or sum(i == ip for _, i in _sent) >= PER_IP:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Çok fazla ileti gönderildi. Bir süre sonra yeniden deneyin.")
    _sent.append((now, ip))

    s = get_settings()
    text = f"Ad Soyad: {name}\nE-posta: {email}\n\n{body.message.strip()}\n"
    try:
        await send(s.contact_email, f"{s.site_name} iletişim formu: {name}", text, None, {"Reply-To": email})
    except Exception as e:
        log.error("İletişim e-postası gönderilemedi: %s", type(e).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "İleti gönderilemedi. Lütfen e-postayla yazın.")
    return {"sent": True}
