"""Öğrenme kazanımı ve uyum metrikleri (saf). TÜBİTAK raporundaki tanımlarla birebir aynıdır."""
from __future__ import annotations


def pct(score: int | None, total: int | None) -> float | None:
    if score is None or not total:
        return None
    return round(100.0 * score / total, 1)


def raw_gain(pre: float | None, post: float | None) -> float | None:
    return None if pre is None or post is None else round(post - pre, 1)


def normalized_gain(pre: float | None, post: float | None) -> float | None:
    """Hake normalize kazanımı: (son - ön) / (100 - ön). Ön test %100 ise tanımsız (None)."""
    if pre is None or post is None or pre >= 100:
        return None
    return round((post - pre) / (100 - pre), 3)


def retention_ratio(post: float | None, delayed: float | None) -> float | None:
    """Kalıcılık oranı: kalıcılık testi / son test."""
    if post is None or delayed is None or post <= 0:
        return None
    return round(delayed / post, 3)


def adherence(done_required: int, due_required: int) -> float | None:
    """Plana uyum: tamamlanan zorunlu görev / vadesi gelmiş zorunlu görev."""
    return None if due_required <= 0 else round(done_required / due_required, 3)


def topic_scores(questions: list[dict], answers: list[int | None]) -> dict[str, dict[str, int]]:
    """{konu_no: {correct, total}}; konu etiketi olmayan sorular sayılmaz."""
    out: dict[str, dict[str, int]] = {}
    for q, a in zip(questions, answers):
        k = q.get("topic")
        if not isinstance(k, int):
            continue
        d = out.setdefault(str(k), {"correct": 0, "total": 0})
        d["total"] += 1
        d["correct"] += 1 if a == q.get("answer") else 0
    return out


def smoothed_mastery(correct: int, total: int) -> float:
    """Az sorulu konularda uçlara kaçmamak için Laplace düzeltmeli ustalık (0-1)."""
    return round((correct + 0.5) / (total + 1), 3)
