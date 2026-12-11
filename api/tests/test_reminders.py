"""Faz 17: hatırlatma işçisi (günde en çok bir e-posta, dry-run, SMTP hatası, üst sınırlar), e-posta şablonu, mailer başlıkları,
kaçırılanları yeniden dengeleme, etkinlik ara katmanı ve quiz konu etiketi."""
import asyncio
import json
import random
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import activity, mailer, quiz as quiz_logic
from app.jobs import runner
from app.mailer import MailError
from app.roadmap import emails, planner as pl, reminders, service
from tests.test_roadmap_api import FakeStoreRoadmap


class RStore(FakeStoreRoadmap):
    def __init__(self):
        super().__init__()
        self.candidates, self.log, self.cap_sent = [], {}, 0

    async def reminder_candidates(self, limit=50):
        return list(self.candidates)[:limit]

    async def claim_reminder(self, user_id, roadmap_id, kind, local_date):
        if (user_id, local_date) in self.log:
            return False
        self.log[(user_id, local_date)] = {"status": "pending", "kind": kind}
        return True

    async def finish_reminder(self, user_id, local_date, status, error=None):
        self.log[(user_id, local_date)].update(status=status, error=error)

    async def count_reminders_sent_today(self):
        return self.cap_sent + sum(1 for v in self.log.values() if v["status"] == "sent")


def settings(**kw):
    base = dict(reminders_enabled=True, reminder_dry_run=False, reminder_daily_cap=100, reminder_max_per_run=50,
                reminder_send_interval_s=0, site_url="https://yzders.com", site_name="yzders", api_public_url="https://api.yzders.com")
    base.update(kw)
    return SimpleNamespace(**base)


def cand(uid="u1", kind="missed_task", missed=2, **kw):
    return {"user_id": uid, "email": f"{uid}@x.com", "roadmap_id": "r1", "title": "Veritabanı", "local_date": "2026-12-09",
            "kind": kind, "missed_tasks": missed, "inactive_days": 0, "unsubscribe_token": "tok", "lang": "tr", **kw}


class Sender:
    def __init__(self, fail=None):
        self.sent, self.fail = [], fail

    async def __call__(self, to, subject, text, html=None, headers=None):
        if self.fail:
            raise self.fail
        self.sent.append((to, subject, text, html, headers))


async def nosleep(_):
    pass


def run(coro):
    return asyncio.run(coro)


def test_sends_once_per_day_and_carries_unsubscribe_headers():
    st, snd = RStore(), Sender()
    st.candidates = [cand()]
    assert run(reminders.tick(st, settings(), snd, nosleep))["sent"] == 1
    assert run(reminders.tick(st, settings(), snd, nosleep))["sent"] == 0          # aynı gün ikinci tur: kilit
    to, subject, text, html, h = snd.sent[0]
    assert to == "u1@x.com" and "Sorun değil" in text and "rota/abonelik?t=tok" in text
    assert h["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and "api.yzders.com/api/reminders/unsubscribe?t=tok" in h["List-Unsubscribe"]


def test_disabled_and_dry_run_send_nothing():
    st, snd = RStore(), Sender()
    st.candidates = [cand()]
    assert run(reminders.tick(st, settings(reminders_enabled=False), snd, nosleep)) == {"sent": 0, "dry_run": 0, "failed": 0, "skipped": 0}
    assert run(reminders.tick(st, settings(reminder_dry_run=True), snd, nosleep))["dry_run"] == 1
    assert not snd.sent and st.log[("u1", "2026-12-09")]["status"] == "dry_run"


def test_smtp_failure_is_logged_not_raised_and_not_retried_same_day():
    st = RStore()
    st.candidates = [cand("u1"), cand("u2")]
    snd = Sender(fail=MailError("SMTPException"))
    stats = run(reminders.tick(st, settings(), snd, nosleep))
    assert stats["failed"] == 2 and st.log[("u1", "2026-12-09")]["status"] == "failed"
    assert run(reminders.tick(st, settings(), Sender(), nosleep))["sent"] == 0      # aynı gün tekrar denenmez (spam yok)


def test_daily_cap_and_per_run_limit():
    st, snd = RStore(), Sender()
    st.candidates = [cand(f"u{i}") for i in range(5)]
    assert run(reminders.tick(st, settings(reminder_daily_cap=2), snd, nosleep))["sent"] == 2
    st2, snd2 = RStore(), Sender()
    st2.candidates = [cand(f"u{i}") for i in range(5)]
    assert run(reminders.tick(st2, settings(reminder_max_per_run=3), snd2, nosleep))["sent"] == 3


def test_skips_when_nothing_to_do_today():
    st, snd = RStore(), Sender()
    st.candidates = [cand(kind="daily_plan", missed=0)]
    assert run(reminders.tick(st, settings(), snd, nosleep))["skipped"] == 1 and not st.log


def test_missing_token_is_created():
    st, snd = RStore(), Sender()
    st.candidates = [cand(unsubscribe_token=None)]
    run(reminders.tick(st, settings(), snd, nosleep))
    assert st.rm["study_prefs"] and st.rm["study_prefs"][0]["unsubscribe_token"] in snd.sent[0][4]["List-Unsubscribe"]


def test_email_templates_tr_en_and_escaping():
    tasks = [{"label": "Özet <b>", "minutes": 10, "tool": "summary"}, {"label": "Kart", "minutes": 15, "tool": "cards"}]
    s, t, h = emails.build(cand(), tasks, "https://yzders.com")
    assert s == "Veritabanı rotan: bugün 25 dakikalık 2 görev seni bekliyor" and "&lt;b&gt;" in h and "<b>" not in h
    s, t, h = emails.build(cand(lang="en", missed=0, kind="daily_plan"), tasks, "https://yzders.com")
    assert "2 tasks (25 min)" in s and "Back to my roadmap" in t
    s, t, h = emails.build(cand(kind="inactive", inactive_days=6, missed=0), [], "https://yzders.com")
    assert "yeniden kuralım mı" in s
    s, t, h = emails.build(cand(kind="assessment_due"), [], "https://yzders.com")
    assert "ölçüm testin hazır" in s


def test_mailer_headers_backward_compatible_and_injection_blocked(monkeypatch):
    sent = {}
    class SMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, **k): pass
        def login(self, *a): pass
        def send_message(self, msg): sent["msg"] = msg
    monkeypatch.setattr(mailer.smtplib, "SMTP", SMTP)
    monkeypatch.setattr(mailer, "get_settings", lambda: SimpleNamespace(smtp_host="h", smtp_port=25, smtp_timeout_s=5, smtp_ssl=False,
                                                                       smtp_starttls=False, smtp_user="", smtp_password="",
                                                                       smtp_from="a@b.c", smtp_from_name="x"))
    mailer._send_sync("a@b.c", "k", "g", None)                                      # eski imza
    assert "List-Unsubscribe" not in sent["msg"]
    mailer._send_sync("a@b.c", "k", "g", None, {"List-Unsubscribe": "<https://x>"})
    assert sent["msg"]["List-Unsubscribe"] == "<https://x>"
    with pytest.raises(MailError):
        mailer._send_sync("a@b.c", "k", "g", None, {"X-A": "b\r\nBcc: z@z"})


