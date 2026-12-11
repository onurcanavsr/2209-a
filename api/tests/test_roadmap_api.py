"""Faz 17: rota API'si – sahte depo + sahte LLM ile uçtan uca (oluşturma, ön test, plan, görev kanıtı, tekrar, rapor, yalıtım)."""
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.routers import roadmap as rm_router
from app.routers import summaries as sm
from app.store import STUDY_TABLES, RM_TABLES, get_store
from tests.test_documents import tok
from tests.test_qa import FakeLLM, FakeStore3, new_doc
from tests.test_study import FakeStoreStudy

client = TestClient(app)


def _match(row: dict, key: str, cond: str) -> bool:
    op, _, val = cond.partition(".")
    v = row.get(key)
    if op == "is":
        return (v is None) == (val == "null")
    if op == "not":
        return not _match(row, key, val)
    if op == "in":
        return str(v) in val.strip("()").split(",")
    if v is None:
        return False
    s = str(v).lower() if isinstance(v, bool) else str(v)
    return {"eq": s == val, "neq": s != val, "gte": s >= val, "lte": s <= val, "gt": s > val, "lt": s < val}[op]


class FakeStoreRoadmap(FakeStoreStudy):
    def __init__(self):
        super().__init__()
        self.rm: dict[str, list[dict]] = {t: [] for t in RM_TABLES}
        self.due_override = None

    def _rows(self, table, user_id, filters):
        return [r for r in self.rm[table] if r.get("user_id") == user_id
                and all(_match(r, k, c) for k, c in (filters or {}).items())]

    async def rm_select(self, table, user_id, filters=None, select="*", order=None, limit=None):
        rows = self._rows(table, user_id, filters)
        if order:
            col, _, d = order.partition(".")
            rows = sorted(rows, key=lambda r: (r.get(col) is None, r.get(col)), reverse=(d == "desc"))
        rows = [dict(r) for r in rows[:limit] if True]
        if select != "*":
            cols = select.split(",")
            rows = [{c: r.get(c) for c in cols} for r in rows]
        return rows

    async def rm_count(self, table, user_id, filters=None):
        return len(self._rows(table, user_id, filters))

    async def rm_insert(self, table, rows, on_conflict=None, ignore_duplicates=False):
        out = []
        keys = (on_conflict or "").split(",") if on_conflict else []
        for row in rows:
            row = dict(row)
            if keys:
                ex = next((r for r in self.rm[table] if all(str(r.get(k)) == str(row.get(k)) for k in keys)), None)
                if ex:
                    if not ignore_duplicates:
                        ex.update(row)
                    continue
            defaults = {"id": str(uuid.uuid4()), "created_at": datetime.now(timezone.utc).isoformat()}
            if table == "roadmaps":
                defaults.update(plan_version=1, character_stage=0, coverage=None)
            if table == "roadmap_topics":
                defaults.update(mastery=0.5, is_focus=False)
            if table == "study_prefs":
                defaults = {"timezone": "Europe/Istanbul", "lang": "tr", "reminder_mode": "missed", "reminder_hour": 19,
                            "max_reminders_per_week": 3, "research_consent": False, "unsubscribe_token": str(uuid.uuid4())}
            if table == "card_reviews":
                defaults = {"ease": 2.5, "interval_days": 0, "repetitions": 0, "lapses": 0}
            if table == "assessments":
                defaults.update(topic_scores={}, questions=None, completed_at=None)
            if table == "roadmap_tasks":
                defaults.update(evidence={}, status="todo")
            r = {**defaults, **row}
            self.rm[table].append(r)
            out.append(dict(r))
        return out

    async def rm_update(self, table, user_id, filters, values):
        rows = self._rows(table, user_id, filters)
        for r in rows:
            r.update(values)
        return [dict(r) for r in rows]

    async def rm_delete(self, table, user_id, filters):
        rows = self._rows(table, user_id, filters)
        ids = {id(r) for r in rows}
        self.rm[table] = [r for r in self.rm[table] if id(r) not in ids]
        if table == "roadmaps":     # cascade
            gone = {r["id"] for r in rows}
            for t in ("roadmap_topics", "roadmap_stages", "roadmap_tasks", "assessments"):
                self.rm[t] = [r for r in self.rm[t] if r.get("roadmap_id") not in gone]
        if table == "roadmap_stages":
            gone = {r["id"] for r in rows}
            self.rm["roadmap_tasks"] = [r for r in self.rm["roadmap_tasks"] if r["stage_id"] not in gone]
        return len(rows)

    async def due_cards(self, user_id, roadmap_id, now, limit=50):
        out = []
        for r in self.rm["card_reviews"]:
            if r["user_id"] == user_id and r.get("roadmap_id") == roadmap_id and r["due_at"] <= now.isoformat():
                card = next(c for c in self.study["flashcards"] if c["id"] == r["card_id"])
                out.append({**r, "front": card["front"], "back": card["back"]})
        return out[:limit]

    async def doc_attempts_since(self, user_id, doc_id, since):
        out = []
        for a in reversed(self.attempts):
            q = self.quizzes.get(a["quiz_id"])
            if a["user_id"] == user_id and q and q["document_id"] == doc_id and a["created_at"] >= since.replace(tzinfo=None).isoformat():
                out.append(a)
        return out

    async def unsubscribe_by_token(self, token):
        for r in self.rm["study_prefs"]:
            if r["unsubscribe_token"] == token:
                r["reminder_mode"] = "off"
                return True
        return False


