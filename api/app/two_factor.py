"""E-posta ile iki adımlı doğrulama (2FA): çekirdek mantık ve oturum bekçisi.

Akış: kullanıcı parolasıyla giriş yapar (Supabase oturumu açılır) → API oturum için 6 haneli bir kod üretip e-postaya
gönderir → kullanıcı kodu girer → o OTURUM (JWT'deki `session_id`) "doğrulandı" sayılır. Doğrulanmamış bir oturumla
bu uç noktalar dışındaki HİÇBİR API isteği geçmez (TwoFactorGuard). Böylece parola tek başına veriye erişim sağlamaz;
arayüzü atlayıp doğrudan API'ye gitmek de işe yaramaz.

Güvenlik kararları:
- Kod yalnızca HMAC özeti olarak saklanır (EMAIL_2FA_SECRET); düz kod ne veritabanına ne günlüğe yazılır.
- Kod oturuma bağlıdır; başka bir oturumda ya da başka kullanıcıda geçmez. Süre: EMAIL_2FA_CODE_TTL_S (10 dk).
- Hatalı deneme sınırı (5) sayaç ATOMİK artırılarak uygulanır; dolunca kod yakılır, yenisi istenir.
- Gönderim sınırı: 60 sn aralık, saatte en çok 5 kod.
- Doğrulanmış oturum EMAIL_2FA_SESSION_DAYS (30) gün geçerlidir; sonra yeniden kod istenir.
Bekçi saf ASGI'dir (SSE akışlarını bozmaz) ve yalnızca standart kütüphane kullanır (active_guard.py ile aynı desen)."""
import asyncio
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

CODE_RE = re.compile(r"^\d{6}$")

MESSAGE = "İki adımlı doğrulama gerekli. Lütfen e-postanıza gelen kodu girin."
MESSAGE_EN = "Two-step verification is required. Please enter the code sent to your email."
UNAVAILABLE = "Doğrulama durumu şu anda sorgulanamıyor. Lütfen tekrar deneyin."
UNAVAILABLE_EN = "Verification status cannot be checked right now. Please try again."

# Doğrulanmamış oturumun bile erişebildiği yollar (kod isteme/girme ve izleme)
EXEMPT = {("GET", "/health"), ("GET", "/api/auth/2fa/status"), ("POST", "/api/auth/2fa/send"),
          ("POST", "/api/auth/2fa/verify")}   # yalnızca bu tam yollar; ön ek eşleşmesi kullanılmaz
DEFAULT_TTL = 300.0


# ---------------------------------------------------------------------------------------------
# Kod üretimi ve doğrulaması
def new_code() -> str:
    """6 haneli, kriptografik olarak rastgele kod (baştaki sıfırlar korunur)."""
    return f"{secrets.randbelow(10**6):06d}"


def normalize_code(raw: str | None) -> str | None:
    """Kullanıcının yazdığı kodu sadeleştirir ('123 456', '123-456'); 6 hane değilse None."""
    s = re.sub(r"[\s\-]", "", raw or "")
    return s if CODE_RE.match(s) else None


def hash_code(secret: str, session_id: str, code: str) -> str:
    return hmac.new(secret.encode(), f"{session_id}:{code}".encode(), hashlib.sha256).hexdigest()


def check_code(secret: str, session_id: str, code: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_code(secret, session_id, code), stored_hash or "")


def mask_email(email: str | None) -> str:
    """'ahmet@gmail.com' → 'ah***@gmail.com' (kullanıcıya hangi adrese gittiğini gösterir, adresi ifşa etmez)."""
    if not email or "@" not in email:
        return ""
    local, _, domain = email.partition("@")
    return f"{local[:2]}{'*' * max(len(local) - 2, 3)}@{domain}"


