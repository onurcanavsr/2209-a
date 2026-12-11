"""Rota planlayıcısı (saf çekirdek): kapasite, sabit aşamalar, tekrar yerleşimi, uç durumlar, yeniden dengeleme."""
from datetime import date, timedelta

import pytest

from app.roadmap import planner as pl
from app.roadmap.planner import PlanError, PlanInput, RbStage, RbTask, Topic, plan_roadmap, rebalance

MON = date(2026, 12, 7)   # pazartesi


def topics(n=6, mastery=0.5):
    return [Topic(i, f"Konu {i}", weight=1 / n, mastery=mastery, page_from=i * 3 - 2, page_to=i * 3) for i in range(1, n + 1)]


def inp(days=9, minutes=45, n_topics=6, **kw):
    base = dict(start=MON, exam=MON + timedelta(days=days), study_days=[1, 2, 3, 4, 5, 6, 7],
                daily_minutes=minutes, topics=topics(n_topics))
    base.update(kw)
    return PlanInput(**base)


def study_stages(res):
    return [s for s in res.stages if s.kind != "retention"]


def test_deterministic():
    a, b = plan_roadmap(inp()), plan_roadmap(inp())
    assert [(s.stage_no, s.date, s.kind, [(t.tool, t.minutes, t.topic_position) for t in s.tasks]) for s in a.stages] == \
           [(s.stage_no, s.date, s.kind, [(t.tool, t.minutes, t.topic_position) for t in s.tasks]) for s in b.stages]
    assert a.coverage == b.coverage


@pytest.mark.parametrize("days", [1, 2, 3, 5, 9, 14, 60, 120, 180])
@pytest.mark.parametrize("minutes", [10, 45, 120])
def test_capacity_never_exceeded_and_structure(days, minutes):
    res = plan_roadmap(inp(days=days, minutes=minutes))
    cap = int(minutes * 1.10)
    st = study_stages(res)
    assert len(st) == days == res.study_day_count
    for s in st:
        assert s.planned_minutes <= cap, (s.stage_no, s.planned_minutes, cap)
        assert all(t.minutes >= 1 for t in s.tasks)
    # son test son çalışma aşamasında, tam bir kez
    posts = [(s.stage_no, t) for s in st for t in s.tasks if t.tool == "assessment" and t.params.get("kind") == "post"]
    assert len(posts) == 1 and posts[0][0] == st[-1].stage_no
    # numaralar ardışık, tarihler artan
    assert [s.stage_no for s in res.stages] == list(range(1, len(res.stages) + 1))
    assert [s.date for s in st] == sorted(s.date for s in st)


def test_mock_stage_only_when_six_or_more_days():
    assert plan_roadmap(inp(days=6)).stages[4].kind == "mock"      # sondan bir önceki
    assert plan_roadmap(inp(days=9)).stages[7].kind == "mock"
    assert all(s.kind != "mock" for s in plan_roadmap(inp(days=5)).stages)
    assert plan_roadmap(inp(days=2)).stages[1].kind == "posttest"


def test_one_day_plan_has_learning_and_final_test():
    res = plan_roadmap(inp(days=1, minutes=60))
    (s,) = study_stages(res)
    assert any(t.tool == "assessment" for t in s.tasks) and any(t.tool in ("summary", "cards") for t in s.tasks)
    assert s.planned_minutes <= 66


def test_every_topic_learned_when_time_is_enough():
    res = plan_roadmap(inp(days=14, minutes=60))
    assert res.deferred_topics == [] and res.coverage >= 0.95
    learned = {t.topic_position for s in study_stages(res) for t in s.tasks if t.tool in ("summary", "qa", "cards", "quiz") and t.topic_position}
    assert learned == set(range(1, 7))


def test_insufficient_time_reports_coverage_and_recommendation():
    res = plan_roadmap(inp(days=3, minutes=20, n_topics=8, target=90))
    assert res.coverage < 1 and res.recommended_minutes > 20
    # kapasite yine aşılmaz
    assert all(s.planned_minutes <= 22 for s in study_stages(res))


def test_lowest_priority_topics_deferred_not_capacity_broken():
    ts = topics(12)
    ts[0].mastery = 0.0          # en öncelikli
    for t in ts[1:]:
        t.mastery = 0.95
    res = plan_roadmap(PlanInput(start=MON, exam=MON + timedelta(days=2), study_days=[1, 2, 3, 4, 5, 6, 7],
                                 daily_minutes=10, topics=ts))
    assert all(s.planned_minutes <= 11 for s in study_stages(res))
    assert 1 not in res.deferred_topics