TOPIC_JSON = json.dumps({"konular": [
    {"baslik": "Giriş", "ozet": "Temel kavramlar", "sayfa_bas": None, "sayfa_son": None, "onkosul": []},
    {"baslik": "Hücre zarı", "ozet": "Zar yapısı", "onkosul": [1]},
    {"baslik": "Madde alışverişi", "ozet": "Geçirgenlik", "onkosul": [2]}]}, ensure_ascii=False)


def quiz_json(n=6, k=3):
    return json.dumps({"sorular": [{"soru": f"Soru numarası {i} nedir?", "secenekler": [f"a{i}", f"b{i}", f"c{i}", f"d{i}"],
                                    "dogru": 0, "aciklama": f"Açıklama {i}", "k": (i % k) + 1} for i in range(1, n + 1)]}, ensure_ascii=False)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "x" * 40)
    monkeypatch.setenv("ROADMAP_ENABLED", "true")
    get_settings.cache_clear()
    sm._inflight.clear(); rm_router._inflight.clear(); rm_router._topic_cache.clear()
    st = FakeStoreRoadmap()
    box = {"calls": [], "fail": False, "replies": [TOPIC_JSON], "pieces": ["x"]}
    app.dependency_overrides[get_store] = lambda: st
    app.dependency_overrides[sm.llm_factory] = lambda: (lambda tier="main": FakeLLM(box, tier))
    yield st, box
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def H(u="u1", role=None):
    return tok(u, role)


def body(doc, **kw):
    today = date.today()
    b = {"document_id": doc, "exam_date": (today + timedelta(days=9)).isoformat(), "daily_minutes": 45,
         "topics": [{"title": "Giriş", "weight": 0.2}, {"title": "Hücre zarı", "weight": 0.5}, {"title": "Madde alışverişi", "weight": 0.3}]}
    b.update(kw)
    return b


def make_rm(doc, **kw):
    r = client.post("/api/roadmaps", json=body(doc, **kw), headers=H())
    assert r.status_code == 201, r.text
    return r.json()


def correct(st, rid, kind, wrong_odd=False):
    a = next(x for x in st.rm["assessments"] if x["roadmap_id"] == rid and x["kind"] == kind)
    return [(q["answer"] + (1 if wrong_odd and i % 2 else 0)) % 4 for i, q in enumerate(a["questions"])]


def go_active(st, box, rid):
    """Ön testi çöz (tümü doğru) ve rotayı etkinleştir."""
    box["replies"] = [quiz_json(10)]
    r = client.post(f"/api/roadmaps/{rid}/assessments/pre/start", headers=H())
    assert r.status_code == 200, r.text
    n = r.json()["total"]
    r = client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": correct(st, rid, "pre")}, headers=H())
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------------------------------------ erişim
def test_disabled_returns_404(env, monkeypatch):
    monkeypatch.setenv("ROADMAP_ENABLED", "false"); get_settings.cache_clear()
    assert client.get("/api/roadmaps", headers=H()).status_code == 404


