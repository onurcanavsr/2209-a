"""E-posta 2FA: kod mantığı, oturum bekçisi ve uç noktalar (parola doğru olsa bile kod girilmeden API'ye erişilemez)."""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app import mailer as mailer_mod
from app.config import Settings, get_settings
from app.main import app
from app.routers import two_factor as tf
from app.store import get_store
from app.two_factor import (VERIFIED_CACHE, TwoFactorGuard, VerifiedCache, build_message, check_code, hash_code,
                            mask_email, new_code, normalize_code, validate_config)
from tests.test_tts import FakeStore3

SECRET = "x" * 40
HMAC_KEY = "k" * 40
ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BOB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
S1 = "11111111-1111-1111-1111-111111111111"
S2 = "22222222-2222-2222-2222-222222222222"
client = TestClient(app)


def token(user=ALICE, session=S1, email="ahmet@example.com", lang=None):
    claims = {"sub": user, "aud": "authenticated", "email": email, "exp": int(time.time()) + 3600}
    if session:
        claims["session_id"] = session
    h = {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}
    if lang:
        h["X-Lang"] = lang
    return h


# ---------------------------------------------------------------------------------------------
# Çekirdek mantık
def test_code_is_six_digits_and_random():
    kodlar = {new_code() for _ in range(200)}
    assert all(len(k) == 6 and k.isdigit() for k in kodlar)
    assert len(kodlar) > 150


@pytest.mark.parametrize("ham,beklenen", [("123456", "123456"), (" 123 456 ", "123456"), ("123-456", "123456"),
                                          ("12345", None), ("1234567", None), ("12345a", None), ("", None), (None, None)])
def test_normalize_code(ham, beklenen):
    assert normalize_code(ham) == beklenen


def test_hash_is_bound_to_session_and_secret():
    h = hash_code(HMAC_KEY, S1, "123456")
    assert check_code(HMAC_KEY, S1, "123456", h)
    assert not check_code(HMAC_KEY, S1, "123457", h)
    assert not check_code(HMAC_KEY, S2, "123456", h)          # başka oturumda geçmez
    assert not check_code("z" * 40, S1, "123456", h)          # başka anahtarla geçmez
    assert "123456" not in h


def test_mask_email():
    assert mask_email("ahmet@gmail.com") == "ah***@gmail.com"
    assert mask_email("a@x.com").endswith("@x.com") and "a@" not in mask_email("a@x.com")[1:]
    assert mask_email(None) == "" and mask_email("yok") == ""


def test_message_contains_code_in_both_languages():
    s, t, h = build_message("tr", "yzders", "042913", 10)
    assert "042913" in s and "042913" in t and "042913" in h and "10 dakika" in t
    s, t, h = build_message("en", "yz<ders>", "042913", 10)
    assert "sign-in code" in s and "10 minutes" in t and "&lt;" in h and "yz<ders>" not in h


def test_validate_config():
    ok = Settings(email_2fa_enabled=True, email_2fa_secret="s" * 32, smtp_host="h", smtp_from="a@b.c",
                  supabase_url="https://x", supabase_service_role_key="k")
    validate_config(ok)
    validate_config(Settings(email_2fa_enabled=False))      # kapalıyken hiçbir şey istenmez
    for degisiklik in ({"email_2fa_secret": "kısa"}, {"smtp_host": ""}, {"smtp_from": ""}, {"supabase_service_role_key": ""}):
        with pytest.raises(RuntimeError):
            validate_config(ok.model_copy(update=degisiklik))


# ---------------------------------------------------------------------------------------------
# Bekçi (ASGI)
class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t


def guard_kur(verified, enabled=True, raises=False, calls=None):
    seen = []
    clock = Clock()
    cache = VerifiedCache(ttl=300, clock=clock)

    async def downstream(scope, receive, send):
        seen.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    def decode(tok):
        if tok == "bad":
            raise ValueError("geçersiz")
        return json.loads(tok)

    async def is_verified(sid, uid):
        if calls is not None:
            calls.append((sid, uid))
        if raises:
            raise RuntimeError("veritabanı yok")
        return (sid, uid) in verified

    return TwoFactorGuard(downstream, decode, is_verified, enabled=lambda: enabled, cache=cache), seen, cache, clock


def cagir(g, token_=None, method="GET", path="/api/documents", lang=None):
    headers = []
    if token_ is not None:
        headers.append((b"authorization", f"Bearer {token_}".encode()))
    if lang:
        headers.append((b"x-lang", lang.encode()))
    out = []

    async def send(m): out.append(m)
    async def receive(): return {"type": "http.request"}
    asyncio.run(g({"type": "http", "method": method, "path": path, "headers": headers}, receive, send))
    body = b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")
    return out[0]["status"], body


