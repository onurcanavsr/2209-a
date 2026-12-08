"""Sesli komut: uç nokta (biçim, boyut, kota, yalıtım, gizlilik) ve OpenAI sağlayıcısı (istek biçimi, geri düşme)."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.costs import estimate_cost
from app.main import app
from app.routers import voice as vo
from app.store import get_store
from app.stt.base import STTError
from app.stt.openai_provider import OpenAISTT
from tests.test_documents import tok
from tests.test_tts import FakeStore3

client = TestClient(app)
ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BOB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 1500
MP4 = b"\x00\x00\x00\x18ftypiso6" + b"\x00" * 1500


class FakeSTT:
    name = "fake"

    def __init__(self):
        self.calls: list[tuple[str, str, int]] = []
        self.hints: list[list[str] | None] = []
        self.languages: list[str | None] = []
        self.wake_flags: list[bool] = []
        self.text = "özetle"
        self.fail = False

    async def transcribe(self, audio, filename, mime, hints=None, language=None, wake=False):
        self.wake_flags.append(wake)
        self.calls.append((filename, mime, len(audio)))
        self.hints.append(hints)
        self.languages.append(language)
        if self.fail:
            raise STTError("gizli-anahtar-sk-123 hesap bakiyesi yetersiz")
        return self.text


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "x" * 40)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    get_settings.cache_clear()
    st, stt = FakeStore3(), FakeSTT()
    app.dependency_overrides[get_store] = lambda: st
    app.dependency_overrides[vo.stt_provider] = lambda: stt
    yield st, stt
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def post(data, user=ALICE, name="k.webm", ctype="audio/webm"):
    return client.post("/api/voice/transcribe", files={"audio": (name, data, ctype)}, headers=tok(user))


def test_requires_login(env):
    r = client.post("/api/voice/transcribe", files={"audio": ("k.webm", WEBM, "audio/webm")})
    assert r.status_code == 401
    assert client.get("/api/voice/status").status_code == 401


def test_happy_path_webm(env):
    st, stt = env
    r = post(WEBM)
    assert r.status_code == 200 and r.json() == {"text": "özetle"}
    assert stt.calls == [("komut.webm", "audio/webm", len(WEBM))]
    assert st.units == [(ALICE, "stt", 1)]


def test_safari_mp4_detected_by_content_not_header(env):
    _, stt = env
    r = post(MP4, name="x.bin", ctype="application/octet-stream")   # istemci türü yanlış bildirse de imzaya bakılır
    assert r.status_code == 200
    assert stt.calls[0][:2] == ("komut.mp4", "audio/mp4")


def test_rejects_bad_input(env):
    _, stt = env
    assert post(b"\x1a\x45\xdf\xa3").status_code == 400                       # çok kısa
    assert post(b"%PDF-1.7" + b"\x00" * 2000).status_code == 415              # ses değil
    assert post(WEBM + b"\x00" * 500_000).status_code == 413                  # çok büyük
    assert stt.calls == []


def test_daily_quota_blocks_before_calling_provider(env, monkeypatch):
    st, stt = env
    monkeypatch.setenv("DAILY_STT_REQUESTS", "2")
    get_settings.cache_clear()
    assert post(WEBM).status_code == 200 and post(WEBM).status_code == 200
    r = post(WEBM)
    assert r.status_code == 429 and "yarın" in r.json()["detail"]
    assert len(stt.calls) == 2
    assert post(WEBM, user=BOB).status_code == 200      # kota kullanıcıya özel


def test_provider_error_does_not_leak_details(env):
    st, stt = env
    stt.fail = True
    r = post(WEBM)
    assert r.status_code == 503
    assert "gizli" not in r.text and "sk-" not in r.text
    assert st.units == []                                # başarısız çağrı hakkı düşürmez


def test_status_reports_remaining(env, monkeypatch):
    monkeypatch.setenv("DAILY_STT_REQUESTS", "5")
    get_settings.cache_clear()
    post(WEBM)
    j = client.get("/api/voice/status", headers=tok(ALICE)).json()
    assert {k: j[k] for k in ("enabled", "remaining", "limit")} == {"enabled": True, "remaining": 4, "limit": 5}


def test_status_disabled_without_key(env, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    assert client.get("/api/voice/status", headers=tok(ALICE)).json()["enabled"] is False


def test_not_configured_returns_503(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "x" * 40)
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    app.dependency_overrides[get_store] = lambda: FakeStore3()
    try:
        assert post(WEBM).status_code == 503
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_sniff_formats():
    assert vo.sniff(WEBM) == ("webm", "audio/webm")
    assert vo.sniff(MP4) == ("mp4", "audio/mp4")
    assert vo.sniff(b"OggS" + b"\x00" * 20) == ("ogg", "audio/ogg")
    assert vo.sniff(b"RIFF\x00\x00\x00\x00WAVEfmt ") == ("wav", "audio/wav")
    assert vo.sniff(b"ID3\x04" + b"\x00" * 20) == ("mp3", "audio/mpeg")
    assert vo.sniff(b"hello world, not audio") is None


def test_hints_are_sanitized_and_forwarded(env):
    _, stt = env
    import json
    ham = json.dumps(["Staj Raporu", "staj raporu", "x", "A" * 200, 5, "Fizik\x00Notları", {"a": 1}] + [f"belge {i}" for i in range(40)])
    r = client.post("/api/voice/transcribe", files={"audio": ("k.webm", WEBM, "audio/webm")},
                    data={"hints": ham}, headers=tok(ALICE))
    assert r.status_code == 200
    h = stt.hints[-1]
    assert h[0] == "Staj Raporu" and h.count("Staj Raporu") == 1       # tekrar atılır
    assert "x" not in h and 5 not in h                                  # çok kısa / yanlış tür atılır
    assert "A" * 60 in h and "A" * 61 not in "".join(h)                 # uzunluk sınırı
    assert "FizikNotları" in h                                          # denetim karakteri temizlenir
    assert len(h) <= vo.MAX_HINTS


def test_bad_hints_never_break_the_command(env):
    _, stt = env
    for bozuk in ["{not json", '"düz metin"', "123", ""]:
        r = client.post("/api/voice/transcribe", files={"audio": ("k.webm", WEBM, "audio/webm")},
                        data={"hints": bozuk}, headers=tok(ALICE))
        assert r.status_code == 200
    assert all(h == [] for h in stt.hints)


def test_openai_includes_hints_in_keywords():
    seen = {}

    def handler(req: httpx.Request):
        seen["body"] = req.content
        return httpx.Response(200, json={"text": "x"})

    run(make_provider(handler).transcribe(WEBM, "komut.webm", "audio/webm", ["Staj Raporu Final"]))
    assert "Staj Raporu Final".encode() in seen["body"]
    from app.stt.vocab import MAX_KEYWORDS, birlestir
    assert birlestir(["Staj Raporu Final"])[0] == "Staj Raporu Final"      # belge adları öne alınır
    assert len(birlestir([f"b{i}" for i in range(30)])) == MAX_KEYWORDS


def test_cost_estimate_for_stt():
    s = get_settings()
    # 1000 komut x 3 sn x 0,0045 $/dk = 0,225 $
    assert estimate_cost("stt", 1000, s) == pytest.approx(0.225)
    assert estimate_cost("stt", 0, s) == 0


# ---- OpenAI sağlayıcısı: gerçek ağ yok, httpx sahte aktarımı ----
def run(coro):
    return asyncio.run(coro)


def make_provider(handler, **kw):
    client_ = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAISTT("sk-test", http_client=client_, **kw)


def test_openai_request_shape():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.content
        return httpx.Response(200, json={"text": " Özetle "})

    text = run(make_provider(handler).transcribe(WEBM, "komut.webm", "audio/webm"))
    assert text == "Özetle"
    assert seen["url"].endswith("/audio/transcriptions") and seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert b'name="model"' in body and b"gpt-transcribe" in body
    assert b'filename="komut.webm"' in body
    assert b"keywords" in body and b"languages" in body


def test_openai_falls_back_when_hints_rejected():
    n = {"i": 0}
    bodies = []

    def handler(req: httpx.Request):
        n["i"] += 1
        bodies.append(req.content)
        if n["i"] == 1:
            return httpx.Response(400, json={"error": {"message": "unknown parameter: keywords"}})
        return httpx.Response(200, json={"text": "oku"})

    assert run(make_provider(handler).transcribe(WEBM, "komut.webm", "audio/webm")) == "oku"
    assert n["i"] == 2 and b"keywords" not in bodies[1] and b'name="language"' in bodies[1]


def test_openai_auth_error_is_generic():
    def handler(req):
        return httpx.Response(401, json={"error": {"message": "Incorrect API key provided: sk-test...abcd"}})

    with pytest.raises(STTError) as e:
        run(make_provider(handler).transcribe(WEBM, "komut.webm", "audio/webm"))
    assert "sk-" not in str(e.value)


# ---------------------------------------------------------------------------------------------
# "Hey Asistan" uyandırma, sesli yanıt (TTS) ve serbest cümle yorumlama
from app.routers import audio as audio_router  # noqa: E402
from tests.test_tts import FakeTTS  # noqa: E402

WAV = b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 1500


def wake_post(data=WAV, user=ALICE):
    return client.post("/api/voice/wake", files={"audio": ("w.wav", data, "audio/wav")}, headers=tok(user))


def test_wake_requires_login(env):
    assert client.post("/api/voice/wake", files={"audio": ("w.wav", WAV, "audio/wav")}).status_code == 401


def test_wake_happy_path_uses_separate_counter(env):
    st, stt = env
    stt.text = "hey asistan koyu tema"
    r = wake_post()
    assert r.status_code == 200 and r.json() == {"text": "hey asistan koyu tema"}
    assert stt.wake_flags == [True]
    assert stt.calls[0][:2] == ("uyandirma.wav", "audio/wav")
    assert st.units == [(ALICE, "stt_wake", 1)]          # komut sayacı ("stt") harcanmaz


def test_wake_quota_is_separate_from_command_quota(env, monkeypatch):
    st, _ = env
    monkeypatch.setenv("DAILY_WAKE_REQUESTS", "2")
    monkeypatch.setenv("DAILY_STT_REQUESTS", "1")
    get_settings.cache_clear()
    assert wake_post().status_code == 200 and wake_post().status_code == 200
    r = wake_post()
    assert r.status_code == 429 and "yarın" in r.json()["detail"]
    assert post(WEBM).status_code == 200                  # komut hakkı etkilenmemiş
    assert wake_post(user=BOB).status_code == 200         # kota kullanıcıya özel


def test_wake_rejects_big_short_and_non_audio(env):
    assert wake_post(WAV + b"\x00" * 300_000).status_code == 413
    assert wake_post(b"RIFF").status_code == 400
    assert wake_post(b"%PDF-1.7" + b"\x00" * 2000).status_code == 415


def test_wake_provider_failure_hides_details_and_costs_nothing(env):
    st, stt = env
    stt.fail = True
    r = wake_post()
    assert r.status_code == 503 and "sk-123" not in r.text
    assert st.units == []


def test_status_reports_wake_speak_interpret(env, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    j = client.get("/api/voice/status", headers=tok(ALICE)).json()
    assert j["wake"] is True and j["wake_remaining"] == 400 and j["speak"] is True and j["interpret"] is True


@pytest.fixture
def speak_env(env):
    st, _ = env
    vo._speak_cache.clear()
    tts = FakeTTS()
    app.dependency_overrides[audio_router.tts_provider] = lambda: tts
    yield st, tts
    vo._speak_cache.clear()


def speak_post(text, user=ALICE):
    return client.post("/api/voice/speak", json={"text": text}, headers=tok(user))


def test_speak_returns_mp3_and_caches(speak_env):
    st, tts = speak_env
    r = speak_post("Anlaşıldı: koyu tema.")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content[:3] == b"ID3"
    assert speak_post("Anlaşıldı:   koyu tema.").status_code == 200      # boşluk farkı aynı metindir
    assert len(tts.calls) == 1                                           # ikincisi önbellekten
    assert st.units == [(ALICE, "tts", len("Anlaşıldı: koyu tema."))]    # yalnızca bir kez sayılır


def test_speak_limits_and_login(speak_env, monkeypatch):
    assert client.post("/api/voice/speak", json={"text": "x"}).status_code == 401
    assert speak_post("a" * 501).status_code == 413
    assert speak_post("   ").status_code in (400, 422)
    monkeypatch.setenv("DAILY_TTS_CHARS", "10")
    get_settings.cache_clear()
    assert speak_post("bu metin on karakterden uzun").status_code == 429


def test_speak_provider_failure_is_generic(speak_env):
    _, tts = speak_env
    tts.fail = True
    r = speak_post("merhaba dünya")
    assert r.status_code == 503 and "abc123" not in r.text


class FakeLLM:
    def __init__(self, out):
        self.out, self.prompts, self.systems = out, [], []

    async def complete(self, system, prompt, max_tokens=1500):
        self.systems.append(system)
        self.prompts.append(prompt)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


COMMANDS = [{"id": "tema.koyu", "name": "Koyu tema"}, {"id": "ozet.olustur", "name": "Özetle"}]


def interpret_post(llm, text="ekran çok parlak", commands=COMMANDS, can_ask=False, user=ALICE):
    app.dependency_overrides[vo.llm_provider] = lambda: llm
    return client.post("/api/voice/interpret", json={"text": text, "commands": commands, "can_ask": can_ask},
                       headers=tok(user))


def test_interpret_picks_listed_command(env):
    st, _ = env
    llm = FakeLLM('Tamam: {"action":"command","id":"tema.koyu"}')
    r = interpret_post(llm)
    assert r.status_code == 200 and r.json() == {"action": "command", "id": "tema.koyu"}
    assert "tema.koyu: Koyu tema" in llm.prompts[0] and "<cumle>ekran çok parlak</cumle>" in llm.prompts[0]
    assert st.units == [(ALICE, "interpret", 1)]


def test_interpret_never_returns_unlisted_id(env):
    r = interpret_post(FakeLLM('{"action":"command","id":"cikis"}'))      # listede yok (ör. injection ile istenmiş)
    assert r.json() == {"action": "none"}


def test_interpret_ask_only_when_allowed(env):
    out = '{"action":"ask","question":"Belgenin ana fikri nedir?"}'
    assert interpret_post(FakeLLM(out), can_ask=True).json() == {"action": "ask", "question": "Belgenin ana fikri nedir?"}
    assert interpret_post(FakeLLM(out), can_ask=False).json() == {"action": "none"}


@pytest.mark.parametrize("out", ["", "tamam", "{bozuk", '["command"]', '{"action":"delete_all"}',
                                 '{"action":"command","id":42}', '{"action":"ask","question":"  "}'])
def test_interpret_garbage_is_none(env, out):
    assert interpret_post(FakeLLM(out), can_ask=True).json() == {"action": "none"}


def test_interpret_validation_quota_and_failure(env, monkeypatch):
    st, _ = env
    assert client.post("/api/voice/interpret", json={"text": "x y", "commands": []}).status_code == 401
    bad = [{"id": "a b", "name": "x"}]                                    # kimlikte boşluk: reddedilir
    assert interpret_post(FakeLLM("{}"), commands=bad).status_code == 422
    assert interpret_post(FakeLLM("{}"), text="a" * 301).status_code == 422
    monkeypatch.setenv("DAILY_INTERPRET_REQUESTS", "1")
    get_settings.cache_clear()
    assert interpret_post(FakeLLM('{"action":"none"}')).status_code == 200
    assert interpret_post(FakeLLM('{"action":"none"}')).status_code == 429
    r = interpret_post(FakeLLM(RuntimeError("sk-ant-gizli")), user=BOB)
    assert r.status_code == 503 and "sk-ant" not in r.text
    assert (BOB, "interpret", 1) not in st.units                          # başarısız çağrı sayılmaz


def test_cost_estimates_for_new_actions():
    s = get_settings()
    assert estimate_cost("stt_wake", 100, s) == pytest.approx(100 * 2.5 / 60 * 0.0045)
    assert estimate_cost("interpret", 10, s) > 0
