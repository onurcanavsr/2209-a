"""Faz 17 çekirdeği: planlayıcı, yeniden dengeleme, SM-2, metrikler, konu çıkarma, test konu etiketi (saf mantık)."""
import json
import random
from datetime import date, datetime, timedelta, timezone

import pytest

from app import quiz as quiz_logic
from app.roadmap import metrics, srs, topics as tp
from app.roadmap.planner import (LEARN_ORDER, PlanError, PlanInput, Topic, available_days, plan_roadmap, rebalance)

START = date(2026, 12, 10)          # perşembe
ALL = {1, 2, 3, 4, 5, 6, 7}


def topics(n, **kw):
    return [Topic(i + 1, f"Konu {i + 1}", weight=1 / n, **kw) for i in range(n)]


def make(days, daily=45, n_topics=5, study=ALL, tools=("summary", "qa", "cards", "quiz"), **kw):
    return plan_roadmap(PlanInput(START, START + timedelta(days), set(study), daily, tools=list(tools),
                                  topics=topics(n_topics), **kw))


def work(plan):
    return [s for s in plan.stages if s.kind != "retention"]


# ---------------------------------------------------------------- planlayıcı
def test_stage_count_follows_user_chosen_days_not_a_fixed_week():
    for days in (1, 3, 7, 12, 30, 90, 180):
        p = make(days)
        assert len(work(p)) == days == p.study_day_count


def test_only_selected_weekdays_become_stages():
    p = make(14, study={1, 3, 5})                         # Pzt-Çar-Cum
    assert all(s.day.isoweekday() in {1, 3, 5} for s in work(p))
    assert len(work(p)) == len(available_days(START, START + timedelta(14), {1, 3, 5}))


def test_no_study_day_in_range_is_an_error():
    with pytest.raises(PlanError):
        plan_roadmap(PlanInput(START, START + timedelta(1), {1}, 45, topics=topics(2)))   # tek gün, perşembe seçilmemiş
    with pytest.raises(PlanError):
        plan_roadmap(PlanInput(START, START + timedelta(5), ALL, 45, topics=[]))
    with pytest.raises(PlanError):
        plan_roadmap(PlanInput(START, START, ALL, 45, topics=topics(2)))


def test_pretest_first_posttest_last_retention_after_exam():
    p = make(10, pretest_done=False, retention_days=[7, 30])
    w = work(p)
    assert w[0].kind == "pretest" and w[0].tasks[0].params["kind"] == "pre"
    assert w[-1].kind == "posttest" and w[-1].tasks[-1].params["kind"] == "post"
    ret = [s for s in p.stages if s.kind == "retention"]
    exam = START + timedelta(10)
    assert [s.day for s in ret] == [exam + timedelta(7), exam + timedelta(30)]
    assert all(s.day >= exam for s in ret) and [s.no for s in p.stages] == list(range(1, len(p.stages) + 1))


def test_user_chooses_retention_points():
    assert [s.day for s in make(5, retention_days=[14]).stages if s.kind == "retention"] == [START + timedelta(5 + 14)]
    assert not [s for s in make(5, retention_days=[], include_retention=False).stages if s.kind == "retention"]


def test_every_topic_is_learned_at_least_once_when_capacity_allows():
    p = make(12, daily=60, n_topics=6)
    learned = {t.topic for s in work(p) for t in s.tasks if t.tool in LEARN_ORDER and t.topic}
    assert learned == set(range(1, 7)) and p.coverage == 1.0 and p.skipped_topics == []


def test_capacity_is_respected():
    for days, daily in ((3, 30), (7, 45), (30, 20), (60, 90)):
        for s in work(make(days, daily=daily, n_topics=8)):
            assess = sum(t.minutes for t in s.tasks if t.tool == "assessment")
            assert s.minutes - assess <= max(int(daily * 1.1) - assess, 5)


def test_too_little_time_reports_coverage_and_recommendation():
    p = make(3, daily=20, n_topics=10)
    assert p.coverage < 1.0 and p.recommended_minutes > 20