# ------------------------------------------------------------------------------------------ kaçırma ve yeniden dengeleme
def build_active(st, today, days=6, minutes=45):
    rm = {"id": "r1", "user_id": "u1", "document_id": "d1", "status": "active", "start_date": (today - timedelta(days=3)).isoformat(),
          "exam_date": (today + timedelta(days=days - 3)).isoformat(), "study_days": [1, 2, 3, 4, 5, 6, 7], "daily_minutes": minutes,
          "target_score": 70, "level": "medium", "preferred_tools": ["summary", "qa", "cards", "quiz"], "pretest_questions": 15,
          "retention_days": [7], "plan_version": 1, "character_stage": 0}
    st.rm["roadmaps"].append(rm)
    topics = [pl.Topic(i, f"K{i}", 1 / 3, 0.5) for i in (1, 2, 3)]
    res = pl.plan_roadmap(pl.PlanInput(start=today - timedelta(days=3), exam=today + timedelta(days=days - 3), study_days=list(range(1, 8)),
                                       daily_minutes=minutes, topics=topics, retention_days=[7]))
    run(service.persist_plan(st, "u1", rm, res))
    for i, t in enumerate(topics):
        st.rm["roadmap_topics"].append({"id": str(uuid.uuid4()), "roadmap_id": "r1", "user_id": "u1", "position": t.position,
                                        "title": t.title, "weight": t.weight, "mastery": 0.5})
    return rm


def test_missed_stages_marked_and_tasks_rebalanced():
    st, today = RStore(), date(2026, 12, 9)
    rm = build_active(st, today)
    by_no = {s["stage_no"]: s for s in st.rm["roadmap_stages"]}
    for t in st.rm["roadmap_tasks"]:                       # 1. aşama tamamen yapıldı
        if t["stage_id"] == by_no[1]["id"]:
            t["status"] = "done"
    n = run(service.mark_missed(st, "u1", rm, today))      # 2. ve 3. aşama (geçmiş) kaçırıldı
    assert n >= 1 and by_no[2]["status"] == "missed" and by_no[1]["status"] == "done"
    assert all(s["status"] == "open" for s in st.rm["roadmap_stages"] if s["stage_no"] >= 4)
    res = run(service.rebalance_roadmap(st, "u1", rm, today))
    assert res.moves
    moved = [t for t in st.rm["roadmap_tasks"] if t.get("moved_from_stage")]
    assert moved and all(t["stage_id"] in {by_no[k]["id"] for k in by_no if k >= 4} for t in moved)
    assert not any(t["stage_id"] == by_no[len(by_no) - 1]["id"] for t in moved if by_no[len(by_no) - 1]["kind"] in ("posttest", "retention"))


