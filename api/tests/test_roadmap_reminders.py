"""Faz 17: hatırlatma işçisi (günde en çok 1 e-posta, sınırlar, dry-run, hata yalıtımı), e-posta şablonları, mailer başlıkları,
etkinlik izleme ve migration'ın kayıtlı tablolarla tutarlılığı."""
import asyncio
import pathlib
import re
import smtplib
import uuid
from datetime import datetime, timezone

import pytest

from app.activity import ActivityTracker
from app.config import get_settings
from app.mailer import MailError, _send_sync
from app.roadmap import emails, reminders
from app.store import RM_TABLES
from tests.fake_roadmap import FakeRoadmapStore

NOW = datetime.now(timezone.utc)       # sahte depo kayıtları gerçek zamanla damgalanır


def cand(i=1, kind="missed_task", **kw):
    return {"user_id": f"u{i}", "email": f"u{i}@x.com", "roadmap_id": str(uuid.uuid4()), "title": "Veritabanı",
            "local_date": "2026-12-10", "kind": kind, "missed_tasks": 2, "inactive_days": 3,
            "unsubscribe_token": str(uuid.uuid4()), **kw}


class Mail:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    async def __call__(self, to, subject, text, html=None, headers=None):
        if to in self.fail_for:
            raise MailError("SMTPException")
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html, "headers": headers})


async def _nosleep(_):
    return None


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setenv("REMINDERS_ENABLED", "true")
    monkeypatch.setenv("REMINDER_DRY_RUN", "false")
    monkeypatch.setenv("REMINDER_DAILY_CAP", "100")
    monkeypatch.setenv("REMINDER_MAX_PER_RUN", "50")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def run(st, mail, **kw):
    return asyncio.new_event_loop().run_until_complete(reminders.run_once(st, mail, now=NOW, sleep=_nosleep, **kw))


def test_disabled_flag_sends_nothing(cfg, monkeypatch):
    monkeypatch.setenv("REMINDERS_ENABLED", "false")
    get_settings.cache_clear()
    st, mail = FakeRoadmapStore(), Mail()
    st.candidates = [cand()]
    assert run(st, mail)["sent"] == 0 and not mail.sent and not st.t["reminder_log"]


def test_dry_run_logs_but_does_not_send(cfg, monkeypatch):
    monkeypatch.setenv("REMINDER_DRY_RUN", "true")
    get_settings.cache_clear()
    st, mail = FakeRoadmapStore(), Mail()
    st.candidates = [cand(1), cand(2, "inactive")]
    assert run(st, mail) == {"sent": 0, "failed": 0, "dry_run": 2, "skipped": 0}
    assert not mail.sent and [r["status"] for r in st.t["reminder_log"]] == ["dry_run", "dry_run"]


