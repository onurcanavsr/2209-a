"""SM-2 çekirdeği ve ölçüm yardımcıları."""
from datetime import datetime, timedelta

import pytest

from app.roadmap import metrics, srs

NOW = datetime(2026, 12, 9, 12, 0)


def test_first_reviews_use_short_intervals():
    e, i, r, due = srs.schedule(2.5, 0, 0, 4, NOW)
    assert (i, r) == (1, 1) and due == NOW + timedelta(days=1)
    e, i, r, due = srs.schedule(e, i, r, 4, NOW)
    assert (i, r) == (3, 2)                      # klasik 6 yerine 3 gün
    e, i, r, due = srs.schedule(e, i, r, 4, NOW)
    assert r == 3 and i == round(3 * 2.5)


def test_lapse_resets_and_lowers_ease():
    e, i, r, due = srs.schedule(2.5, 10, 5, 1, NOW)
    assert (i, r) == (1, 0) and e < 2.5


def test_ease_floor_and_easy_raises():
    assert srs.schedule(1.3, 5, 3, 3, NOW)[0] >= 1.3
    assert srs.schedule(2.5, 5, 3, 5, NOW)[0] > 2.5


def test_due_compressed_before_exam():
    exam = NOW + timedelta(days=5)
    _, i, _, due = srs.schedule(2.5, 10, 5, 5, NOW, exam)     # normalde ~25 gün
    assert due == exam - timedelta(days=1) and i == 4


def test_no_compression_when_exam_already_close_or_past():
    exam = NOW + timedelta(hours=10)
    _, _, _, due = srs.schedule(2.5, 0, 0, 4, NOW, exam)
    assert due == NOW + timedelta(days=1)


def test_bad_grade():
    with pytest.raises(ValueError):
        srs.schedule(2.5, 0, 0, 6, NOW)


def test_metrics():
    assert metrics.pct(12, 15) == 80.0 and metrics.pct(None, 10) is None and metrics.pct(1, 0) is None
    assert metrics.hake_g(40, 70) == 0.5 and metrics.hake_g(100, 100) is None
    assert metrics.retention_ratio(60, 80) == 0.75
    assert metrics.adherence(3, 4) == 0.75 and metrics.adherence(0, 0) is None


def test_topic_scores_and_mastery():
    qs = [{"answer": 1, "topic": 1}, {"answer": 0, "topic": 1}, {"answer": 2, "topic": 2}, {"answer": 0}]
    sc = metrics.topic_scores(qs, [1, 3, None, 0])
    assert sc == {"1": {"correct": 1, "total": 2}, "2": {"correct": 0, "total": 1}}
    assert metrics.mastery_from(0, 0, 0.5) == 0.5 and metrics.mastery_from(3, 3) == 0.875
    assert 0.5 < metrics.mastery_after(0.5, 3, 3) < 0.875