def test_weekdays_only():
    res = plan_roadmap(inp(days=14, study_days=[1, 2, 3, 4, 5]))
    assert all(s.date.isoweekday() <= 5 for s in study_stages(res))
    assert len(study_stages(res)) == 10


def test_no_eligible_day_raises():
    with pytest.raises(PlanError):
        plan_roadmap(inp(days=3, study_days=[7]))   # pzt-çar aralığında pazar yok


def test_reviews_follow_learning_and_skip_final_stage():
    res = plan_roadmap(inp(days=12, minutes=60))
    st = study_stages(res)
    first_learn = {}
    for s in st:
        for t in s.tasks:
            if t.tool in ("summary", "qa", "cards", "quiz") and t.topic_position:
                first_learn.setdefault(t.topic_position, s.stage_no)
    reviews = [(s.stage_no, t.topic_position) for s in st for t in s.tasks if t.tool == "review" and t.topic_position]
    assert reviews, "tekrar görevi üretilmeli"
    for no, pos in reviews:
        assert no > first_learn[pos]
        assert no != st[-1].stage_no


def test_retention_stages_after_exam():
    res = plan_roadmap(inp(days=5, retention_days=[7, 30]))
    ret = [s for s in res.stages if s.kind == "retention"]
    assert [s.date for s in ret] == [MON + timedelta(days=5 + 7), MON + timedelta(days=5 + 30)]
    assert [s.tasks[0].params["offset_days"] for s in ret] == [7, 30]
    assert plan_roadmap(inp(days=5, retention_days=[])).stages[-1].kind != "retention"


def test_tool_preferences_respected():
    res = plan_roadmap(inp(days=10, tools=["cards", "audio"]))
    tools = {t.tool for s in study_stages(res) for t in s.tasks}
    assert not ({"summary", "qa"} & tools) and {"cards", "audio"} <= tools
    audio = [t for s in study_stages(res) for t in s.tasks if t.tool == "audio"]
    assert all(t.required for t in audio)          # özet yoksa dinleme zorunlu


def test_low_mastery_gets_more_time_than_high():
    low = plan_roadmap(inp(days=14, minutes=90, topics=topics(4, 0.0)))
    high = plan_roadmap(inp(days=14, minutes=90, topics=topics(4, 1.0)))
    f = lambda r: sum(t.minutes for s in study_stages(r) for t in s.tasks if t.tool in ("summary", "qa", "cards", "quiz") and t.topic_position)
    assert f(low) > f(high)


def test_first_stage_no_offset_for_replanning():
    res = plan_roadmap(inp(days=4, first_stage_no=5))
    assert res.stages[0].stage_no == 5


def test_validation():
    with pytest.raises(PlanError):
        plan_roadmap(inp(topics=[]))
    with pytest.raises(PlanError):
        plan_roadmap(inp(minutes=5))


# ------------------------------------------------------------------------------------------ yeniden dengeleme
def rb(no, status, kind="learn", cap=50, tasks=()):
    return RbStage(no, status, kind, cap, list(tasks))


def test_rebalance_moves_missed_to_next_open_with_room():
    s1 = rb(1, "missed", tasks=[RbTask("a", 20, "summary"), RbTask("b", 10, "review", required=False)])
    s2 = rb(2, "open", tasks=[RbTask("c", 20, "qa")])
    r = rebalance([s1, s2])
    assert ("a", 2) in r.moves and r.dropped.count("b") + sum(1 for m in r.moves if m[0] == "b") == 1


def test_rebalance_drops_reviews_first_when_full():
    s1 = rb(1, "missed", tasks=[RbTask("a", 30, "summary"), RbTask("r", 10, "review", required=False)])
    s2 = rb(2, "open", cap=50, tasks=[RbTask("x", 20, "qa"), RbTask("old", 10, "review", required=False)])
    r = rebalance([s1, s2])
    assert ("a", 2) in r.moves
    assert "r" in r.dropped and "old" in r.dropped    # zorunlu öğrenmeye yer açmak için tekrarlar düştü


def test_rebalance_overflow_flagged_when_nothing_droppable():
    s1 = rb(1, "missed", tasks=[RbTask("a", 30, "summary")])
    s2 = rb(2, "open", cap=40, tasks=[RbTask("x", 35, "qa")])
    r = rebalance([s1, s2])
    assert r.moves == [("a", 2)] and r.overflow == ["a"]


def test_rebalance_never_targets_final_or_retention_or_done():
    s1 = rb(1, "missed", tasks=[RbTask("a", 10, "summary")])
    r = rebalance([s1, rb(2, "done"), rb(3, "open", kind="posttest"), rb(4, "open", kind="retention")])
    assert r.moves == []
