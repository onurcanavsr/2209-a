"""Aralıklı tekrar (SM-2 uyarlaması). Saf fonksiyonlar: veritabanı yok.

Klasik SM-2'den farkı: ikinci aralık 6 gün yerine 3 gün (kısa sınav sürelerinde tekrarın sınavdan önce
tamamlanabilmesi için) ve sınav tarihi verilirse tekrar, sınavdan önceki son güne çekilir."""
from datetime import datetime, timedelta

GRADES = {"tekrar": 1, "zor": 3, "iyi": 4, "kolay": 5}
MIN_EASE = 1.3


def schedule(ease: float, interval: int, reps: int, grade: int, now: datetime,
             exam_at: datetime | None = None) -> tuple[float, int, int, datetime]:
    """(yeni ease, yeni aralık gün, yeni tekrar sayısı, yeni vade). grade: 0-5 (<3 = hatırlanamadı)."""
    if not 0 <= grade <= 5:
        raise ValueError("grade 0-5 olmalı")
    if grade < 3:
        reps, interval = 0, 1
    else:
        reps += 1
        interval = 1 if reps == 1 else 3 if reps == 2 else max(1, round(interval * ease))
    ease = max(MIN_EASE, ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    due = now + timedelta(days=interval)
    if exam_at is not None:
        before_exam = exam_at - timedelta(days=1)
        if now < before_exam < due:           # sınavdan önce en az bir tekrar daha
            due = before_exam
    return round(ease, 2), interval, reps, due