def test_login_required(env):
    nil = "00000000-0000-0000-0000-000000000000"
    for m, p in [("get", "/api/roadmaps"), ("post", "/api/roadmaps"), ("get", f"/api/roadmaps/{nil}"), ("get", "/api/study-prefs"),
                 ("post", f"/api/roadmap-tasks/{nil}/check"), ("get", "/api/reviews/due?roadmap_id=" + nil), ("post", "/api/reviews"),
                 ("get", "/api/admin/research/summary")]:
        assert getattr(client, m)(p).status_code == 401, (m, p)


# ------------------------------------------------------------------------------------------------ konu çıkarma
def test_topics_preview_cached_and_limited(env, monkeypatch):
    st, box = env
    doc = new_doc()
    r = client.post("/api/roadmaps/topics-preview", json={"document_id": doc}, headers=H())
    assert r.status_code == 200 and len(r.json()["topics"]) == 3 and r.json()["cached"] is False
    assert r.json()["topics"][1]["prereq_positions"] == [1]
    calls = len(box["calls"])
    r2 = client.post("/api/roadmaps/topics-preview", json={"document_id": doc}, headers=H())
    assert r2.json()["cached"] is True and len(box["calls"]) == calls           # önbellek: ek LLM çağrısı yok
    assert ("u1", "roadmap_topics") in st.usage and all(c[1] == "fast" for c in box["calls"])
    rm_router._topic_cache.clear()
    monkeypatch.setenv("DAILY_ROADMAP_LIMIT", "1"); get_settings.cache_clear()
    r3 = client.post("/api/roadmaps/topics-preview", json={"document_id": doc}, headers={**H(), "X-Lang": "en"})
    assert r3.status_code == 429 and "daily topic extraction limit (1)" in r3.json()["detail"]


def test_topics_preview_bad_model_output(env):
    st, box = env
    box["replies"] = ["bu json değil"]
    r = client.post("/api/roadmaps/topics-preview", json={"document_id": new_doc()}, headers=H())
    assert r.status_code == 502 and "sk-ant" not in r.text


# ------------------------------------------------------------------------------------------------ oluşturma
def test_create_returns_feasibility_and_blocks_duplicates(env):
    doc = new_doc()
    out = make_rm(doc)
    assert out["roadmap"]["status"] == "draft" and out["feasibility"]["study_days"] == 9
    assert abs(sum(t["weight"] for t in out["topics"]) - 1) < 0.01
    assert client.post("/api/roadmaps", json=body(doc), headers=H()).status_code == 409


@pytest.mark.parametrize("kw,msg", [
    ({"exam_date": date.today().isoformat()}, "after the start"),
    ({"exam_date": (date.today() + timedelta(days=200)).isoformat()}, "180 days"),
    ({"start_date": (date.today() - timedelta(days=1)).isoformat()}, "past"),
])
def test_create_date_validation(env, kw, msg):
    r = client.post("/api/roadmaps", json=body(new_doc(), **kw), headers={**H(), "X-Lang": "en"})
    assert r.status_code == 422 and msg in r.json()["detail"]


def test_create_validation_422(env):
    doc = new_doc()
    assert client.post("/api/roadmaps", json=body(doc, daily_minutes=5), headers=H()).status_code == 422
    assert client.post("/api/roadmaps", json=body(doc, preferred_tools=["qa"]), headers=H()).status_code == 422
    assert client.post("/api/roadmaps", json=body(doc, study_days=[8]), headers=H()).status_code == 422
    assert client.post("/api/roadmaps", json=body(doc, retention_days=[3]), headers=H()).status_code == 422
    r = client.post("/api/roadmaps", json=body(doc, study_days=[(date.today() + timedelta(days=1)).isoweekday() % 7 + 1],
                                               exam_date=(date.today() + timedelta(days=2)).isoformat()), headers=H())
    assert r.status_code in (201, 422)


def test_isolation_between_users(env):
    doc = new_doc()
    rid = make_rm(doc)["roadmap"]["id"]
    assert client.get(f"/api/roadmaps/{rid}", headers=H("u2")).status_code == 404
    assert client.delete(f"/api/roadmaps/{rid}", headers=H("u2")).status_code == 404
    assert client.get("/api/roadmaps", headers=H("u2")).json() == []
    assert client.post("/api/roadmaps", json=body(doc), headers=H("u2")).status_code == 404     # başkasının belgesi


