"""E-posta 2FA uç noktaları. Doğrulanmamış (ama geçerli) oturum yalnızca bunlara erişebilir (bkz. two_factor.TwoFactorGuard).
GET  /api/auth/2fa/status  → {enabled, verified, email}
POST /api/auth/2fa/send    → oturum için kod üretip e-postaya gönderir
POST /api/auth/2fa/verify  → kodu doğrular; başarılıysa OTURUM doğrulanmış sayılır"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..auth import CurrentUser, get_current_user
from ..config import get_settings
from ..i18n import Lang, get_lang, translate
from ..mailer import MailError, send_mail
from ..store import get_store
from ..two_factor import (VERIFIED_CACHE, build_message, cache_key, check_code, hash_code, mask_email, new_code, normalize_code)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth/2fa", tags=["2fa"])


def mailer() -> Callable[..., Awaitable[None]]:
    """Testlerde değiştirilebilsin diye bağımlılık olarak sunulur."""
    return send_mail


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fail(code: int, msg: str, lang: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": translate(msg, lang), **extra}, status_code=code)


def _sid(user: CurrentUser) -> str:
    if not user.session_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Oturum bilgisi eksik. Lütfen çıkış yapıp yeniden giriş yapın.")
    return str(user.session_id)


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@router.get("/status")
async def two_factor_status(user: CurrentUser = Depends(get_current_user), store=Depends(get_store)):
    s = get_settings()
    if not s.email_2fa_enabled:
        return {"enabled": False, "verified": True, "email": ""}
    verified = bool(user.session_id) and await store.is_2fa_verified(str(user.session_id), user.id)
    return {"enabled": True, "verified": verified, "email": mask_email(user.email)}


@router.post("/send")
async def send_code(user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                    send=Depends(mailer), lang: Lang = Depends(get_lang)):
    s = get_settings()
    if not s.email_2fa_enabled:
        return {"enabled": False, "sent": False, "verified": True}
    sid = _sid(user)
    if await store.is_2fa_verified(sid, user.id):
        return {"enabled": True, "sent": False, "verified": True}
    if not user.email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Hesabınızda e-posta adresi yok.")

    ch = await store.get_2fa_challenge(sid)
    if ch:   # yeniden gönderim aralığı
        wait = s.email_2fa_resend_s - int((_now() - _parse(ch["sent_at"])).total_seconds())
        if wait > 0:
            return _fail(429, "Kod az önce gönderildi. Birkaç saniye sonra yeniden isteyin.", lang, retry_after=wait)
    if await store.sum_units_since(user.id, "2fa_send", _now() - timedelta(hours=1)) >= s.email_2fa_max_sends_per_hour:
        return _fail(429, "Çok fazla kod istediniz. Bir süre sonra yeniden deneyin.", lang, retry_after=3600)

    code = new_code()
    await store.put_2fa_challenge(sid, user.id, hash_code(s.email_2fa_secret, sid, code),
                                  _now() + timedelta(seconds=s.email_2fa_code_ttl_s))
    subject, text, html = build_message(lang, s.site_name, code, max(s.email_2fa_code_ttl_s // 60, 1))
    try:
        await send(user.email, subject, text, html)
    except Exception as e:   # kod ve alıcı günlüğe yazılmaz
        log.error("2FA e-postası gönderilemedi: %s", type(e).__name__ if not isinstance(e, MailError) else f"MailError({e})")
        try:
            await store.delete_2fa_challenge(sid)
        except Exception:
            log.warning("Bekleyen kod silinemedi", exc_info=True)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Doğrulama e-postası gönderilemedi. Lütfen biraz sonra tekrar deneyin.")
    await store.log_usage(user.id, "2fa_send", 1)
    return {"enabled": True, "sent": True, "verified": False, "email": mask_email(user.email),
            "resend_after": s.email_2fa_resend_s, "expires_in": s.email_2fa_code_ttl_s}


class VerifyIn(BaseModel):
    code: str = Field(min_length=1, max_length=32)


@router.post("/verify")
async def verify_code(body: VerifyIn, user: CurrentUser = Depends(get_current_user), store=Depends(get_store),
                      lang: Lang = Depends(get_lang)):
    s = get_settings()
    if not s.email_2fa_enabled:
        return {"enabled": False, "verified": True}
    sid = _sid(user)
    if await store.is_2fa_verified(sid, user.id):   # tekrarlanan istek (çift tıklama, ağ yinelemesi)
        return {"enabled": True, "verified": True}
    code = normalize_code(body.code)
    if code is None:
        return _fail(400, "Geçerli bir 6 haneli kod girin.", lang)

    ch = await store.get_2fa_challenge(sid)
    if not ch or ch["user_id"] != user.id or _parse(ch["expires_at"]) <= _now():
        if ch:
            await store.delete_2fa_challenge(sid)
        return _fail(400, "Kod bulunamadı ya da süresi doldu. Yeni kod isteyin.", lang, expired=True)

    # Sayaç, karşılaştırmadan ÖNCE ve atomik artırılır: eşzamanlı isteklerle sınır aşılamaz
    n = await store.bump_2fa_attempts(sid)
    if n is None:
        return _fail(400, "Kod bulunamadı ya da süresi doldu. Yeni kod isteyin.", lang, expired=True)
    if n > s.email_2fa_max_attempts:
        await store.delete_2fa_challenge(sid)
        return _fail(429, "Çok fazla hatalı deneme. Yeni kod isteyin.", lang, expired=True)

    if not check_code(s.email_2fa_secret, sid, code, ch["code_hash"]):
        if n >= s.email_2fa_max_attempts:
            await store.delete_2fa_challenge(sid)
            return _fail(429, "Çok fazla hatalı deneme. Yeni kod isteyin.", lang, expired=True)
        return _fail(400, "Kod hatalı.", lang, remaining=s.email_2fa_max_attempts - n)

    await store.delete_2fa_challenge(sid)   # kod tek kullanımlıktır
    await store.mark_2fa_verified(sid, user.id, _now() + timedelta(days=s.email_2fa_session_days))
    VERIFIED_CACHE.set(cache_key(sid, user.id))
    return {"enabled": True, "verified": True}
