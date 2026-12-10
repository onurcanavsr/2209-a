"""Öğrenme rotası testleri için bellek içi sahte depo: store.rm_* çağrılarındaki PostgREST süzgeçlerini
(eq, in, lt/lte/gt/gte, is.null, not.is.null, order, limit, select) ve benzersiz kısıtları taklit eder."""
import uuid
from datetime import datetime, timezone

from app.roadmap.service import parse_ts
from app.store import RM_READ_TABLES, RM_TABLES, DuplicateError, StoreError
from tests.test_study import FakeStoreStudy

DEFAULTS = {
    "study_prefs": lambda: {"timezone": "Europe/Istanbul", "reminder_mode": "missed", "reminder_hour": 19,
                            "max_reminders_per_week": 3, "research_consent": False, "research_consent_at": None,
                            "consent_version": None, "unsubscribe_token": str(uuid.uuid4())},
    "roadmaps": lambda: {"status": "pretest", "character_stage": 0, "plan_version": 1, "coverage": None,
                         "recommended_minutes": None},
    "roadmap_topics": lambda: {"mastery": 0.5, "is_focus": False, "summary": "", "prereq_positions": []},
    "roadmap_stages": lambda: {"status": "open", "completed_at": None, "topic_positions": [], "planned_minutes": 0},
    "roadmap_tasks": lambda: {"status": "todo", "required": True, "params": {}, "goal": {}, "started_at": None,
                              "evidence": {}, "moved_from_stage": None, "completed_at": None, "topic_position": None},
    "card_reviews": lambda: {"ease": 2.5, "interval_days": 0, "repetitions": 0, "lapses": 0,
                             "due_at": datetime.now(timezone.utc).isoformat(), "last_grade": None, "topic_position": None},
    "assessments": lambda: {"quiz_id": None, "attempt_id": None, "score": None, "total": None, "topic_scores": {},
                            "completed_at": None, "offset_days": 0},
    "reminder_log": lambda: {"status": "pending", "error": None, "sent_at": None},
    "user_daily_activity": lambda: {},
    "review_log": lambda: {},
    "roadmap_topic_cache": lambda: {},
}


def _cmp(a, b):
    """a, b: değer ve süzgeç değeri; tarih/zaman ise zaman olarak, değilse metin/sayı olarak karşılaştırır."""
    sa = a if isinstance(a, str) else str(a)
    if "T" in sa and "T" in b:
        ta, tb = parse_ts(sa), parse_ts(b)
        return (ta > tb) - (ta < tb)
    try:
        fa, fb = float(sa), float(b)
        return (fa > fb) - (fa < fb)
    except ValueError:
        return (sa > b) - (sa < b)


def _match(row, key, flt):
    v = row.get(key)
    if flt.startswith("not."):
        return not _match(row, key, flt[4:])
    op, _, arg = flt.partition(".")
    if op == "is":
        return (v is None) if arg == "null" else (v is not None)
    if op == "in":
        return str(v).lower() in [x.strip().lower() for x in arg.strip("()").split(",") if x.strip()]
    if v is None:
        return False
    if op == "eq":
        return (str(v).lower() if isinstance(v, bool) else str(v)) == arg
    if op == "neq":
        return str(v) != arg
    c = _cmp(v, arg)
    return {"lt": c < 0, "lte": c <= 0, "gt": c > 0, "gte": c >= 0}[op]