def test_weak_and_focus_topics_get_more_time():
    t = topics(4)
    t[0].mastery, t[1].mastery, t[2].mastery, t[3].mastery = 0.95, 0.05, 0.95, 0.95
    t[3].focus = True
    p = plan_roadmap(PlanInput(START, START + timedelta(30), ALL, 30, topics=t, tools=["summary", "qa", "cards"]))
    mins = {i: sum(x.minutes for s in work(p) for x in s.tasks if x.topic == i and x.tool in LEARN_ORDER) for i in range(1, 5)}
    assert mins[2] > mins[1] and mins[2] > mins[3]            # zayıf konu
    assert mins[4] > mins[1]                                  # odak konu


def test_tool_preferences_are_honoured():
    p = make(10, tools=("audio", "read"))
    tools = {t.tool for s in work(p) for t in s.tasks if t.tool != "assessment"}
    assert tools <= {"audio", "read", "quiz", "qa", "review"} and {"audio", "read"} & tools
    assert "cards" not in tools and "summary" not in tools


def test_reviews_follow_learning_and_never_precede_it():
    p = make(20, n_topics=4)
    first = {}
    for s in work(p):
        for t in s.tasks:
            if t.tool in LEARN_ORDER and t.topic:
                first.setdefault(t.topic, s.no)
    for s in work(p):
        for t in s.tasks:
            if t.tool == "review":
                assert all(first[x] < s.no or s.kind in ("mixed", "mock", "posttest") for x in t.params["topics"] if x in first)
    assert sum(1 for s in work(p) for t in s.tasks if t.tool == "review") >= 4


def test_mock_and_mixed_days_exist_in_long_plans_and_no_empty_stage():
    p = make(30)
    kinds = [s.kind for s in work(p)]
    assert "mock" in kinds and "mixed" in kinds and all(s.tasks for s in p.stages)


def test_replan_skips_already_learned_topics():
    t = topics(3)
    t[0].learned = True
    p = plan_roadmap(PlanInput(START, START + timedelta(10), ALL, 45, topics=t))
    assert not [1 for s in work(p) for x in s.tasks if x.topic == 1 and x.tool in LEARN_ORDER]
    assert any(x.tool == "review" and 1 in x.params["topics"] for s in work(p) for x in s.tasks)


def test_deterministic():
    a, b = make(15), make(15)
    sig = lambda p: [(s.no, s.day, s.kind, [(t.tool, t.minutes, t.topic) for t in s.tasks]) for s in p.stages]
    assert sig(a) == sig(b)


def test_planner_invariants_hold_for_random_inputs():
    rnd = random.Random(7)
    for _ in range(400):
        days = rnd.choice([1, 2, 3, 5, 8, 14, 30, 90, 180])
        study = set(rnd.sample(range(1, 8), rnd.randint(1, 7)))
        nt, daily = rnd.randint(1, 12), rnd.choice([10, 20, 45, 90, 240])
        tools = rnd.sample(["summary", "qa", "cards", "quiz", "audio", "read"], rnd.randint(2, 6))
        tps = [Topic(i + 1, f"T{i}", rnd.random(), rnd.random(), rnd.random() < .2) for i in range(nt)]
        pre = rnd.random() < .5
        try:
            p = plan_roadmap(PlanInput(START, START + timedelta(days), study, daily, rnd.choice([40, 70, 100]),
                                       rnd.choice(["easy", "medium", "hard"]), tools, tps, pretest_done=pre))
        except PlanError:
            assert not available_days(START, START + timedelta(days), study)
            continue
        w = work(p)
        assert all(s.tasks for s in p.stages) and all(s.day < START + timedelta(days) for s in w)
        posts = [s for s in w if any(t.params.get("kind") == "post" for t in s.tasks)]
        assert posts == [w[-1]] and 0 <= p.coverage <= 1
        learned = {t.topic for s in w for t in s.tasks if t.tool in LEARN_ORDER and t.topic}
        assert {t.position for t in tps} - learned - set(p.skipped_topics) == set()
        for s in w:
            a = sum(t.minutes for t in s.tasks if t.tool == "assessment")
            assert s.minutes - a <= max(int(daily * 1.1) - a, 5)