# ------------------------------------------------------------------------------------------------ ön test ve plan
def test_pretest_flow_builds_plan(env):
    st, box = env
    doc = new_doc()
    rid = make_rm(doc)["roadmap"]["id"]
    box["replies"] = [quiz_json(10)]
    r = client.post(f"/api/roadmaps/{rid}/assessments/pre/start", headers=H())
    q = r.json()
    assert r.status_code == 200 and q["total"] == 10
    assert "answer" not in json.dumps(q) and "explanation" not in json.dumps(q)       # cevaplar istemciye gitmez
    prompt = box["calls"][-1][3]
    assert "Konular (numara: başlık (soru sayısı))" in prompt
    again = client.post(f"/api/roadmaps/{rid}/assessments/pre/start", headers=H()).json()
    assert again["questions"] == q["questions"]                                       # yarım kalan test: aynı sorular
    answers = correct(st, rid, "pre", wrong_odd=True)                                  # yarısı yanlış
    res = client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": answers}, headers=H()).json()
    assert res["score"] == 5 and res["pct"] == 50.0 and res["error_cards"] == 5
    assert res["topic_scores"] and res["feasibility"]["study_days"] == 9
    d = client.get(f"/api/roadmaps/{rid}", headers=H()).json()
    assert d["roadmap"]["status"] == "active" and len(d["stages"]) == 9 + 2          # + 7. ve 30. gün kalıcılık
    assert any(c["source"] == "quiz" for c in st.study["flashcards"])
    assert client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": answers}, headers=H()).status_code == 409


def test_complete_validates_answers(env):
    st, box = env
    rid = make_rm(new_doc())["roadmap"]["id"]
    assert client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": []}, headers=H()).status_code == 409
    box["replies"] = [quiz_json(10)]
    client.post(f"/api/roadmaps/{rid}/assessments/pre/start", headers=H())
    assert client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": [0]}, headers=H()).status_code == 422
    assert client.post(f"/api/roadmaps/{rid}/assessments/pre/complete", json={"answers": [9] * 10}, headers=H()).status_code == 422


def test_skip_pretest_activates_with_neutral_mastery(env):
    rid = make_rm(new_doc())["roadmap"]["id"]
    assert client.post(f"/api/roadmaps/{rid}/activate", headers=H()).status_code == 200
    d = client.get(f"/api/roadmaps/{rid}", headers=H()).json()
    assert d["roadmap"]["status"] == "active" and all(t["mastery"] == 0.5 for t in d["topics"])
    assert client.post(f"/api/roadmaps/{rid}/activate", headers=H()).status_code == 409
    assert client.post(f"/api/roadmaps/{rid}/assessments/pre/start", headers=H()).status_code == 409


def test_post_assessment_uses_different_questions_and_completes_task(env):
    st, box = env
    rid = make_rm(new_doc())["roadmap"]["id"]
    go_active(st, box, rid)
    box["replies"] = [quiz_json(10)]
    client.post(f"/api/roadmaps/{rid}/assessments/post/start", headers=H())
    assert "TEKRAR SORMA" in box["calls"][-1][3]                                       # ön test soruları kaçınma listesinde
    r = client.post(f"/api/roadmaps/{rid}/assessments/post/complete", json={"answers": correct(st, rid, "post")}, headers=H()).json()
    assert r["pct"] == 100.0
    rep = client.get(f"/api/roadmaps/{rid}/report", headers=H()).json()
    assert rep["post_pct"] == 100.0 and rep["pre_pct"] == 100.0 and rep["hake_g"] is None
    post_tasks = [t for t in st.rm["roadmap_tasks"] if t["tool"] == "assessment" and t["params"].get("kind") == "post"]
    assert post_tasks and post_tasks[0]["status"] == "done"


def test_retention_not_open_before_date(env):
    st, box = env
    rid = make_rm(new_doc())["roadmap"]["id"]
    go_active(st, box, rid)
    box["replies"] = [quiz_json(10)]
    r = client.post(f"/api/roadmaps/{rid}/assessments/retention/start?offset_days=7", headers=H())
    assert r.status_code == 409
    assert client.post(f"/api/roadmaps/{rid}/assessments/retention/start?offset_days=11", headers=H()).status_code == 404


# ------------------------------------------------------------------------------------------------ bugün ve görevler
def active_rm(env, **kw):
    st, box = env
    doc = new_doc()
    rid = make_rm(doc, **kw)["roadmap"]["id"]
    client.post(f"/api/roadmaps/{rid}/activate", headers=H())
    return st, box, doc, rid