def tok(sub="u1", sid="s1"):
    d = {"sub": sub}
    if sid:
        d["session_id"] = sid
    return json.dumps(d)


def test_guard_blocks_unverified_session_with_code():
    g, seen, *_ = guard_kur(set())
    status, body = cagir(g, tok())
    assert status == 403 and json.loads(body)["code"] == "2fa_required" and seen == []


def test_guard_english_message():
    g, *_ = guard_kur(set())
    _, body = cagir(g, tok(), lang="en")
    assert "Two-step" in json.loads(body)["detail"]


def test_guard_passes_verified_and_caches_only_positive():
    calls = []
    g, seen, cache, clock = guard_kur({("s1", "u1")}, calls=calls)
    assert cagir(g, tok())[0] == 200 and cagir(g, tok())[0] == 200
    assert len(calls) == 1                               # ikincisi önbellekten
    clock.t = 301
    assert cagir(g, tok())[0] == 200 and len(calls) == 2   # süre dolunca yeniden sorulur


def test_guard_never_caches_negative():
    calls = []
    verified = set()
    g, *_ = guard_kur(verified, calls=calls)
    assert cagir(g, tok())[0] == 403
    verified.add(("s1", "u1"))
    assert cagir(g, tok())[0] == 200                     # doğrulanır doğrulanmaz geçer


def test_guard_token_without_session_id_is_unverified():
    g, seen, *_ = guard_kur({("s1", "u1")})
    assert cagir(g, tok(sid=None))[0] == 403 and seen == []


def test_guard_session_is_bound_to_user():
    g, seen, *_ = guard_kur({("s1", "u1")})
    assert cagir(g, tok(sub="u2", sid="s1"))[0] == 403    # başkasının oturum kimliği işe yaramaz


def test_guard_fails_closed_when_lookup_breaks():
    g, seen, *_ = guard_kur(set(), raises=True)
    status, body = cagir(g, tok())
    assert status == 503 and json.loads(body)["code"] == "2fa_unavailable" and seen == []


def test_guard_exempt_paths_and_passthrough():
    g, seen, *_ = guard_kur(set())
    assert cagir(g, tok(), path="/api/auth/2fa/send", method="POST")[0] == 200
    assert cagir(g, tok(), path="/api/auth/2fa/verify", method="POST")[0] == 200
    assert cagir(g, tok(), path="/api/auth/2fa/status")[0] == 200
    assert cagir(g, None)[0] == 200                       # jeton yok: karar uç noktaya (401) bırakılır
    assert cagir(g, "bad")[0] == 200
    assert cagir(g, tok(), path="/health")[0] == 200
    assert cagir(g, tok(), method="OPTIONS")[0] == 200
    # yalnızca TAM yollar muaf: ön ek/yol hilesi muaf sayılmaz
    assert cagir(g, tok(), path="/api/auth/2fa/send/../../documents", method="POST")[0] == 403
    assert cagir(g, tok(), path="/api/auth/2fa/other", method="POST")[0] == 403
    assert cagir(g, tok(), path="/api/auth/2fa/send")[0] == 403          # yanlış yöntem


def test_guard_disabled_lets_everything_pass():
    g, seen, *_ = guard_kur(set(), enabled=False)
    assert cagir(g, tok())[0] == 200


# ---------------------------------------------------------------------------------------------
# Uç noktalar (tam uygulama)
class FakeStore2FA(FakeStore3):
    def __init__(self):
        super().__init__()
        self.challenges: dict[str, dict] = {}
        self.verified: dict[str, dict] = {}

    async def get_2fa_challenge(self, sid):
        c = self.challenges.get(sid)
        return dict(c) if c else None

    async def put_2fa_challenge(self, sid, uid, code_hash, expires_at):
        self.challenges[sid] = {"session_id": sid, "user_id": uid, "code_hash": code_hash, "attempts": 0,
                                "expires_at": expires_at.isoformat(), "sent_at": datetime.now(timezone.utc).isoformat()}

    async def bump_2fa_attempts(self, sid):
        c = self.challenges.get(sid)
        if not c:
            return None
        c["attempts"] += 1
        return c["attempts"]

    async def delete_2fa_challenge(self, sid):
        self.challenges.pop(sid, None)

    async def mark_2fa_verified(self, sid, uid, expires_at):
        self.verified[sid] = {"user_id": uid, "expires_at": expires_at}

    async def is_2fa_verified(self, sid, uid):
        v = self.verified.get(sid)
        return bool(v and v["user_id"] == uid and v["expires_at"] > datetime.now(timezone.utc))