# ---------------------------------------------------------------- yeniden dengeleme
def _stage(no, day, kind, tasks, status="open"):
    return {"stage_no": no, "scheduled_date": day, "kind": kind, "status": status, "id": f"s{no}", "tasks": tasks}


def _t(i, tool, m=10, status="todo", **kw):
    return {"id": f"t{i}", "tool": tool, "minutes": m, "status": status, "required": True, "params": kw.get("params", {})}


def test_rebalance_moves_missed_learning_forward_and_marks_stage_missed():
    d = START
    stages = [_stage(1, d, "learn", [_t(1, "summary"), _t(2, "qa", status="done")]),
              _stage(2, d + timedelta(1), "learn", [_t(3, "cards", 15)]),
              _stage(3, d + timedelta(2), "learn", []),
              _stage(4, d + timedelta(3), "posttest", [_t(4, "assessment", 20, params={"kind": "post"})])]
    missed, moves = rebalance(stages, d + timedelta(1), 45)
    assert missed == [1] and [(m.task_id, m.to_stage_no) for m in moves] == [("t1", 2)]


def test_rebalance_does_not_move_reviews_posttest_or_overfill():
    d = START
    stages = [_stage(1, d, "learn", [_t(1, "review"), _t(2, "assessment", 20, params={"kind": "post"})]),
              _stage(2, d + timedelta(1), "learn", [_t(3, "cards", 40)]),
              _stage(3, d + timedelta(2), "learn", []),
              _stage(4, d + timedelta(3), "posttest", [_t(4, "assessment", 20, params={"kind": "post"})])]
    _, moves = rebalance(stages, d + timedelta(1), 45)
    assert moves == []
    stages[0]["tasks"] = [_t(5, "summary", 30)]
    _, moves = rebalance(stages, d + timedelta(1), 45)
    assert moves[0].to_stage_no == 3             # 2. aşama dolu (40+30>49), 3. aşamaya


def test_rebalance_moves_missed_pretest_to_today():
    d = START
    stages = [_stage(1, d, "pretest", [_t(1, "assessment", 15, params={"kind": "pre"})]),
              _stage(2, d + timedelta(1), "learn", [])]
    _, moves = rebalance(stages, d + timedelta(1), 45)
    assert [(m.task_id, m.to_stage_no) for m in moves] == [("t1", 2)]


# ---------------------------------------------------------------- SM-2
NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def test_srs_intervals_grow_and_lapse_resets():
    ease, itv, reps = 2.5, 0, 0
    seen = []
    for _ in range(4):
        ease, itv, reps, due = srs.schedule(ease, itv, reps, 4, NOW)
        seen.append(itv)
    assert seen[:3] == [1, 3, round(3 * 2.5)] and seen[3] > seen[2] and due > NOW
    e2, i2, r2, d2 = srs.schedule(ease, itv, reps, 1, NOW)
    assert (i2, r2) == (1, 0) and e2 < ease and d2 == NOW + timedelta(days=1)


def test_srs_ease_bounds_and_grade_validation():
    e = 1.4
    for _ in range(5):
        e, *_ = srs.schedule(e, 5, 3, 3, NOW)
    assert e >= 1.3
    assert srs.schedule(2.5, 5, 3, 5, NOW)[0] > 2.5
    with pytest.raises(ValueError):
        srs.schedule(2.5, 1, 1, 6, NOW)


def test_srs_pulls_review_to_day_before_exam():
    exam = NOW + timedelta(days=5)
    _, itv, _, due = srs.schedule(2.5, 10, 3, 5, NOW, exam)        # normalde ~27 gün sonra
    assert due == exam - timedelta(days=1)
    _, _, _, due2 = srs.schedule(2.5, 1, 1, 4, NOW, NOW + timedelta(hours=5))   # sınav yarın: değişmez
    assert due2 == NOW + timedelta(days=3)


