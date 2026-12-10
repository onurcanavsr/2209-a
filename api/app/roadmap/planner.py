"""Öğrenme rotası planlayıcısı (SAF: veritabanı, ağ ve yapay zekâ çağrısı yapmaz; aynı girdi → aynı plan).

Girdi: kullanıcının seçtiği değişkenler (başlangıç/sınav tarihi, çalışma günleri, günlük dakika, hedef puan, seviye,
araç tercihleri, kalıcılık ölçüm günleri) + konular (ağırlık, ön testten ustalık, odak işareti).
Çıktı: kullanıcının seçtiği çalışma günü sayısı kadar aşama (+ sınav sonrası kalıcılık aşamaları); her aşamada sıralı
görevler. Aşama = bir çalışma günü = haritadaki bir ada.

Kurallar (tests/test_roadmap_core.py ile güvenceye alınır):
- Bir günün görevleri günlük kapasiteyi en çok %10 aşar (tek bir zorunlu blok kapasiteden büyükse o gün tek başına kalır).
- Her konu en az bir öğrenme bloğu alır; konu sırası belge sırasıdır (önkoşul sırası).
- Ön test (yapılmadıysa) ilk, son test son çalışma günündedir; kalıcılık testleri sınavdan sonraki seçilen günlerdedir.
- Toplam ihtiyaç kapasiteyi aşarsa süreler orantılı küçültülür, kapsama oranı ve önerilen günlük dakika raporlanır.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

TOOLS = ("summary", "qa", "cards", "review", "audio", "quiz", "read")
LEARN_ORDER = ("read", "summary", "audio", "qa", "cards", "quiz")     # bir konunun öğrenme bloğundaki sıra
BLOCK_MINUTES = {"read": 15, "summary": 10, "audio": 10, "qa": 10, "cards": 15, "quiz": 10}
LEVEL_K = {"easy": 0.85, "medium": 1.0, "hard": 1.2}
SUMMARY_LEVEL = {"easy": "short", "medium": "medium", "hard": "detailed"}
REVIEW_OFFSETS = (1, 3, 7, 14, 30)
REVIEW_MIN_PER_TOPIC = 5
ASSESS_MIN = {"pre": 15, "post": 20, "retention": 10}
MIN_BLOCK = 5
MIN_TOPIC_MIN = MIN_BLOCK
UNIT_MIN = 4
TOOL_PRIORITY = ("summary", "cards", "qa", "quiz", "read", "audio")   # süre azsa önce bunlar tutulur
OVERFLOW = 1.10


class PlanError(ValueError):
    pass


@dataclass
class Topic:
    position: int
    title: str
    weight: float = 0.0
    mastery: float = 0.5
    focus: bool = False
    learned: bool = False          # yeniden planlamada: öğrenme blokları zaten bitmiş


@dataclass
class PlanInput:
    start: date
    exam: date
    study_days: set[int]
    daily_minutes: int
    target: int = 70
    level: str = "medium"
    tools: list[str] = field(default_factory=lambda: ["summary", "qa", "cards", "quiz"])
    topics: list[Topic] = field(default_factory=list)
    pretest_done: bool = True
    posttest_done: bool = False
    retention_days: list[int] = field(default_factory=lambda: [7, 30])
    first_stage_no: int = 1
    include_retention: bool = True


@dataclass
class TaskSpec:
    tool: str
    minutes: int
    topic: int | None = None
    params: dict = field(default_factory=dict)
    goal: dict = field(default_factory=dict)
    required: bool = True


@dataclass
class StageSpec:
    no: int
    day: date
    kind: str
    tasks: list[TaskSpec] = field(default_factory=list)

    @property
    def minutes(self) -> int:
        return sum(t.minutes for t in self.tasks)

    @property
    def topics(self) -> list[int]:
        return sorted({t.topic for t in self.tasks if t.topic is not None})


@dataclass
class Plan:
    stages: list[StageSpec]
    coverage: float
    recommended_minutes: int
    study_day_count: int
    skipped_topics: list[int] = field(default_factory=list)   # süre yetmediği için kapsam dışı kalan konular


def available_days(start: date, exam: date, study_days: set[int]) -> list[date]:
    """start ≤ gün < sınav ve haftanın günü (ISO 1-7) seçilmiş olan günler."""
    if exam <= start:
        return []
    return [start + timedelta(i) for i in range((exam - start).days) if (start + timedelta(i)).isoweekday() in study_days]


def _norm_weights(topics: list[Topic]) -> dict[int, float]:
    total = sum(max(t.weight, 0.0) for t in topics)
    if total <= 0:
        return {t.position: 1.0 / len(topics) for t in topics}
    return {t.position: max(t.weight, 0.0) / total for t in topics}


def priority(t: Topic, w: float) -> float:
    return w * (1 - t.mastery) * (1.5 if t.focus else 1.0) + 0.05


def _learn_tools(tools: list[str]) -> list[str]:
    chosen = [x for x in LEARN_ORDER if x in tools]
    return chosen or ["summary", "qa"]


def _review_tool(tools: list[str]) -> str:
    return "review" if ("cards" in tools or "review" in tools) else ("quiz" if "quiz" in tools else "qa")


def topic_need(t: Topic, w: float, n_topics: int, tools: list[str], level: str, target: int) -> float:
    block = sum(BLOCK_MINUTES[x] for x in _learn_tools(tools))
    share = min(2.0, max(0.6, w * n_topics))
    focus = 1.25 if t.focus else 1.0
    return block * share * (1 - 0.6 * t.mastery) * LEVEL_K.get(level, 1.0) * (target / 70) * focus


def _units(t: Topic, minutes: float, tools: list[str], level: str, daily: int) -> list[TaskSpec]:
    """Bir konunun öğrenme bloğu: seçili araçlardan sıralı görevler, süre araçların varsayılan payına göre bölünür."""
    chosen = _learn_tools(tools)
    k = max(1, min(len(chosen), int(minutes // UNIT_MIN)))     # süre azsa daha az araç: her görev en az ~4 dk
    if k < len(chosen):
        keep = sorted(chosen, key=TOOL_PRIORITY.index)[:k]
        chosen = [x for x in chosen if x in keep]
    base = sum(BLOCK_MINUTES[x] for x in chosen)
    out = []
    for tool in chosen:
        m = max(3, min(daily, round(minutes * BLOCK_MINUTES[tool] / base)))
        out.append(TaskSpec(tool, m, t.position, *_params_goal(tool, m, level)))
    return out


def _params_goal(tool: str, minutes: int, level: str) -> tuple[dict, dict]:
    if tool == "summary":
        return {"level": SUMMARY_LEVEL.get(level, "medium")}, {"exists": True}
    if tool == "qa":
        return {}, {"questions": max(1, min(5, minutes // 5))}
    if tool == "cards":
        return {"count": 8}, {"cards": 5}
    if tool == "quiz":
        return {"count": 5, "difficulty": level}, {"attempts": 1}
    if tool in ("audio", "read"):
        return {}, {"self": True}
    return {}, {}


def _review_task(tool: str, topics: list[int], minutes: int, level: str) -> TaskSpec:
    if tool == "review":
        return TaskSpec("review", minutes, None, {"topics": topics}, {"reviews": max(5, 3 * len(topics))})
    p, g = _params_goal(tool, minutes, level)
    p = {**p, "topics": topics}
    return TaskSpec(tool, minutes, None, p, g)


def _assess(kind: str, offset: int = 0) -> TaskSpec:
    return TaskSpec("assessment", ASSESS_MIN[kind], None, {"kind": kind, "offset": offset}, {"completed": True})


def plan_roadmap(inp: PlanInput) -> Plan:
    if not inp.topics:
        raise PlanError("Konu listesi boş")
    if not 10 <= inp.daily_minutes <= 600:
        raise PlanError("Günlük süre 10-600 dakika olmalı")
    days = available_days(inp.start, inp.exam, inp.study_days)
    if not days:
        raise PlanError("Seçilen tarih aralığında çalışma günü yok")
    daily = inp.daily_minutes
    cap_limit = int(daily * OVERFLOW)
    n = len(days)
    stages = [StageSpec(inp.first_stage_no + i, d, "learn") for i, d in enumerate(days)]

    # --- sabit aşamalar
    if not inp.pretest_done:
        stages[0].kind = "pretest"
        stages[0].tasks.append(_assess("pre"))
    if not inp.posttest_done:
        last = stages[-1]
        if n >= 2 or inp.pretest_done:
            last.kind = "posttest"
        last.tasks.append(_assess("post"))     # son görev olarak sonra yeniden sıralanır
    mock_idx = n - 2 if n >= 6 else None
    if mock_idx is not None:
        stages[mock_idx].kind = "mock"

    # Öğrenme günleri: sabit (ön test hariç) olmayan ve sondaki karışık tekrar diliminden önceki günler
    free = [i for i, s in enumerate(stages) if s.kind == "learn"]
    if inp.pretest_done is False and stages[0].kind == "pretest":
        free = [0] + free                     # ön test günündeki kalan süre de öğrenmeye açılır
    mixed_tail = math.floor(len(free) * 0.2) if len(free) >= 5 else 0
    learn_idx = free[: len(free) - mixed_tail] if mixed_tail else free
    if not learn_idx:                          # 1 günlük rota gibi uç durumlar: son gün de öğrenmeye açılır
        learn_idx = [len(stages) - 1]
    for i in free[len(free) - mixed_tail:] if mixed_tail else []:
        stages[i].kind = "mixed"

    def room(i: int) -> int:
        return daily - stages[i].minutes

    # --- konu ihtiyaçları ve kapsama
    weights = _norm_weights(inp.topics)
    tools = inp.tools
    to_learn = [t for t in inp.topics if not t.learned]
    need = {t.position: topic_need(t, weights[t.position], len(inp.topics), tools, inp.level, inp.target) for t in to_learn}
    review_share = 0.2 if len(learn_idx) > 1 else 0.0
    learn_cap = sum(max(0, room(i)) for i in learn_idx) * (1 - review_share)
    total_need = sum(need.values())
    coverage = 1.0 if total_need <= 0 else min(1.0, learn_cap / total_need)
    recommended = daily
    if coverage < 1.0 and learn_cap > 0:
        recommended = min(600, int(math.ceil(daily * total_need / learn_cap / 5.0) * 5))
    skipped: list[int] = []
    if to_learn and learn_cap < MIN_BLOCK * len(to_learn):
        # Her konuya en küçük blok bile sığmıyor: öncelikli konuları tut, kalanı kapsam dışı bırak (dürüstçe raporlanır)
        k = max(1, int(learn_cap // MIN_BLOCK))
        ranked = sorted(to_learn, key=lambda x: priority(x, weights[x.position]), reverse=True)
        keep = {x.position for x in ranked[:k]}
        skipped = sorted(x.position for x in to_learn if x.position not in keep)
        to_learn = [x for x in to_learn if x.position in keep]
        coverage = min(coverage, sum(weights[x.position] for x in to_learn))
        need = {x.position: need[x.position] for x in to_learn}
        recommended = min(600, int(math.ceil(daily * MIN_BLOCK * len(inp.topics) / max(learn_cap, 1.0) / 5.0) * 5))

    # --- öğrenme bloklarını günlere dök (belge sırasıyla)
    learned_on: dict[int, int] = {t.position: -1 for t in inp.topics if t.learned}   # -1: zaten öğrenildi
    li = 0
    day_learn_cap = {i: max(0, int(room(i) * (1 - review_share))) if i != learn_idx[0] else max(0, room(i))
                     for i in learn_idx}
    used = {i: 0 for i in learn_idx}
    kept_need = sum(need.values())
    extra = max(0.0, learn_cap - MIN_BLOCK * len(to_learn))
    for t in sorted(to_learn, key=lambda x: x.position):
        # İhtiyaç kapasiteye sığıyorsa olduğu gibi; sığmıyorsa herkese en küçük blok + kalan kapasite ihtiyaçla orantılı
        minutes = need[t.position] if kept_need <= learn_cap else MIN_BLOCK + extra * need[t.position] / kept_need
        for u in _units(t, minutes, tools, inp.level, daily):
            placed = False
            while li < len(learn_idx):
                i = learn_idx[li]
                if used[i] + u.minutes <= day_learn_cap[i] or (used[i] == 0 and stages[i].minutes == 0):
                    stages[i].tasks.append(u)
                    used[i] += u.minutes
                    learned_on[t.position] = i
                    placed = True
                    break
                li += 1
            if not placed:
                # Hiçbir öğrenme gününde yer yok: konunun hiç bloğu yoksa en küçük bloğu en boş güne koy; aksi halde bırak
                if learned_on.get(t.position) is None:
                    i = max(learn_idx, key=room)
                    mini = TaskSpec(u.tool, min(u.minutes, MIN_BLOCK), u.topic, u.params, u.goal)
                    nothing_learned = not any(x.topic is not None for st in stages for x in st.tasks)
                    if stages[i].minutes + mini.minutes <= cap_limit or nothing_learned:
                        stages[i].tasks.append(mini)
                        learned_on[t.position] = i
                    else:                       # en küçük blok bile sığmıyor: konu kapsam dışı kalır (raporlanır)
                        skipped.append(t.position)
                        coverage = min(coverage, max(0.0, sum(weights[x.position] for x in inp.topics
                                                              if x.position not in skipped)))
                li = len(learn_idx)

    # Her konu en az bir blok: (yukarıdaki döngü garanti eder; yine de denetle)
    for t in to_learn:
        if learned_on.get(t.position) is None and t.position not in skipped:
            i = learn_idx[-1]
            u = _units(t, MIN_TOPIC_MIN, ["summary"], inp.level, daily)[0]
            stages[i].tasks.append(u)
            learned_on[t.position] = i

    # --- aralıklı tekrar yerleşimi
    rtool = _review_tool(tools)
    review_scale = max(0.25, min(1.0, n / 30))
    reviews: dict[int, list[int]] = {}
    last_idx = len(stages) - 1
    for pos, li_ in learned_on.items():
        base_day = stages[li_].day if li_ >= 0 else inp.start - timedelta(1)
        targets = sorted({max(1, round(o * review_scale)) for o in REVIEW_OFFSETS})
        for off in targets:
            due = base_day + timedelta(off)
            j = next((k for k, s in enumerate(stages) if s.day >= due), None)
            if j is None or (li_ >= 0 and j <= li_):
                continue
            reviews.setdefault(j, [])
            if pos not in reviews[j]:
                reviews[j].append(pos)
    # karışık / deneme günlerinde tüm konular tekrar edilir
    weakest = [t.position for t in sorted(inp.topics, key=lambda t: priority(t, weights[t.position]), reverse=True)]
    for i, s in enumerate(stages):
        if s.kind in ("mixed", "mock"):
            reviews[i] = sorted(set(reviews.get(i, [])) | set(learned_on))
    for i, poss in sorted(reviews.items()):
        poss = sorted(set(poss))
        r = room(i)
        if r < REVIEW_MIN_PER_TOPIC and stages[i].tasks:
            continue
        m = max(REVIEW_MIN_PER_TOPIC, min(max(r, REVIEW_MIN_PER_TOPIC), REVIEW_MIN_PER_TOPIC * len(poss), 30))
        stages[i].tasks.append(_review_task(rtool, poss, m, inp.level))

    # deneme günü: zayıf konulara test
    if mock_idx is not None:
        s = stages[mock_idx]
        r = room(mock_idx)
        if r >= 10:
            p, g = _params_goal("quiz", 10, inp.level)
            s.tasks.append(TaskSpec("quiz", min(20, r), None, {**p, "count": 10, "topics": weakest[:3]}, g))
    # karışık günlerde boş yer kalırsa en zayıf konulara soru-cevap
    for i, s in enumerate(stages):
        if s.kind == "mixed" and room(i) >= 10 and "qa" in tools:
            s.tasks.append(TaskSpec("qa", min(15, room(i)), weakest[i % len(weakest)], {}, {"questions": 2}, required=False))

    # boş kalan gün olmasın
    for i, s in enumerate(stages):
        if not s.tasks:
            learned_so_far = sorted(p for p, k in learned_on.items() if k < i)
            if learned_so_far:
                s.tasks.append(_review_task(rtool, learned_so_far, min(daily, 15), inp.level))
                s.kind = "review"
            else:
                s.tasks.append(TaskSpec("read", min(daily, 15), inp.topics[0].position, {}, {"self": True}))

    # tür düzeltmesi ve sıralama: değerlendirme ön testte başa, son testte sona
    for s in stages:
        if s.kind == "learn" and not any(t.tool in LEARN_ORDER and t.topic is not None for t in s.tasks):
            s.kind = "review"
        pre = [t for t in s.tasks if t.tool == "assessment" and t.params.get("kind") == "pre"]
        post = [t for t in s.tasks if t.tool == "assessment" and t.params.get("kind") == "post"]
        mid = [t for t in s.tasks if t.tool != "assessment"]
        s.tasks = pre + mid + post

    # kalıcılık aşamaları (sınavdan sonra; çalışma günü seçiminden bağımsız)
    if inp.include_retention:
        no = stages[-1].no
        for off in sorted({d for d in inp.retention_days if 7 <= d <= 30})[:2]:
            no += 1
            stages.append(StageSpec(no, inp.exam + timedelta(off), "retention", [_assess("retention", off)]))

    return Plan(stages=stages, coverage=round(coverage, 3), recommended_minutes=recommended, study_day_count=n,
                skipped_topics=sorted(set(skipped)))


# ---------------------------------------------------------------------------------------------------------
# Yeniden dengeleme: geçmiş günlerde yapılmamış görevleri ileriye kaydırır (saf fonksiyon)
@dataclass
class Move:
    task_id: str
    to_stage_no: int
    from_stage_no: int


def rebalance(stages: list[dict], today: date, daily_minutes: int) -> tuple[list[int], list[Move]]:
    """stages: [{"stage_no", "scheduled_date": date, "kind", "status", "tasks": [{"id","tool","minutes","status",
    "required","params"}]}]. Dönüş: (missed olarak işaretlenecek aşama no'ları, taşınacak görevler).

    - Bugünden önceki 'open' aşamalar 'missed' olur.
    - Yapılmamış zorunlu öğrenme görevleri bugünden itibaren ilk boş yeri olan aşamaya (son test ve kalıcılık hariç)
      taşınır; yer yoksa son test gününden önceki aşamaya eklenir (kaybolmaz ama günü aşabilir).
    - Kaçırılan tekrar görevleri taşınmaz (SM-2 kart vadeleri zaten ileri kayar); ön test bugüne taşınır.
    - Son test ve kalıcılık testleri taşınmaz (tarihleri ölçüm tasarımının parçasıdır).
    """
    cap = int(daily_minutes * OVERFLOW)
    future = [s for s in sorted(stages, key=lambda s: s["stage_no"])
              if s["scheduled_date"] >= today and s["kind"] not in ("posttest", "retention") and s["status"] == "open"]
    load = {s["stage_no"]: sum(t["minutes"] for t in s["tasks"] if t["status"] == "todo") for s in future}
    missed, moves = [], []
    for s in sorted(stages, key=lambda s: s["stage_no"]):
        if s["scheduled_date"] >= today or s["status"] != "open":
            continue
        todo = [t for t in s["tasks"] if t["status"] == "todo"]
        if not todo:
            continue
        missed.append(s["stage_no"])
        for t in todo:
            if not t.get("required", True) or t["tool"] == "review":
                continue
            if t["tool"] == "assessment" and (t.get("params") or {}).get("kind") != "pre":
                continue
            target = next((f for f in future if load[f["stage_no"]] + t["minutes"] <= cap), None)
            if target is None and future:
                target = future[-1]
            if target is None:
                continue
            load[target["stage_no"]] += t["minutes"]
            moves.append(Move(t["id"], target["stage_no"], s["stage_no"]))
    return missed, moves