def test_worker_marks_once_per_day_and_survives_errors(monkeypatch):
    st, today = RStore(), datetime.now(timezone.utc).date()
    build_active(st, today)
    runner._processed.clear()
    async def fake_active(): return list(st.rm["roadmaps"])
    async def prefs(ids): return []
    st.list_active_roadmaps, st.prefs_for_users = fake_active, prefs
    assert run(runner.mark_missed_and_rebalance(st)) == 1
    assert run(runner.mark_missed_and_rebalance(st)) == 0          # aynı gün ikinci kez işlenmez
    runner._processed.clear()


def test_replan_after_edit_keeps_done_and_uses_study_state():
    st, today = RStore(), date.today()
    rm = build_active(st, today, days=8)
    by_no = {s["stage_no"]: s for s in st.rm["roadmap_stages"]}
    for t in st.rm["roadmap_tasks"]:
        if t["stage_id"] == by_no[1]["id"]:
            t["status"] = "done"
    by_no[1]["status"] = "done"
    rm["daily_minutes"] = 90
    res = run(service.replan(st, "u1", rm, today))
    assert by_no[1] in st.rm["roadmap_stages"]                                        # tamamlanan korundu
    nos = [s["stage_no"] for s in st.rm["roadmap_stages"]]
    assert len(nos) == len(set(nos))                                                  # numara çakışması yok
    assert max(s.date for s in res.stages if s.kind != "retention") == today + timedelta(days=4)     # sınav gününden önceki son gün


# ------------------------------------------------------------------------------------------ etkinlik ara katmanı
def test_activity_throttled_and_never_breaks_request():
    activity._last.clear()
    calls, t = [], [0.0]
    async def record(uid): calls.append(uid)
    async def app(scope, receive, send): await send({"type": "x"})
    mw = activity.ActivityMiddleware(app, decode=lambda tok: {"sub": "u1"} if tok == "ok" else (_ for _ in ()).throw(ValueError()),
                                     record=record, clock=lambda: t[0])
    scope = {"type": "http", "method": "GET", "path": "/api/x", "headers": [(b"authorization", b"Bearer ok")]}
    sent = []
    async def send(m): sent.append(m)
    async def go():
        await mw(scope, None, send); await asyncio.sleep(0)
        t[0] = 10; await mw(scope, None, send); await asyncio.sleep(0)               # 10 sn sonra: yazılmaz
        t[0] = 700; await mw(scope, None, send); await asyncio.sleep(0)             # 10 dk sonra: yazılır
        bad = {**scope, "headers": [(b"authorization", b"Bearer bad")]}
        await mw(bad, None, send); await mw({**scope, "path": "/health"}, None, send)
    run(go())
    assert calls == ["u1", "u1"] and len(sent) == 5
    activity._last.clear()


def test_local_date_uses_timezone():
    now = datetime(2026, 12, 9, 22, 30, tzinfo=timezone.utc)
    assert activity.local_date(now, "Europe/Istanbul") == "2026-12-10" and activity.local_date(now, "UTC") == "2026-12-09"
    assert activity.local_date(now, "Bozuk/Zone") == "2026-12-10"


# ------------------------------------------------------------------------------------------ quiz konu etiketi
def raw_q(k):
    q = {"soru": "Hücre zarı nedir burada?", "secenekler": ["a", "b", "c", "d"], "dogru": 0, "aciklama": "x"}
    if k is not None:
        q["k"] = k
    return json.dumps({"sorular": [q]})


def test_quiz_topic_tag_optional_and_backward_compatible():
    old = quiz_logic.parse_quiz(raw_q(2), 5)
    assert "topic" not in old[0]                                                      # etiket istenmediyse eski çıktı aynen
    assert quiz_logic.parse_quiz(raw_q(2), 5, n_topics=3)[0]["topic"] == 2
    bad = quiz_logic.parse_quiz(raw_q(9), 5, n_topics=3)
    assert len(bad) == 1 and "topic" not in bad[0]                                    # geçersiz numara soruyu elemez
    assert "topic" not in quiz_logic.parse_quiz(raw_q(None), 5, n_topics=3)[0]
    p = quiz_logic.build_prompt("B", "metin", 5, "easy")
    assert '"k"' not in p and "TEKRAR" not in p
    p2 = quiz_logic.build_prompt("B", "metin", 5, "easy", topics=[(1, "ER", 3), (2, "JOIN", 2)], avoid=["Eski soru?"])
    assert "1: ER (3)" in p2 and '"k": 1' in p2 and "Eski soru?" in p2