# ---------------------------------------------------------------- metrikler
def test_metrics():
    assert metrics.pct(7, 10) == 70.0 and metrics.pct(None, 10) is None and metrics.pct(1, 0) is None
    assert metrics.raw_gain(40, 70) == 30.0
    assert metrics.normalized_gain(40, 70) == 0.5 and metrics.normalized_gain(100, 100) is None
    assert metrics.normalized_gain(50, 40) == -0.2                       # düşüş de raporlanır
    assert metrics.retention_ratio(80, 60) == 0.75 and metrics.retention_ratio(0, 10) is None
    assert metrics.adherence(3, 4) == 0.75 and metrics.adherence(0, 0) is None
    assert metrics.smoothed_mastery(0, 0) == 0.5 and 0 < metrics.smoothed_mastery(0, 3) < metrics.smoothed_mastery(3, 3) < 1
    qs = [{"topic": 1, "answer": 0}, {"topic": 1, "answer": 1}, {"topic": 2, "answer": 2}, {"answer": 0}]
    assert metrics.topic_scores(qs, [0, 0, 2, 0]) == {"1": {"correct": 1, "total": 2}, "2": {"correct": 1, "total": 1}}


# ---------------------------------------------------------------- konu çıkarma
def test_parse_topics_validates_and_weights_by_pages():
    raw = json.dumps({"konular": [
        {"baslik": "ER modeli", "ozet": "varlık-ilişki", "sayfa_bas": 1, "sayfa_son": 4, "onkosul": []},
        {"baslik": "SQL JOIN", "ozet": "", "sayfa_bas": 5, "sayfa_son": 6, "onkosul": [1, 9]},
        {"baslik": "ER modeli", "sayfa_bas": 1, "sayfa_son": 2},       # yinelenen başlık atılır
        {"baslik": "x"},                                              # çok kısa
        "bozuk"]})
    out = tp.parse_topics("```json\n" + raw + "\n```", page_count=10)
    assert [t["title"] for t in out] == ["ER modeli", "SQL JOIN"]
    assert out[1]["prereq"] == [1] and out[0]["weight"] > out[1]["weight"] and abs(sum(t["weight"] for t in out) - 1) < 0.01
    with pytest.raises(quiz_logic.QuizParseError):
        tp.parse_topics("{}")


def test_heuristic_topics_cover_all_pages():
    out = tp.heuristic_topics("Belge", 20)
    assert out[0]["page_from"] == 1 and out[-1]["page_to"] == 20 and abs(sum(t["weight"] for t in out) - 1) < 0.01
    assert tp.heuristic_topics("Belge", None)[0]["page_from"] is None


# ---------------------------------------------------------------- test konu etiketi (quiz.py)
def _q(i, k=None):
    d = {"soru": f"Soru numarası {i} nedir acaba?", "secenekler": [f"a{i}", f"b{i}", f"c{i}", f"d{i}"], "dogru": 1,
         "aciklama": "çünkü"}
    if k is not None:
        d["k"] = k
    return d


def test_quiz_topic_tags_are_kept_only_when_valid():
    raw = json.dumps({"sorular": [_q(1, 1), _q(2, 7), _q(3, "x"), _q(4)]})
    out = quiz_logic.parse_quiz(raw, 4, topic_numbers={1, 2})
    assert [q.get("topic") for q in out] == [1, None, None, None]
    assert all("topic" not in q for q in quiz_logic.parse_quiz(raw, 4))      # eski çağrı davranışı aynı


def test_quiz_prompt_mentions_topics_and_avoid_list_only_when_given():
    base = quiz_logic.build_prompt("Başlık", "metin", 5, "medium")
    assert "'k'" not in base and "tekrar etme" not in base
    p = quiz_logic.build_prompt("Başlık", "metin", 5, "medium", topics=[(1, "ER"), (2, "JOIN")], avoid=["Eski soru?"])
    assert "1: ER" in p and "'k'" in p and "Eski soru?" in p
    pe = quiz_logic.build_prompt("T", "text", 5, "medium", "en", topics=[(1, "ER")], avoid=["Old?"])
    assert "Topics (number: title)" in pe and "Old?" in pe