def test_sends_with_unsubscribe_header_and_logs_status(cfg):
    st, mail = FakeRoadmapStore(), Mail()
    c = cand()
    st.candidates = [c]
    assert run(st, mail)["sent"] == 1
    m = mail.sent[0]
    assert m["to"] == "u1@x.com" and "Veritabanı" in m["subject"]
    assert c["unsubscribe_token"] in m["headers"]["List-Unsubscribe"] and m["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert f"/rota/{c['roadmap_id']}" in m["text"] and f"t={c['unsubscribe_token']}" in m["text"] and "<a href=" in m["html"]
    row = st.t["reminder_log"][0]
    assert row["status"] == "sent" and row["sent_at"] and row["kind"] == "missed_task"


def test_never_sends_twice_for_the_same_user_and_day(cfg):
    st, mail = FakeRoadmapStore(), Mail()
    st.candidates = [cand(1)]
    run(st, mail)
    again = run(st, mail)                                     # işçi bir sonraki turda aynı adayı yine görür
    assert again["sent"] == 0 and again["skipped"] == 1 and len(mail.sent) == 1 and len(st.t["reminder_log"]) == 1


def test_record_is_written_before_sending_so_crash_cannot_double_send(cfg):
    st = FakeRoadmapStore()
    seen = []

    async def mail(to, subject, text, html=None, headers=None):
        seen.append(len(st.t["reminder_log"]))               # gönderim anında kayıt zaten var
    st.candidates = [cand()]
    run(st, mail)
    assert seen == [1]


def test_smtp_failure_is_logged_and_does_not_stop_others(cfg):
    st, mail = FakeRoadmapStore(), Mail(fail_for={"u1@x.com"})
    st.candidates = [cand(1), cand(2)]
    out = run(st, mail)
    assert out["sent"] == 1 and out["failed"] == 1
    by = {r["user_id"]: r for r in st.t["reminder_log"]}
    assert by["u1"]["status"] == "failed" and by["u1"]["error"] == "SMTPException" and by["u2"]["status"] == "sent"


def test_unexpected_error_is_isolated_and_hides_details(cfg):
    st = FakeRoadmapStore()
    calls = []

    async def mail(to, *a, **k):
        calls.append(to)
        if to == "u1@x.com":
            raise RuntimeError("parola=gizli")
    st.candidates = [cand(1), cand(2)]
    out = run(st, mail)
    assert out["failed"] == 1 and out["sent"] == 1
    assert st.t["reminder_log"][0]["error"] == "RuntimeError" and "gizli" not in str(st.t["reminder_log"])


def test_per_run_and_daily_caps(cfg, monkeypatch):
    monkeypatch.setenv("REMINDER_MAX_PER_RUN", "3")
    monkeypatch.setenv("REMINDER_DAILY_CAP", "4")
    get_settings.cache_clear()
    st, mail = FakeRoadmapStore(), Mail()
    st.candidates = [cand(i) for i in range(10)]
    assert run(st, mail)["sent"] == 3
    st.candidates = [cand(i) for i in range(3, 10)]
    out = run(st, mail)
    assert out["sent"] == 1 and out["skipped"] >= 1 and len(mail.sent) == 4        # günlük üst sınır


def test_daily_cap_counts_previous_runs_today_only(cfg, monkeypatch):
    monkeypatch.setenv("REMINDER_DAILY_CAP", "1")
    get_settings.cache_clear()
    st, mail = FakeRoadmapStore(), Mail()
    st.t["reminder_log"].append({"id": "old", "user_id": "x", "local_date": "2026-12-09", "status": "sent", "kind": "daily_plan",
                                 "created_at": "2020-01-01T10:00:00+00:00"})
    st.candidates = [cand(1)]
    assert run(st, mail)["sent"] == 1                           # dünkü kayıt bugünkü sınırı tüketmez


def test_todays_tasks_are_listed_in_email(cfg):
    st, mail = FakeRoadmapStore(), Mail()
    c = cand(kind="daily_plan")
    st.t["roadmap_stages"].append({"id": "s1", "roadmap_id": c["roadmap_id"], "scheduled_date": "2026-12-10"})
    st.t["roadmap_tasks"] += [{"stage_id": "s1", "status": "todo", "position": 0, "tool": "cards", "minutes": 15},
                              {"stage_id": "s1", "status": "done", "position": 1, "tool": "qa", "minutes": 10},
                              {"stage_id": "s1", "status": "todo", "position": 2, "tool": "quiz", "minutes": 10}]
    st.candidates = [c]
    run(st, mail)
    t = mail.sent[0]["text"]
    assert "Kartlar (15 dk)" in t and "Test (10 dk)" in t and "Belgeye soru sor" not in t       # yapılan görev listelenmez


# ---------------------------------------------------------------- şablonlar
@pytest.mark.parametrize("kind", ["missed_task", "inactive", "daily_plan", "assessment_due"])
@pytest.mark.parametrize("lang", ["tr", "en"])
def test_templates_for_every_kind_and_language(kind, lang):
    c = cand(kind=kind, title="DB <b>x</b>")
    subject, text, html = emails.build(c, [{"tool": "review", "minutes": 8}], lang)
    assert subject and "\n" not in subject and c["roadmap_id"] in text and c["unsubscribe_token"] in text
    assert "<b>x</b>" not in html and "DB &lt;b&gt;x&lt;/b&gt;" in html                         # başlık HTML'de kaçışlı gösterilir
    assert "<table" in html and f"/rota/{c['roadmap_id']}" in html and "<a href=" in html
    assert ("Kart tekrarı" if lang == "tr" else "Card review") in text
    assert not re.search(r"[çğıöşüÇĞİÖŞÜ]", subject) if lang == "en" and kind != "x" else True


def test_no_unsubscribe_without_token_and_no_shaming_words():
    c = cand(unsubscribe_token=None, kind="inactive")
    subject, text, html = emails.build(c, [])
    assert "abonelik" not in text and emails.unsub_headers(c) is None
    assert not re.search(r"tembel|başarısız|yetersiz|hayal kırıklığı", (subject + text).lower())


# ---------------------------------------------------------------- mailer
class FakeSMTP:
    sent = []

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, **k): pass
    def login(self, *a): pass
    def send_message(self, msg): FakeSMTP.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.test"); monkeypatch.setenv("SMTP_FROM", "noreply@yzders.com")
    get_settings.cache_clear()
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    FakeSMTP.sent = []
    yield
    get_settings.cache_clear()


