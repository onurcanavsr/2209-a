"""Öğrenme rotası planlayıcısı: SAF fonksiyonlar (veritabanı, ağ ve yapay zekâ çağrısı yok; aynı girdi → aynı plan).

plan_roadmap(girdi) -> PlanResult   : aşamalar (çalışma günleri) ve her aşamadaki görevler
rebalance(...)      -> RebalanceResult : kaçırılan görevleri sonraki günlerin boş kapasitesine kaydırır

Kurallar (birim testlerle güvence altındadır):
- Bir gün, günlük süreyi en çok %10 aşar (OVERSHOOT); sığmayan en düşük öncelikli konular `deferred_topics` olur.
- Son aşamada son test vardır; |G| >= 6 ise sondan bir önceki aşama genel tekrar + deneme (mock) olur.
- Her konu, yer varsa en az bir öğrenme bloğu alır; kapsama oranı (coverage) dürüstçe raporlanır.
- Tekrarlar d+1, d+3, d+7, d+14 (aralıklar |G|/30 ile ölçeklenir) hedeflenir, sınav öncesine sıkıştırılır.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from math import ceil

OVERSHOOT = 1.10          # bir günün kapasitesi: günlük süre × 1,10
REVIEW_SHARE = 0.25       # öğrenme günlerinde tekrara ayrılan pay
MIN_TASK = 5              # dakika; bundan kısa görev üretilmez
REVIEW_MIN = 5            # konu tekrarı görevinin süresi
MAX_DAYS = 180
LEVEL_K = {"easy": 0.8, "medium": 1.0, "hard": 1.25}
SUMMARY_LEVEL = {"easy": "short", "medium": "medium", "hard": "detailed"}
FOCUS_BOOST = 1.5
BASE_REVIEW_OFFSETS = (1, 3, 7, 14)

BLOCK_ORDER = ("summary", "audio", "qa", "cards", "quiz")        # bir konu bloğunda görev sırası
KEEP_ORDER = ("summary", "audio", "cards", "qa", "quiz")         # süre azsa hangi araçlar korunur
TOOL_WEIGHT = {"summary": 0.30, "audio": 0.30, "qa": 0.25, "cards": 0.25, "quiz": 0.20}
VALID_TOOLS = tuple(TOOL_WEIGHT)


class PlanError(ValueError):
    """Girdi planlanamıyor (ör. seçilen günlerden hiçbiri tarih aralığına düşmüyor)."""


@dataclass
class Topic:
    position: int                 # 1'den başlar, belge sırası (önkoşul sırası)
    title: str
    weight: float = 0.0           # belgedeki pay (0-1)
    mastery: float = 0.5          # 0-1
    focus: bool = False
    page_from: int | None = None
    page_to: int | None = None


@dataclass
class PlanInput:
    start: date
    exam: date
    study_days: list[int]         # ISO: 1=Pzt … 7=Paz
    daily_minutes: int
    topics: list[Topic]
    target: int = 70
    level: str = "medium"
    tools: list[str] = field(default_factory=lambda: ["summary", "qa", "cards", "quiz"])
    retention_days: list[int] = field(default_factory=lambda: [7, 30])
    assess_questions: int = 15
    first_stage_no: int = 1


@dataclass
class Task:
    position: int
    tool: str
    minutes: int
    topic_position: int | None = None
    params: dict = field(default_factory=dict)
    goal: dict = field(default_factory=dict)
    required: bool = True


@dataclass
class Stage:
    stage_no: int
    date: date
    kind: str
    tasks: list[Task] = field(default_factory=list)

    @property
    def planned_minutes(self) -> int:
        return sum(t.minutes for t in self.tasks)

    @property
    def topic_positions(self) -> list[int]:
        return sorted({t.topic_position for t in self.tasks if t.topic_position is not None})


@dataclass
class PlanResult:
    stages: list[Stage]
    coverage: float                       # 0-1: planlanan öğrenme süresi / gereken öğrenme süresi
    needed_minutes: int                   # tüm konuları tam kapsamak için gereken toplam öğrenme dakikası
    recommended_minutes: int              # kapsama %100 olsun diye önerilen günlük dakika
    deferred_topics: list[int]            # hiç yer bulamayan (en düşük öncelikli) konular
    study_day_count: int


# ------------------------------------------------------------------------------------------------ yardımcılar
def eligible_days(start: date, exam: date, study_days: list[int]) -> list[date]:
    """start <= gün < exam ve haftanın günü seçilmiş olanlar."""
    wanted = set(study_days)
    out, d = [], start
    while d < exam and len(out) < MAX_DAYS:
        if d.isoweekday() in wanted:
            out.append(d)
        d += timedelta(days=1)
    return out


def priority(t: Topic) -> float:
    """p_t = w_t · (1 − m_t) · (odak ? 1,5 : 1) + 0,05"""
    return t.weight * (1 - t.mastery) * (FOCUS_BOOST if t.focus else 1.0) + 0.05


def needed_minutes(t: Topic, level: str, target: int) -> float:
    """R_t = taban · (1 − 0,6·m_t) · seviye · (S/70). Taban belgedeki paya göre 12-45 dk."""
    base = min(45.0, max(12.0, 12.0 + 60.0 * t.weight))
    return base * (1 - 0.6 * t.mastery) * LEVEL_K.get(level, 1.0) * (target / 70.0)


def assess_minutes(questions: int, cap: int) -> int:
    return max(1, min(cap, max(MIN_TASK, round(questions * 0.75))))


def _tools(tools: list[str]) -> list[str]:
    chosen = [t for t in KEEP_ORDER if t in set(tools)]
    return chosen or ["summary", "qa", "cards", "quiz"]


def _block(topic: Topic, budget: float, inp: PlanInput) -> list[Task]:
    """Bir konunun öğrenme bloğu: özet/dinleme → soru-cevap → kart → mini test (seçili araçlardan)."""
    chosen = _tools(inp.tools)
    k = max(1, min(len(chosen), int(budget // MIN_TASK)))
    kept = chosen[:k]                                    # KEEP_ORDER sırasıyla en önemliler
    ordered = [t for t in BLOCK_ORDER if t in kept]
    wsum = sum(TOOL_WEIGHT[t] for t in ordered)
    pages = {}
    if topic.page_from and topic.page_to:
        pages = {"page_from": topic.page_from, "page_to": topic.page_to}
    tasks: list[Task] = []
    for tool in ordered:
        m = max(MIN_TASK, round(budget * TOOL_WEIGHT[tool] / wsum))
        params: dict = dict(pages)
        goal: dict = {}
        required = True
        if tool == "summary":
            params["level"] = SUMMARY_LEVEL.get(inp.level, "medium")
        elif tool == "audio":
            required = "summary" not in kept         # özetle birlikte seçildiyse dinleme isteğe bağlı
        elif tool == "qa":
            goal = {"questions": 2}
        elif tool == "cards":
            n = max(3, min(15, round(m * 0.8)))
            params["count"] = n
            goal = {"cards": max(3, n // 2)}
        elif tool == "quiz":
            params.update({"count": max(3, min(10, round(m * 0.6))), "difficulty": inp.level})
            goal = {"attempts": 1}
        tasks.append(Task(0, tool, m, topic.position, params, goal, required))
    return tasks


def _layout(n: int) -> list[str]:
    """n çalışma günü için aşama türleri."""
    if n == 1:
        return ["learn"]
    kinds = ["learn"] * n
    kinds[-1] = "posttest"
    mixed = min(max(1, int(0.2 * n + 0.5)), n - 2) if n >= 3 else 0
    for i in range(mixed):
        kinds[n - 2 - i] = "mixed"
    if n >= 6:
        kinds[n - 2] = "mock"
    return kinds


# ------------------------------------------------------------------------------------------------ planlayıcı
def plan_roadmap(inp: PlanInput) -> PlanResult:
    if not inp.topics:
        raise PlanError("Plan için en az bir konu gerekir")
    if not 10 <= inp.daily_minutes <= 600:
        raise PlanError("Günlük süre 10-600 dakika olmalı")
    days = eligible_days(inp.start, inp.exam, inp.study_days)
    if not days:
        raise PlanError("Seçilen çalışma günlerinden hiçbiri tarih aralığına düşmüyor")

    n = len(days)
    cap = int(inp.daily_minutes * OVERSHOOT)
    kinds = _layout(n)
    stages = [Stage(inp.first_stage_no + i, d, k) for i, (d, k) in enumerate(zip(days, kinds))]
    used = [0] * n
    topics = sorted(inp.topics, key=lambda t: t.position)
    pr = {t.position: priority(t) for t in topics}

    # -- son test (her zaman son aşamada)
    a_min = assess_minutes(inp.assess_questions, cap)
    last = n - 1

    # -- öğrenme günleri ve kapasiteleri
    learn_idx = [i for i, k in enumerate(kinds) if k == "learn"]
    limit = {}
    for j, i in enumerate(learn_idx):
        lim = cap if j == 0 else int(cap * (1 - REVIEW_SHARE))
        if n == 1:
            lim = max(0, cap - a_min)
        limit[i] = lim

    need = {t.position: needed_minutes(t, inp.level, inp.target) for t in topics}
    total_need = sum(need.values())
    total_cap = sum(limit.values())
    f = min(1.0, 0.97 * total_cap / total_need) if total_need > 0 else 1.0

    # -- öğrenme bloklarını belge sırasıyla yerleştir
    placed_by_topic: dict[int, list[tuple[int, Task]]] = {t.position: [] for t in topics}
    unplaced: list[tuple[int, Task]] = []
    ptr = 0
    for t in topics:
        for task in _block(t, need[t.position] * f, inp):
            while ptr < len(learn_idx) and limit[learn_idx[ptr]] - used[learn_idx[ptr]] < MIN_TASK:
                ptr += 1
            slot = None
            for q in range(ptr, len(learn_idx)):
                i = learn_idx[q]
                if used[i] + task.minutes <= limit[i]:
                    slot = i
                    break
            if slot is None:
                unplaced.append((t.position, task))
                continue
            stages[slot].tasks.append(task)
            used[slot] += task.minutes
            placed_by_topic[t.position].append((slot, task))
    # boşlukları doldur: sığmayanlar için kalan boşluğa kısaltılmış görev (konu başına en az bir blok)
    for pos, task in sorted(unplaced, key=lambda x: (bool(placed_by_topic[x[0]]), -pr[x[0]])):
        for i in learn_idx:
            free = limit[i] - used[i]
            if free >= MIN_TASK:
                task.minutes = min(task.minutes, free)
                if task.tool == "cards":
                    task.params["count"] = max(3, min(task.params.get("count", 8), round(task.minutes * 0.8)))
                    task.goal = {"cards": max(3, task.params["count"] // 2)}
                stages[i].tasks.append(task)
                used[i] += task.minutes
                placed_by_topic[pos].append((i, task))
                break
    deferred = [p for p, v in placed_by_topic.items() if not v]
    placed_minutes = sum(t.minutes for v in placed_by_topic.values() for _, t in v)
    coverage = round(min(1.0, placed_minutes / total_need), 3) if total_need > 0 else 1.0

    weak = [t.position for t in sorted(topics, key=lambda t: -pr[t.position]) if t.position not in deferred]
    # -- karışık / deneme aşamaları
    for i, k in enumerate(kinds):
        if k not in ("mixed", "mock"):
            continue
        quiz_m = max(MIN_TASK, int(cap * (0.5 if k == "mock" else 0.4)))
        rev_m = max(MIN_TASK, int(cap * 0.3))
        if quiz_m + rev_m > cap:
            quiz_m, rev_m = max(1, cap - MIN_TASK), MIN_TASK if cap > MIN_TASK else 1
        top = weak[:max(1, min(5, len(weak)))]
        quiz = Task(0, "quiz", quiz_m, None,
                    {"count": 10 if k == "mock" else 6, "difficulty": inp.level, "topics": top, "mock": k == "mock"},
                    {"attempts": 1})
        rev = Task(0, "review", rev_m, None, {"scope": "due", "topics": top}, {"reviews": max(5, rev_m)})
        stages[i].tasks += [rev, quiz]
        used[i] += quiz_m + rev_m

    # -- konu tekrarları (aralıklı): öncelik sırasıyla, yer yoksa en düşük öncelikli düşer
    allowed = [i for i in range(n) if i != last or n == 1]
    last_allowed = max(allowed) if allowed else 0
    sc = max(1.0, n / 30.0)
    offsets = sorted({max(1, round(o * sc)) for o in BASE_REVIEW_OFFSETS})
    requests = []
    for t in topics:
        if not placed_by_topic[t.position]:
            continue
        learned_at = max(i for i, _ in placed_by_topic[t.position])
        for rank, off in enumerate(offsets):
            requests.append((-pr[t.position], rank, t.position, learned_at, off))
    scheduled: set[tuple[int, int]] = set()
    if n > 1:
        for _, _, pos, learned_at, off in sorted(requests):
            target = min(learned_at + off, last_allowed)
            if target <= learned_at:
                continue
            for i in list(range(target, last_allowed + 1)) + list(range(target - 1, learned_at, -1)):
                if (pos, i) in scheduled or used[i] + REVIEW_MIN > cap:
                    continue
                stages[i].tasks.append(Task(0, "review", REVIEW_MIN, pos,
                                            {"scope": "topic"}, {"reviews": 5}, required=False))
                used[i] += REVIEW_MIN
                scheduled.add((pos, i))
                break

    # -- son aşama: kısa tekrar + son test
    if n > 1:
        rest = cap - a_min
        if rest >= MIN_TASK:
            m = min(10, rest)
            stages[last].tasks.append(Task(0, "review", m, None, {"scope": "due", "topics": weak[:5]},
                                           {"reviews": max(5, m)}, required=False))
            used[last] += m
    stages[last].tasks.append(Task(0, "assessment", a_min, None, {"kind": "post"}, {}))
    used[last] += a_min

    # -- görev sırası: aynı gün içinde önce öğrenme, sonra tekrar, en sonda ölçüm; konumları numarala
    rank = {"summary": 0, "audio": 1, "qa": 2, "cards": 3, "quiz": 4, "review": 5, "assessment": 9}

    def order(t: Task):
        phase = 2 if t.tool == "assessment" else 1 if (t.tool == "review" or t.topic_position is None) else 0
        return (phase, t.topic_position or 0, rank.get(t.tool, 6))

    for s in stages:
        s.tasks.sort(key=order)
        for p, t in enumerate(s.tasks, 1):
            t.position = p

    # -- sınav sonrası kalıcılık aşamaları
    nxt = inp.first_stage_no + n
    for d in sorted({int(x) for x in inp.retention_days if 1 <= int(x) <= 60}):
        stages.append(Stage(nxt, inp.exam + timedelta(days=d), "retention",
                            [Task(1, "assessment", assess_minutes(max(5, ceil(inp.assess_questions * 0.67)), cap),
                                  None, {"kind": "retention", "offset_days": d}, {})]))
        nxt += 1

    recommended = inp.daily_minutes if coverage >= 0.999 else min(600, ceil(inp.daily_minutes / max(coverage, 0.05)))
    return PlanResult(stages, coverage, ceil(total_need), recommended, deferred, n)


# ------------------------------------------------------------------------------------------------ yeniden dengeleme
@dataclass
class RbTask:
    id: str
    minutes: int
    tool: str
    required: bool = True
    status: str = "todo"


@dataclass
class RbStage:
    stage_no: int
    status: str                   # open | done | missed
    kind: str
    capacity: int                 # günlük süre × 1,10
    tasks: list[RbTask] = field(default_factory=list)

    @property
    def used(self) -> int:
        return sum(t.minutes for t in self.tasks if t.status == "todo")


@dataclass
class RebalanceResult:
    moves: list[tuple[str, int]] = field(default_factory=list)       # (görev id, hedef aşama no)
    dropped: list[str] = field(default_factory=list)                 # düşürülen tekrar görevleri
    overflow: list[str] = field(default_factory=list)                # kapasiteyi aşarak yerleşen zorunlu görevler


_MOVABLE_KINDS = ("learn", "review", "mixed", "mock")


def rebalance(stages: list[RbStage]) -> RebalanceResult:
    """Kaçırılan (status='missed') aşamalardaki bekleyen görevleri, açık (open) ve taşmaya uygun sonraki aşamalara kaydırır.

    Öncelik: zorunlu öğrenme görevleri > diğerleri > tekrarlar. Yer yoksa önce tekrarlar düşer; zorunlu öğrenme görevi
    için hedef aşamadaki tekrarlar düşürülerek yer açılır; yine olmazsa en boş aşamaya (kapasiteyi aşarak) konur."""
    res = RebalanceResult()
    missed = [s for s in stages if s.status == "missed"]
    targets = [s for s in stages if s.status == "open" and s.kind in _MOVABLE_KINDS]
    if not targets:
        return res
    queue: list[tuple[int, int, RbTask]] = []
    for s in missed:
        for t in s.tasks:
            if t.status != "todo":
                continue
            queue.append((0 if (t.required and t.tool != "review") else 2 if t.tool == "review" else 1, s.stage_no, t))
    queue.sort(key=lambda x: (x[0], x[1]))
    for prio, _, t in queue:
        dest = next((s for s in targets if s.capacity - s.used >= t.minutes), None)
        if dest is None and t.tool == "review":
            res.dropped.append(t.id)
            continue
        if dest is None and prio == 0:
            # tekrarları düşürerek yer aç
            for s in targets:
                droppable = sorted([x for x in s.tasks if x.tool == "review" and x.status == "todo" and not x.required],
                                   key=lambda x: x.minutes)
                free = s.capacity - s.used
                freed = []
                for x in droppable:
                    if free >= t.minutes:
                        break
                    free += x.minutes
                    freed.append(x)
                if free >= t.minutes:
                    for x in freed:
                        x.status = "skipped"
                        res.dropped.append(x.id)
                    dest = s
                    break
        if dest is None:
            if prio == 0:
                dest = max(targets, key=lambda s: s.capacity - s.used)
                res.overflow.append(t.id)
            else:
                res.dropped.append(t.id)
                continue
        dest.tasks.append(t)
        res.moves.append((t.id, dest.stage_no))
    return res
