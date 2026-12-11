"""Ölçüm yardımcıları (saf): puan yüzdesi, normalize kazanım (Hake g), kalıcılık, uyum, konu bazlı puan ve ustalık."""
from collections import defaultdict


def pct(score: int | float | None, total: int | float | None) -> float | None:
    if score is None or not total:
        return None
    return round(100.0 * score / total, 1)


def hake_g(pre_pct: float | None, post_pct: float | None) -> float | None:
    """Normalize kazanım: (son - ön) / (100 - ön). Ön test %100 ise tanımsızdır."""
    if pre_pct is None or post_pct is None or pre_pct >= 100:
        return None
    return round((post_pct - pre_pct) / (100.0 - pre_pct), 3)


def retention_ratio(ret_pct: float | None, post_pct: float | None) -> float | None:
    """Kalıcılık oranı = kalıcılık testi / son test (her ikisi yüzde)."""
    if ret_pct is None or not post_pct:
        return None
    return round(ret_pct / post_pct, 3)


def adherence(done_required: int, total_required: int) -> float | None:
    """Plana uyum: tamamlanan zorunlu görev / planlanan zorunlu görev."""
    if not total_required:
        return None
    return round(done_required / total_required, 3)


def topic_scores(questions: list[dict], answers: list[int | None]) -> dict[str, dict]:
    """{'3': {'correct': 2, 'total': 3}} – yalnızca konu etiketi (topic) olan sorular sayılır."""
    acc: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for q, a in zip(questions, answers):
        k = q.get("topic")
        if not isinstance(k, int) or isinstance(k, bool):
            continue
        acc[k][1] += 1
        acc[k][0] += int(a is not None and a == q.get("answer"))
    return {str(k): {"correct": c, "total": t} for k, (c, t) in sorted(acc.items())}


def mastery_from(correct: int, total: int, prior: float = 0.5) -> float:
    """Küçük örneklemde aşırı uca gitmeyen ustalık (0-1): (doğru + 0,5) / (toplam + 1). Soru yoksa önceki değer."""
    if total <= 0:
        return round(prior, 3)
    return round((correct + 0.5) / (total + 1), 3)


def mastery_after(prior: float, correct: int, total: int, weight: float = 0.5) -> float:
    """Sonraki ölçümde ustalığı eski değerle harmanlar (weight: yeni ölçümün payı)."""
    if total <= 0:
        return round(prior, 3)
    return round((1 - weight) * prior + weight * mastery_from(correct, total), 3)