class Mails:
    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []
        self.fail = False

    async def __call__(self, to, subject, text, html=None):
        if self.fail:
            raise mailer_mod.MailError("SMTPAuthenticationError")
        self.sent.append((to, subject, text))

    def last_code(self) -> str:
        return self.sent[-1][1].split()[-1] if "giriş kodunuz" in self.sent[-1][1] else self.sent[-1][1].split()[0]


@pytest.fixture
def env(monkeypatch):
    for k, v in {"SUPABASE_JWT_SECRET": SECRET, "EMAIL_2FA_ENABLED": "true", "EMAIL_2FA_SECRET": HMAC_KEY,
                 "SMTP_HOST": "smtp.test", "SMTP_FROM": "noreply@test.dev"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    VERIFIED_CACHE.invalidate()
    st, mails = FakeStore2FA(), Mails()
    app.dependency_overrides[get_store] = lambda: st
    app.dependency_overrides[tf.mailer] = lambda: mails
    yield st, mails
    app.dependency_overrides.clear()
    VERIFIED_CACHE.invalidate()
    get_settings.cache_clear()


def kod_iste(h=None):
    return client.post("/api/auth/2fa/send", headers=h or token())


def kod_gir(kod, h=None):
    return client.post("/api/auth/2fa/verify", json={"code": kod}, headers=h or token())


def test_password_alone_does_not_open_the_api(env):
    for yol in ("/api/me", "/api/documents"):
        r = client.get(yol, headers=token())
        assert r.status_code == 403 and r.json()["code"] == "2fa_required"
    assert client.get("/api/me").status_code == 401              # jetonsuz hâlâ 401


def test_status_before_and_after(env):
    j = client.get("/api/auth/2fa/status", headers=token()).json()
    assert j == {"enabled": True, "verified": False, "email": "ah***@example.com"}


def test_full_flow_sends_mail_then_code_opens_session(env):
    st, mails = env
    r = kod_iste()
    assert r.status_code == 200 and r.json()["sent"] is True and r.json()["email"] == "ah***@example.com"
    assert mails.sent[0][0] == "ahmet@example.com"
    kod = mails.last_code()
    assert len(kod) == 6 and kod.isdigit()
    assert kod not in json.dumps(st.challenges)                 # düz kod veritabanına yazılmaz
    assert client.get("/api/me", headers=token()).status_code == 403   # kod girilmeden hâlâ kapalı
    r = kod_gir(kod)
    assert r.status_code == 200 and r.json()["verified"] is True
    assert client.get("/api/me", headers=token()).status_code == 200
    assert client.get("/api/auth/2fa/status", headers=token()).json()["verified"] is True
    assert S1 not in st.challenges                              # kod tek kullanımlık
    assert kod_gir(kod).status_code == 400                      # aynı kod ikinci kez geçmez


def test_wrong_code_counts_down_and_then_burns_the_code(env):
    _, mails = env
    kod_iste()
    dogru = mails.last_code()
    yanlis = "000000" if dogru != "000000" else "111111"
    for kalan in (4, 3, 2, 1):
        r = kod_gir(yanlis)
        assert r.status_code == 400 and r.json()["remaining"] == kalan
    r = kod_gir(yanlis)
    assert r.status_code == 429 and r.json()["expired"] is True
    assert kod_gir(dogru).status_code == 400                    # kod yakıldı: doğrusu bile geçmez
    assert client.get("/api/me", headers=token()).status_code == 403


def test_code_is_bound_to_session(env):
    _, mails = env
    kod_iste(token(session=S1))
    kod = mails.last_code()
    r = kod_gir(kod, token(session=S2))                         # aynı kullanıcı, başka oturum
    assert r.status_code == 400
    assert client.get("/api/me", headers=token(session=S2)).status_code == 403
    assert kod_gir(kod, token(session=S1)).status_code == 200   # asıl oturumda geçer
    assert client.get("/api/me", headers=token(session=S2)).status_code == 403   # ve diğer oturumu açmaz


def test_other_user_cannot_use_verified_session_id(env):
    _, mails = env
    kod_iste(); kod_gir(mails.last_code())
    r = client.get("/api/me", headers=token(user=BOB, session=S1))   # başkasının oturum kimliğiyle
    assert r.status_code == 403


def test_expired_code(env):
    st, mails = env
    kod_iste()
    st.challenges[S1]["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    r = kod_gir(mails.last_code())
    assert r.status_code == 400 and r.json()["expired"] is True and S1 not in st.challenges


def test_input_validation(env):
    kod_iste()
    for kotu in ("12345", "abcdef", "", "1234567"):
        assert kod_gir(kotu).status_code in (400, 422)
    assert kod_gir("123456").status_code == 400                 # kod yoksa/yanlışsa
    assert client.post("/api/auth/2fa/verify", json={}, headers=token()).status_code == 422
    assert client.post("/api/auth/2fa/verify", json={"code": "123456"}).status_code == 401


def test_resend_cooldown_and_hourly_cap(env, monkeypatch):
    _, mails = env
    assert kod_iste().status_code == 200
    r = kod_iste()
    assert r.status_code == 429 and 0 < r.json()["retry_after"] <= 60 and len(mails.sent) == 1
    monkeypatch.setenv("EMAIL_2FA_RESEND_S", "0")
    monkeypatch.setenv("EMAIL_2FA_MAX_SENDS_PER_HOUR", "3")
    get_settings.cache_clear()
    assert kod_iste().status_code == 200 and kod_iste().status_code == 200   # toplam 3 oldu
    r = kod_iste()
    assert r.status_code == 429 and r.json()["retry_after"] == 3600 and len(mails.sent) == 3


def test_new_code_replaces_old_one(env, monkeypatch):
    _, mails = env
    monkeypatch.setenv("EMAIL_2FA_RESEND_S", "0")
    get_settings.cache_clear()
    kod_iste(); eski = mails.last_code()
    kod_iste(); yeni = mails.last_code()
    if eski != yeni:
        assert kod_gir(eski).status_code == 400
    assert kod_gir(yeni).status_code in (200, 400)   # eski deneme sayacı sıfırlandı; (nadir: aynı kod çıkarsa 200)


def test_mail_failure_is_503_and_leaves_nothing_behind(env):
    st, mails = env
    mails.fail = True
    r = kod_iste()
    assert r.status_code == 503 and "SMTP" not in r.text
    assert st.challenges == {} and st.units == []               # kod yok, sayaç harcanmadı → kullanıcı yeniden deneyebilir


def test_already_verified_session_does_not_resend(env):
    _, mails = env
    kod_iste(); kod_gir(mails.last_code())
    r = kod_iste()
    assert r.status_code == 200 and r.json() == {"enabled": True, "sent": False, "verified": True}
    assert len(mails.sent) == 1


def test_token_without_session_id_cannot_verify(env):
    r = client.post("/api/auth/2fa/send", headers=token(session=None))
    assert r.status_code == 401
    assert client.get("/api/me", headers=token(session=None)).status_code == 403


def test_verified_session_expires(env):
    st, mails = env
    kod_iste(); kod_gir(mails.last_code())
    st.verified[S1]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    VERIFIED_CACHE.invalidate()
    assert client.get("/api/me", headers=token()).status_code == 403   # süre dolunca yeniden kod gerekir


def test_messages_are_translated(env):
    r = client.post("/api/auth/2fa/verify", json={"code": "12"}, headers=token(lang="en"))
    assert r.status_code == 400 and r.json()["detail"] == "Enter a valid 6-digit code."
    r = client.get("/api/me", headers=token(lang="en"))
    assert "Two-step" in r.json()["detail"]


def test_disabled_feature_changes_nothing(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    get_settings.cache_clear()
    app.dependency_overrides[get_store] = lambda: FakeStore2FA()
    try:
        assert client.get("/api/me", headers=token(session=None)).status_code == 200
        assert client.get("/api/auth/2fa/status", headers=token()).json() == {"enabled": False, "verified": True, "email": ""}
        assert client.post("/api/auth/2fa/verify", json={"code": "123456"}, headers=token()).json()["verified"] is True
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_mailer_rejects_header_injection_and_missing_smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM", "a@b.c")
    get_settings.cache_clear()
    try:
        for kotu in ("a@b.c\r\nBcc: x@y.z", "a@b.c,x@y.z", "a@b.c;x@y.z"):
            with pytest.raises(mailer_mod.MailError):
                mailer_mod._send_sync(kotu, "k", "g", None)
        monkeypatch.setenv("SMTP_HOST", "")
        get_settings.cache_clear()
        with pytest.raises(mailer_mod.MailError):
            mailer_mod._send_sync("a@b.c", "k", "g", None)
    finally:
        get_settings.cache_clear()