def test_mailer_adds_custom_headers_and_rejects_injection(smtp):
    _send_sync("a@b.com", "Konu", "metin", None, {"List-Unsubscribe": "<https://x/y>"})
    assert FakeSMTP.sent[0]["List-Unsubscribe"] == "<https://x/y>"
    _send_sync("a@b.com", "Konu", "metin", None)                       # eski imza çalışır
    with pytest.raises(MailError):
        _send_sync("a@b.com", "Konu", "metin", None, {"X-Evil": "a\r\nBcc: z@z.com"})
    assert len(FakeSMTP.sent) == 2


# ---------------------------------------------------------------- etkinlik izleme
def _tracker(touch, *, enabled=True, now=lambda: 0.0, decode=None):
    async def app(scope, receive, send):
        return "ok"
    dec = decode or (lambda t: {"sub": t} if t != "bad" else (_ for _ in ()).throw(ValueError("x")))
    return ActivityTracker(app, dec, touch, lambda: enabled, ttl=600, clock=now)


def _scope(token=None, method="GET"):
    h = [(b"authorization", f"Bearer {token}".encode())] if token else []
    return {"type": "http", "method": method, "headers": h}


def _drive(tr, scope):
    async def go():
        await tr(scope, None, None)
        await asyncio.gather(*list(tr._tasks))
    asyncio.new_event_loop().run_until_complete(go())


def test_activity_is_throttled_per_user_and_skips_anonymous_options_and_bad_tokens():
    touched, t = [], [0.0]

    async def touch(u): touched.append(u)
    tr = _tracker(touch, now=lambda: t[0])
    for sc in (_scope("u1"), _scope("u1"), _scope("u2"), _scope(None), _scope("u3", "OPTIONS"), _scope("bad")):
        _drive(tr, sc)
    assert touched == ["u1", "u2"]
    t[0] = 700.0
    _drive(tr, _scope("u1"))
    assert touched == ["u1", "u2", "u1"]                                  # TTL dolunca yeniden


def test_activity_failure_does_not_break_requests_and_is_retried():
    calls = []

    async def touch(u):
        calls.append(u)
        if len(calls) == 1:
            raise RuntimeError("db kapalı")
    tr = _tracker(touch)
    _drive(tr, _scope("u1")); _drive(tr, _scope("u1"))
    assert calls == ["u1", "u1"]


def test_activity_disabled():
    touched = []

    async def touch(u): touched.append(u)
    _drive(_tracker(touch, enabled=False), _scope("u1"))
    assert touched == []


# ---------------------------------------------------------------- migration tutarlılığı
SQL = (pathlib.Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "0012_ogrenme_rotasi.sql").read_text(encoding="utf-8")


def test_every_store_table_exists_in_migration_with_rls():
    created = set(re.findall(r"create table if not exists public\.(\w+)", SQL))
    assert created == set(RM_TABLES)
    rls = set(re.findall(r"'(\w+)'", SQL[SQL.index("foreach t in array"):SQL.index("] loop")]))
    assert rls == set(RM_TABLES)


def test_migration_is_additive_and_locks_down_functions():
    assert not re.search(r"\bdrop\s+table\b|\btruncate\b|\bdelete\s+from\b", SQL, re.I)
    for fn in ("touch_activity", "reminder_candidates", "research_export"):
        assert re.search(rf"revoke all on function public\.{fn}\(.*?\)\s+from public, anon, authenticated", SQL)
    assert "on delete cascade" in SQL and "unique (user_id, local_date)" in SQL
