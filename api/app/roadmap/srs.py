"""Aralıklı tekrar (SM-2 uyarlaması). Saf fonksiyon: veritabanı, ağ ve saat çağrısı yapmaz (şimdiki zaman dışarıdan verilir)."""
from datetime import datetime, timedelta

# Arayüz düğmeleri → SM-2 notu (0-5)
GRADES = {"tekrar": 1, "zor": 3, "iyi": 4, "kolay": 5}
MIN_EASE = 1.3


def schedule(ease: float, interval: int, reps: int, grade: int, now: datetime,
             exam_at: datetime | None = None) -> tuple[float, int, int, datetime]:
    """Yeni (ease, interval_gün, tekrar_sayısı, vade) döndürür.

    İkinci aralık klasik SM-2'deki 6 gün yerine 3 gündür: kısa sınav sürelerinde (5-10 gün) tekrarın sınavdan önce
    yapılabilmesi için. Vade sınav tarihini aşıyorsa sınavdan önceki son güne çekilir."""
    if not 0 <= grade <= 5:
        raise ValueError("not 0-5 arasında olmalı")
    if grade < 3:                       # unutuldu: başa dön
        reps, interval = 0, 1
    else:
        reps += 1
        interval = 1 if reps == 1 else 3 if reps == 2 else max(1, round(interval * ease))
    ease = max(MIN_EASE, ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    due = now + timedelta(days=interval)
    if exam_at is not None:
        last = exam_at - timedelta(days=1)       # sınavdan önce en az bir tekrar
        if now < last < due:
            due = last
            interval = max(1, (due - now).days)
    return round(ease, 2), interval, reps, due