class FakeRoadmapStore(FakeStoreStudy):
    def __init__(self):
        super().__init__()
        self.t: dict[str, list[dict]] = {k: [] for k in RM_TABLES}
        self.summaries: list[dict] = []
        self.candidates: list[dict] = []
        self.research: list[dict] = []
        self.touched: list[tuple[str, str]] = []
        self.study.setdefault("flashcards", [])

    # ---- mevcut store imzaları (özetler)
    async def list_summaries(self, doc_id, lang=None):
        return [s for s in self.summaries if s["document_id"] == doc_id and (lang is None or s["language"] == lang)]

    async def add_summary(self, doc_id, level):
        self.summaries.append({"document_id": doc_id, "level": level, "language": "tr", "content": "x",
                               "created_at": datetime.now(timezone.utc).isoformat()})

    # ---- rm_* yardımcıları
    def _table(self, name, write):
        if name not in RM_TABLES and (write or name not in RM_READ_TABLES):
            raise StoreError(f"Tabloya erişim yok: {name}")
        if name == "flashcards":
            return self.study["flashcards"]
        if name == "qa_messages":
            return self.qa
        if name == "quiz_attempts":
            return self.attempts
        if name == "quizzes":
            return list(self.quizzes.values())
        if name == "summaries":
            return self.summaries
        return self.t[name]

    async def rm_select(self, table, params):
        rows = self._table(table, False)
        p = dict(params)
        sel, order, limit = p.pop("select", None), p.pop("order", None), int(p.pop("limit", 1000))
        for k, f in p.items():
            rows = [r for r in rows if _match(r, k, f)]
        if order:
            col, _, d = order.partition(".")
            def key(r):
                v = r.get(col)
                return (v is None, v if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v))
            rows = sorted(rows, key=key, reverse=(d == "desc"))
        out = [dict(r) for r in rows[:limit]]
        if sel:
            cols = sel.split(",")
            out = [{c: r.get(c) for c in cols} for r in out]
        return out

    def _fill(self, table, row):
        r = {"id": str(uuid.uuid4()), "created_at": datetime.now(timezone.utc).isoformat(),
             **DEFAULTS.get(table, lambda: {})(), **row}
        return r

    def _unique(self, table, r, rows):
        keys = {"reminder_log": ("user_id", "local_date"), "study_prefs": ("user_id",), "card_reviews": ("card_id",),
                "roadmap_stages": ("roadmap_id", "stage_no"), "roadmap_topics": ("roadmap_id", "position"),
                "assessments": ("roadmap_id", "kind", "offset_days"), "roadmap_topic_cache": ("document_id", "language")}
        k = keys.get(table)
        if k and any(all(x.get(c) == r.get(c) for c in k) for x in rows):
            raise DuplicateError(table)
        if table == "roadmaps" and r["status"] in ("pretest", "active") and any(
                x["user_id"] == r["user_id"] and x["document_id"] == r["document_id"]
                and x["status"] in ("pretest", "active") for x in rows):
            raise DuplicateError(table)

    async def rm_insert(self, table, rows, upsert_on=None):
        data = self._table(table, True)
        out = []
        for row in ([rows] if isinstance(rows, dict) else rows):
            r = self._fill(table, row)
            if upsert_on:
                cols = upsert_on.split(",")
                hit = next((x for x in data if all(x.get(c) == r.get(c) for c in cols)), None)
                if hit:
                    hit.update({k: v for k, v in row.items()})
                    out.append(dict(hit))
                    continue
            self._unique(table, r, data)
            data.append(r)
            out.append(dict(r))
        return out

    async def rm_update(self, table, filters, values):
        data = self._table(table, True)
        hits = [r for r in data if all(_match(r, k, f) for k, f in filters.items())]
        for r in hits:
            r.update(values)
        return [dict(r) for r in hits]

    async def rm_delete(self, table, filters):
        data = self._table(table, True)
        hits = [r for r in data if all(_match(r, k, f) for k, f in filters.items())]
        ids = {id(r) for r in hits}
        data[:] = [r for r in data if id(r) not in ids]
        if table == "roadmaps":      # on delete cascade
            gone = {r["id"] for r in hits}
            for t in ("roadmap_topics", "roadmap_stages", "roadmap_tasks", "assessments"):
                self.t[t][:] = [r for r in self.t[t] if r["roadmap_id"] not in gone]
        if table == "roadmap_stages":
            gone = {r["id"] for r in hits}
            self.t["roadmap_tasks"][:] = [r for r in self.t["roadmap_tasks"] if r["stage_id"] not in gone]
        return len(hits)

    async def rpc(self, fn, args):
        if fn == "touch_activity":
            self.touched.append((args["p_user"], args["p_date"]))
            return None
        if fn == "reminder_candidates":
            return list(self.candidates)
        if fn == "research_export":
            return list(self.research)
        raise StoreError(fn)