def first_task(st, rid, tool):
    return next(t for t in sorted(st.rm["roadmap_tasks"], key=lambda t: t["position"]) if t["roadmap_id"] == rid and t["tool"] == tool)


def test_today_lists_tasks(env):
    st, box, doc, rid = active_rm(env)
    t = client.get(f"/api/roadmaps/{rid}/today", headers=H()).json()
    assert t["stage"]["stage_no"] == 1 and t["tasks"] and t["missed_tasks"] == 0


def test_check_requires_server_evidence(env):
    st, box, doc, rid = active_rm(env)
    task = first_task(st, rid, "qa")
    assert client.post(f"/api/roadmap-tasks/{task['id']}/start", headers=H()).status_code == 200
    r = client.post(f"/api/roadmap-tasks/{task['id']}/check", headers=H()).json()
    assert r["done"] is False and r["progress"][0] == 0                                # kayıt yok → tamamlanmaz
    for i in range(2):                                                                 # gerçek soru kayıtları
        st.qa.append({"id": str(uuid.uuid4()), "document_id": doc, "user_id": "u1", "question": f"s{i}", "answer": "c",
                      "created_at": (datetime.now() + timedelta(seconds=5)).isoformat()})
    r = client.post(f"/api/roadmap-tasks/{task['id']}/check", headers=H()).json()
    assert r["done"] is True
    assert next(x for x in st.rm["roadmap_tasks"] if x["id"] == task["id"])["status"] == "done"


def test_cards_task_counts_only_new_cards(env):
    st, box, doc, rid = active_rm(env, preferred_tools=["cards", "quiz"])
    task = first_task(st, rid, "cards")
    st.study["flashcards"].append({"id": str(uuid.uuid4()), "document_id": doc, "user_id": "u1", "front": "eski", "back": "k",
                                   "source": "manual", "created_at": "2020-01-01T00:00:00"})
    client.post(f"/api/roadmap-tasks/{task['id']}/start", headers=H())
    assert client.post(f"/api/roadmap-tasks/{task['id']}/check", headers=H()).json()["done"] is False
    need = task["goal"]["cards"]
    for i in range(need):
        st.study["flashcards"].append({"id": str(uuid.uuid4()), "document_id": doc, "user_id": "u1", "front": f"y{i}", "back": "k",
                                       "source": "ai", "created_at": (datetime.now() + timedelta(seconds=5)).isoformat()})
    assert client.post(f"/api/roadmap-tasks/{task['id']}/check", headers=H()).json()["done"] is True


def test_self_complete_needs_min_time_and_only_for_unverifiable(env):
    st, box, doc, rid = active_rm(env, preferred_tools=["audio", "cards"])
    t = first_task(st, rid, "audio")
    assert client.post(f"/api/roadmap-tasks/{t['id']}/self-complete", headers=H()).status_code == 409   # başlatılmadı
    client.post(f"/api/roadmap-tasks/{t['id']}/start", headers=H())
    assert client.post(f"/api/roadmap-tasks/{t['id']}/self-complete", headers=H()).status_code == 409   # süre yok
    row = next(x for x in st.rm["roadmap_tasks"] if x["id"] == t["id"])
    row["evidence"]["started_at"] = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    assert client.post(f"/api/roadmap-tasks/{t['id']}/self-complete", headers=H()).json()["done"] is True
    c = first_task(st, rid, "cards")
    assert client.post(f"/api/roadmap-tasks/{c['id']}/self-complete", headers=H()).status_code == 409    # doğrulanabilir araç
    assert client.post(f"/api/roadmap-tasks/{uuid.uuid4()}/check", headers=H("u2")).status_code == 404