def build_message(lang: str, site_name: str, code: str, ttl_minutes: int,
                  logo_url: str = "https://yzders.com/logo-amblem.png") -> tuple[str, str, str]:
    """(konu, düz metin, html) — kod hem konuda hem gövdede: bildirimde görünsün, kopyalanması kolay olsun."""
    if lang == "en":
        subject = f"{code} is your {site_name} sign-in code"
        title = "Your sign-in code"
        hello = "Hello,"
        intro = f"Enter this code to finish signing in to your {site_name} account."
        validity = f"It is valid for {ttl_minutes} minutes. Never share this code with anyone."
        warning = "If you did not try to sign in, someone may know your password: please change it."
        footer = f"This email was sent because of activity on your {site_name} account."
    else:
        lang = "tr"
        subject = f"{site_name} giriş kodunuz: {code}"
        title = "Giriş doğrulama kodunuz"
        hello = "Merhaba,"
        intro = f"{site_name} hesabınıza girişi tamamlamak için aşağıdaki kodu girin."
        validity = f"Kod {ttl_minutes} dakika geçerlidir. Bu kodu kimseyle paylaşmayın."
        warning = ("Giriş yapmaya çalışan siz değilseniz parolanız başkasının eline geçmiş olabilir: "
                   "lütfen parolanızı değiştirin.")
        footer = f"Bu e-posta {site_name} hesabınızla ilgili bir işlem nedeniyle gönderildi."
    text = f"{title}: {code}\n\n{intro}\n{validity}\n{warning}\n"
    return subject, text, _html_message(lang, title, hello, intro, code, validity, warning, footer, site_name, logo_url)


def _html_message(lang: str, title: str, hello: str, intro: str, code: str, validity: str,
                  warning: str, footer: str, site_name: str, logo_url: str) -> str:
    """Parola yenileme e-postasıyla aynı kart görünümü. E-posta istemcileri için tablo + satır içi stil."""
    e = html.escape
    font = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
    small = f"{font};font-size:13px;line-height:22px;color:#6b7280"
    return f"""<!doctype html>
<html lang="{lang}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;padding:0;background-color:#f3f4f6">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{e(validity)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f3f4f6">
<tr><td align="center" style="padding:32px 12px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
         style="max-width:560px;background-color:#ffffff;border:1px solid #e5e7eb;border-radius:12px">
  <tr><td align="center" style="padding:32px 40px 0">
    <img src="{e(logo_url)}" width="56" height="56" alt="{e(site_name)}" style="display:block;border:0">
    <h1 style="{font};font-size:24px;line-height:32px;color:#111827;margin:24px 0 0">{e(title)}</h1>
  </td></tr>
  <tr><td style="padding:24px 40px 0;{font};font-size:15px;line-height:24px;color:#374151">
    <p style="margin:0 0 12px">{e(hello)}</p>
    <p style="margin:0">{e(intro)}</p>
  </td></tr>
  <tr><td align="center" style="padding:24px 40px">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0">
    <tr><td align="center" style="background-color:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;padding:16px 24px 16px 32px;font-family:Consolas,Menlo,'Courier New',monospace;font-size:34px;line-height:42px;font-weight:700;letter-spacing:8px;color:#4338ca;white-space:nowrap">{e(code)}</td></tr>
    </table>
  </td></tr>
  <tr><td style="padding:0 40px 32px">
    <p style="{small};margin:0 0 8px">{e(validity)}</p>
    <p style="{small};margin:0">{e(warning)}</p>
  </td></tr>
  </table>
  <p style="{font};font-size:12px;line-height:18px;color:#9ca3af;margin:20px 0 0">{e(footer)}</p>
</td></tr>
</table>
</body>
</html>"""


def validate_config(s: Any) -> None:
    """2FA açıkken eksik/zayıf ayar varsa başlangıçta hata verir (yarım yapılandırma herkesi kilitlerdi)."""
    if not s.email_2fa_enabled:
        return
    sorunlar = []
    if len(s.email_2fa_secret or "") < 32:
        sorunlar.append("EMAIL_2FA_SECRET en az 32 karakter olmalı (örn. `openssl rand -hex 32`)")
    if not s.smtp_host:
        sorunlar.append("SMTP_HOST tanımlı değil (kod e-postası gönderilemez)")
    if not s.smtp_from:
        sorunlar.append("SMTP_FROM tanımlı değil")
    if not s.supabase_url or not s.supabase_service_role_key:
        sorunlar.append("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY tanımlı değil")
    if sorunlar:
        raise RuntimeError("EMAIL_2FA_ENABLED=true ama yapılandırma eksik: " + "; ".join(sorunlar))


