"""Belgeden konu listesi çıkarma: istem, doğrulama ve yapay zekâ başarısız olursa sayfa tabanlı yedek bölme."""
from __future__ import annotations

import json
import re

from ..qa import _wrap
from ..quiz import QuizParseError, _extract_json, select_source

MIN_TOPICS, MAX_TOPICS = 3, 12

SYSTEM = {
    "tr": ("Sen, ders notlarını sınava hazırlık için konulara ayıran bir eğitim asistanısın. Yalnızca verilen belge "
           "metnine dayan; uydurma konu ekleme. Yanıtını yalnızca istenen JSON biçiminde ver."),
    "en": ("You are an educational assistant that splits study material into topics for exam preparation. Rely only on the "
           "given document text; do not invent topics. Reply only in the requested JSON format."),
}


def build_prompt(title: str, text: str, page_count: int | None, lang: str = "tr") -> str:
    schema = ('{"konular": [{"baslik": "...", "ozet": "tek cümle", "sayfa_bas": 1, "sayfa_son": 3, "onkosul": []}]}')
    pages = f" ({page_count})" if page_count else ""
    if lang == "en":
        return (f"Document title: {title}\nPages{pages}\nList {MIN_TOPICS}-{MAX_TOPICS} main topics in teaching order. "
                f"'onkosul' holds 1-based indexes of earlier topics this one depends on. If page numbers are unknown use null.\n"
                f"Format: {schema}\n{_wrap(select_source(text))}")
    return (f"Belge başlığı: {title}\nSayfa sayısı{pages}\nÖğretim sırasıyla {MIN_TOPICS}-{MAX_TOPICS} ana konu yaz. "
            f"'onkosul' bu konunun dayandığı önceki konuların 1'den başlayan sıra numaralarıdır. "
            f"Sayfa numarası bilinmiyorsa null yaz.\nBiçim: {schema}\n{_wrap(select_source(text))}")


def _int(v, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def parse_topics(raw: str, page_count: int | None = None) -> list[dict]:
    data = _extract_json(raw)
    items = data.get("konular")
    if not isinstance(items, list):
        raise QuizParseError("'konular' listesi yok")
    out: list[dict] = []
    seen: set[str] = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        title = it.get("baslik")
        if not isinstance(title, str) or not 2 <= len(title.strip()) <= 120:
            continue
        key = re.sub(r"\W+", "", title.lower())
        if key in seen:
            continue
        seen.add(key)
        summ = it.get("ozet") if isinstance(it.get("ozet"), str) else ""
        hi = page_count or 10_000
        a, b = _int(it.get("sayfa_bas"), 1, hi), _int(it.get("sayfa_son"), 1, hi)
        if a is not None and b is not None and b < a:
            a = b = None
        pos = len(out) + 1
        pre = [p for p in (it.get("onkosul") or []) if isinstance(p, int) and not isinstance(p, bool) and 1 <= p < pos]
        out.append({"position": pos, "title": title.strip(), "summary": summ.strip()[:400],
                    "page_from": a, "page_to": b, "prereq": sorted(set(pre))})
        if len(out) == MAX_TOPICS:
            break
    if len(out) < 1:
        raise QuizParseError("Geçerli konu üretilemedi")
    return with_weights(out)


def with_weights(topics: list[dict]) -> list[dict]:
    """Ağırlık = sayfa payı; sayfa bilgisi eksikse eşit pay."""
    spans = [((t["page_to"] - t["page_from"] + 1) if t.get("page_from") and t.get("page_to") else None) for t in topics]
    known = [s for s in spans if s]
    avg = (sum(known) / len(known)) if known else 1
    raw = [s if s else avg for s in spans]
    tot = sum(raw) or 1
    for t, r in zip(topics, raw):
        t["weight"] = round(r / tot, 4)
    return topics


def heuristic_topics(title: str, page_count: int | None, lang: str = "tr") -> list[dict]:
    """Yapay zekâ çıktısı alınamazsa: belgeyi sayfa aralıklarına böler (başlıklar genel, kullanıcı düzenleyebilir)."""
    pc = page_count or 0
    k = 6 if pc == 0 else max(MIN_TOPICS, min(8, round(pc / 4)))
    label = "Part" if lang == "en" else "Bölüm"
    out = []
    for i in range(k):
        a = b = None
        if pc:
            a = i * pc // k + 1
            b = (i + 1) * pc // k
            if b < a:
                b = a
        pages = f" (p. {a}-{b})" if (a and lang == "en") else f" (s. {a}-{b})" if a else ""
        out.append({"position": i + 1, "title": f"{label} {i + 1}{pages}", "summary": "",
                    "page_from": a, "page_to": b, "prereq": [i] if i else []})
    return with_weights(out)


def dumps(topics: list[dict]) -> str:
    return json.dumps(topics, ensure_ascii=False)