def test_stage_completion_moves_character(env):
    st, box, doc, rid = active_rm(env, preferred_tools=["audio", "cards"])
    stage1 = next(s for s in st.rm["roadmap_stages"] if s["stage_no"] == 1)
    for t in st.rm["roadmap_tasks"]:
        if t["stage_id"] == stage1["id"]:
            if t["tool"] == "audio":
                t["evidence"] = {"started_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}
            else:
                t["status"] = "done"
    last = None
    for t in [x for x in st.rm["roadmap_tasks"] if x["stage_id"] == stage1["id"] and x["tool"] == "audio"]:
        last = client.post(f"/api/roadmap-tasks/{t['id']}/self-complete", headers=H()).json()
    assert last["stage_done"] is True and last["moved_to"] == 2
    assert next(r for r in st.rm["roadmaps"] if r["id"] == rid)["character_stage"] == 1


# ------------------------------------------------------------------------------------------------ yeniden planlama
def test_patch_replans_and_keeps_done_stages(env):
    st, box, doc, rid = active_rm(env)
    before = len(st.rm["roadmap_stages"])
    r = client.patch(f"/api/roadmaps/{rid}", json={"daily_minutes": 90}, headers=H())
    assert r.status_code == 200 and r.json()["roadmap"]["plan_version"] == 2 and r.json()["feasibility"]
    assert len(st.rm["roadmap_stages"]) == before                                      # aynı gün sayısı, yeniden kuruldu
    assert max(t["minutes"] for t in st.rm["roadmap_tasks"]) > 0
    r = client.patch(f"/api/roadmaps/{rid}", json={"title": "Yeni ad"}, headers=H())
    assert r.json()["roadmap"]["plan_version"] == 2                                    # plan etkilenmediyse sürüm artmaz
    bad = client.patch(f"/api/roadmaps/{rid}", json={"exam_date": date.today().isoformat()}, headers=H())
    assert bad.status_code == 422


def test_patch_failed_replan_restores_values(env):
    st, box, doc, rid = active_rm(env)
    # bugünden sonrası 1 gün: yalnızca çalışılmayan bir güne denk gelen gün seçimiyle plan çıkmaz
    tomorrow = date.today() + timedelta(days=1)
    r = client.patch(f"/api/roadmaps/{rid}", json={"exam_date": tomorrow.isoformat(),
                                                    "study_days": [d for d in range(1, 8) if d != date.today().isoweekday()][:1]},
                     headers=H())
    if r.status_code == 422:
        row = next(x for x in st.rm["roadmaps"] if x["id"] == rid)
        assert row["plan_version"] == 1


def test_delete_cascades_but_keeps_cards(env):
    st, box, doc, rid = active_rm(env)
    st.study["flashcards"].append({"id": "c1", "document_id": doc, "user_id": "u1", "front": "f", "back": "b", "source": "manual", "created_at": "x"})
    assert client.delete(f"/api/roadmaps/{rid}", headers=H()).status_code == 204
    assert not st.rm["roadmap_stages"] and not st.rm["roadmap_tasks"] and st.study["flashcards"]


# ------------------------------------------------------------------------------------------------ aralıklı tekrar
def test_review_flow_srs(env):
    st, box, doc, rid = active_rm(env)
    st.study["flashcards"] += [{"id": str(uuid.uuid4()), "document_id": doc, "user_id": "u1", "front": f"F{i}", "back": f"B{i}",
                                "source": "manual", "created_at": "x"} for i in range(3)]
    due = client.get(f"/api/reviews/due?roadmap_id={rid}", headers=H()).json()
    assert len(due) == 3
    cid = due[0]["card_id"]
    r = client.post("/api/reviews", json={"card_id": cid, "grade": 4}, headers=H()).json()
    assert r["interval_days"] == 1 and r["repetitions"] == 1
    assert len(client.get(f"/api/reviews/due?roadmap_id={rid}", headers=H()).json()) == 2
    assert len(st.rm["review_log"]) == 1 and st.rm["review_log"][0]["roadmap_id"] == rid
    assert client.post("/api/reviews", json={"card_id": cid, "grade": 4}, headers=H("u2")).status_code == 404
    assert client.post("/api/reviews", json={"card_id": cid, "grade": 9}, headers=H()).status_code == 422
    assert client.post("/api/reviews", json={"card_id": "bozuk", "grade": 3}, headers=H()).status_code == 404


def test_review_task_counts_review_log(env):
    st, box, doc, rid = active_rm(env)
    t = {"id": str(uuid.uuid4()), "stage_id": next(s["id"] for s in st.rm["roadmap_stages"] if s["stage_no"] == 1),
         "roadmap_id": rid, "user_id": "u1", "position": 99, "tool": "review", "topic_position": 1, "minutes": 5,
         "params": {}, "goal": {"reviews": 2}, "required": False, "status": "todo", "evidence": {}}
    st.rm["roadmap_tasks"].append(t)
    client.post(f"/api/roadmap-tasks/{t['id']}/start", headers=H())
    for i in range(2):
        st.study["flashcards"].append({"id": str(uuid.uuid4()), "document_id": doc, "user_id": "u1", "front": f"F{i}", "back": "b", "source": "manual", "created_at": "x"})
    for c in client.get(f"/api/reviews/due?roadmap_id={rid}", headers=H()).json()[:2]:
        client.post("/api/reviews", json={"card_id": c["card_id"], "grade": 4}, headers=H())
    assert client.post(f"/api/roadmap-tasks/{t['id']}/check", headers=H()).json()["done"] is True


# ------------------------------------------------------------------------------------------------ tercihler ve abonelik
def test_prefs_consent_and_unsubscribe(env):
    st, box = env
    p = client.get("/api/study-prefs", headers=H()).json()
    assert "unsubscribe_token" not in p and p["research_consent"] is False
    p = client.put("/api/study-prefs", json={"research_consent": True, "reminder_hour": 20}, headers=H()).json()
    assert p["research_consent"] is True and p["consent_version"] == "2026-12-v1" and p["reminder_hour"] == 20
    assert client.put("/api/study-prefs", json={"timezone": "Mars/Base"}, headers=H()).status_code == 422
    assert client.put("/api/study-prefs", json={"reminder_hour": 3}, headers=H()).status_code == 422
    p = client.put("/api/study-prefs", json={"research_consent": False}, headers=H()).json()
    assert p["research_consent"] is False and p["research_consent_at"] is None
    token = st.rm["study_prefs"][0]["unsubscribe_token"]
    assert client.post(f"/api/reminders/unsubscribe?t={token}").status_code == 200        # JWT YOK
    assert st.rm["study_prefs"][0]["reminder_mode"] == "off"
    assert client.post("/api/reminders/unsubscribe", json={"token": str(uuid.uuid4())}).status_code == 404
    assert client.post("/api/reminders/unsubscribe?t=bozuk").status_code == 404


def test_unsubscribe_passes_guards_even_when_2fa_and_active_guard_enabled(env, monkeypatch):
    monkeypatch.setenv("EMAIL_2FA_ENABLED", "true"); monkeypatch.setenv("EMAIL_2FA_SECRET", "s" * 40)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k"); get_settings.cache_clear()
    st, box = env
    client.get("/api/study-prefs", headers=H())          # tercih satırı (2FA kapısı bunu engeller; jetonu doğrudan ekle)
    st.rm["study_prefs"].append({"user_id": "u9", "unsubscribe_token": (t := str(uuid.uuid4())), "reminder_mode": "missed"})
    assert client.post(f"/api/reminders/unsubscribe?t={t}").status_code == 200
    assert client.get("/api/study-prefs", headers=H()).status_code in (401, 403)


# ------------------------------------------------------------------------------------------------ yönetici araştırma
def test_research_export_admin_only_and_salt_required(env, monkeypatch):
    st, box = env
    assert client.get("/api/admin/research/summary", headers=H()).status_code == 403
    st.profiles = getattr(st, "profiles", {})
    async def gp(uid): return {"id": uid, "role": "admin", "is_active": True, "email": "a@x.com"}
    st.get_profile = gp
    async def audit(row): pass
    st.add_audit = audit
    assert client.get("/api/admin/research/summary", headers=H("a1", "admin")).status_code == 409   # tuz yok
    monkeypatch.setenv("RESEARCH_SALT", "s" * 32); get_settings.cache_clear()
    async def exp(salt):
        return [{"pid": "p1", "roadmap_id": "r", "days": 9, "daily_minutes": 45, "target": 70, "pre_pct": 40, "post_pct": 70,
                 "ret7_pct": 65, "ret30_pct": None, "tasks_done": 3, "tasks_total": 4, "reviews": 5, "active_days": 6}]
    st.research_export = exp
    s = client.get("/api/admin/research/summary", headers=H("a1", "admin")).json()
    assert s["participants"] == 1 and s["hake_g"]["mean"] == 0.5 and s["ret30"]["n"] == 0
    c = client.get("/api/admin/research/export.csv", headers=H("a1", "admin"))
    assert c.status_code == 200 and c.text.splitlines()[0].startswith("pid,") and "p1" in c.text
    assert "user" not in c.text.lower().split("\n")[1]