# ---------------------------------------------------------------------------------------------
# Oturum bekçisi
def cache_key(session_id: str, user_id: str) -> str:
    """Önbellek anahtarı oturum VE kullanıcıdır: başka kullanıcının jetonu aynı oturum kimliğini taşısa bile önbellekten geçemez."""
    return f"{session_id}:{user_id}"


class VerifiedCache:
    """Yalnızca OLUMLU sonuçları kısa süre önbelleğe alır (her istekte veritabanına gidilmesin). Olumsuz asla önbelleğe alınmaz."""

    def __init__(self, ttl: float = DEFAULT_TTL, clock: Callable[[], float] = time.monotonic):
        self.ttl, self.clock = ttl, clock
        self._d: dict[str, float] = {}

    def ok(self, session_id: str) -> bool:
        exp = self._d.get(session_id)
        if exp is not None and exp > self.clock():
            return True
        self._d.pop(session_id, None)
        return False

    def set(self, session_id: str) -> None:
        if len(self._d) > 5000:
            self._d.clear()
        self._d[session_id] = self.clock() + self.ttl

    def invalidate(self, session_id: str | None = None) -> None:
        if session_id is None:
            self._d.clear()
        else:
            self._d.pop(session_id, None)


VERIFIED_CACHE = VerifiedCache()


class TwoFactorGuard:
    """Geçerli ama 2FA'sı doğrulanmamış oturumları API'de durdurur (403, code=2fa_required).
    - Geçersiz/eksik jeton burada karara bağlanmaz; 401'i ilgili uç nokta verir.
    - `session_id` taleği olmayan jeton doğrulanmış sayılmaz (güvenli taraf).
    - Doğrulama durumu sorgulanamazsa istek GEÇİRİLMEZ (503): güvenlik kapısı açık kalmaz."""

    def __init__(self, app: Any, decode: Callable[[str], dict],
                 is_verified: Callable[[str, str], Awaitable[bool]],
                 enabled: Callable[[], bool] = lambda: True, cache: VerifiedCache | None = None):
        self.app, self.decode, self.is_verified, self.enabled = app, decode, is_verified, enabled
        self.cache = cache if cache is not None else VERIFIED_CACHE

    @staticmethod
    def _english(scope: dict) -> bool:
        for k, v in scope.get("headers", []):
            if k == b"x-lang":
                return v.decode("latin-1").strip().lower().startswith("en")
        for k, v in scope.get("headers", []):
            if k == b"accept-language":
                return v.decode("latin-1").strip().lower().startswith("en")
        return False

    @staticmethod
    def _bearer(scope: dict) -> str | None:
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                parts = v.decode("latin-1").split(" ", 1)
                if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                    return parts[1].strip()
        return None

    @staticmethod
    async def _reply(send: Any, status: int, detail: str, code: str) -> None:
        body = json.dumps({"detail": detail, "code": code}, ensure_ascii=False).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        path = scope.get("path") or ""
        if (scope["type"] != "http" or scope.get("method") == "OPTIONS"
                or (scope.get("method"), path) in EXEMPT or not self.enabled()):
            return await self.app(scope, receive, send)
        token = self._bearer(scope)
        if not token:
            return await self.app(scope, receive, send)
        try:
            claims = await asyncio.to_thread(self.decode, token)
        except Exception:
            return await self.app(scope, receive, send)
        if not isinstance(claims, dict) or not claims.get("sub"):
            return await self.app(scope, receive, send)
        en = self._english(scope)
        sid, uid = claims.get("session_id"), str(claims["sub"])
        if not sid:
            return await self._reply(send, 403, MESSAGE_EN if en else MESSAGE, "2fa_required")
        sid = str(sid)
        key = cache_key(sid, uid)
        if self.cache.ok(key):
            return await self.app(scope, receive, send)
        try:
            verified = await self.is_verified(sid, uid)
        except Exception:
            log.error("2FA durumu sorgulanamadı (kullanıcı %s)", uid, exc_info=True)
            return await self._reply(send, 503, UNAVAILABLE_EN if en else UNAVAILABLE, "2fa_unavailable")
        if not verified:
            return await self._reply(send, 403, MESSAGE_EN if en else MESSAGE, "2fa_required")
        self.cache.set(key)
        return await self.app(scope, receive, send)
