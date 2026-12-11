"""Veri erişim katmanı. Supabase PostgREST üzerinden service role ile çalışır;
HER sorgu açıkça user_id ile sınırlandırılır (kullanıcılar birbirinin verisini göremez)."""
import logging
from datetime import datetime, timezone

import httpx

from .config import get_settings

log = logging.getLogger(__name__)

LIST_COLS = "id,title,kind,status,size_bytes,page_count,char_count,used_ocr,truncated,note,error,created_at"

# Çalışma araçları tabloları: (istemciye giden sütunlar, sıralama). Yalnızca bu tablolara erişilir.
STUDY_TABLES = {
    "notes": ("id,content,created_at,updated_at", "created_at.desc"),
    "bookmarks": ("id,label,word_index,snippet,created_at", "word_index.asc"),
    "flashcards": ("id,front,back,source,created_at", "created_at.asc"),
}


# Faz 17 (öğrenme rotası) tabloları: yalnızca bu tablolara erişilir; her sorgu user_id ile sınırlanır.
RM_TABLES = {"study_prefs", "roadmaps", "roadmap_topics", "roadmap_stages", "roadmap_tasks", "card_reviews",
             "review_log", "assessments", "user_daily_activity", "reminder_log"}


def _rm(table: str) -> None:
    if table not in RM_TABLES:
        raise KeyError(table)


class DuplicateError(Exception):
    pass


class StoreError(Exception):
    pass


class SupabaseStore:
    def __init__(self):
        self._client: httpx.AsyncClient | None = None

    def _c(self) -> httpx.AsyncClient:
        if self._client is None:
            s = get_settings()
            if not s.supabase_url or not s.supabase_service_role_key:
                raise StoreError("Supabase yapılandırılmamış")
            k = s.supabase_service_role_key
            self._client = httpx.AsyncClient(
                base_url=f"{s.supabase_url}/rest/v1",
                headers={"apikey": k, "Authorization": f"Bearer {k}"},
                timeout=20,
            )
        return self._client

    async def close(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _check(r: httpx.Response, ok=(200, 201, 204, 206)):
        if r.status_code not in ok:
            raise StoreError(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:200]}")

    async def find_by_hash(self, user_id: str, content_hash: str) -> dict | None:
        r = await self._c().get("/documents", params={
            "select": LIST_COLS, "user_id": f"eq.{user_id}", "content_hash": f"eq.{content_hash}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def create_document(self, row: dict) -> dict:
        r = await self._c().post("/documents", json=row, headers={"Prefer": "return=representation"})
        if r.status_code == 409:
            raise DuplicateError()
        self._check(r)
        return r.json()[0]

    async def update_document(self, doc_id: str, user_id: str, values: dict) -> None:
        r = await self._c().patch("/documents", params={"id": f"eq.{doc_id}", "user_id": f"eq.{user_id}"}, json=values)
        self._check(r)

    async def get_document(self, doc_id: str, user_id: str) -> dict | None:
        r = await self._c().get("/documents", params={
            "select": LIST_COLS + ",raw_text,page_starts,page_meta", "id": f"eq.{doc_id}", "user_id": f"eq.{user_id}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def list_documents(self, user_id: str) -> list[dict]:
        r = await self._c().get("/documents", params={
            "select": LIST_COLS, "user_id": f"eq.{user_id}", "order": "created_at.desc", "limit": "200"})
        self._check(r)
        return r.json()

    async def delete_document(self, doc_id: str, user_id: str) -> bool:
        r = await self._c().delete("/documents", params={"id": f"eq.{doc_id}", "user_id": f"eq.{user_id}"},
                                   headers={"Prefer": "return=representation"})
        self._check(r)
        return len(r.json()) > 0

    async def count_uploads_since(self, user_id: str, since: datetime) -> int:
        r = await self._c().get("/usage_logs", params={
            "select": "id", "user_id": f"eq.{user_id}", "action": "eq.upload", "created_at": f"gte.{since.isoformat()}",
            "limit": "1"}, headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def log_usage(self, user_id: str, action: str, units: int = 0) -> None:
        r = await self._c().post("/usage_logs", json={"user_id": user_id, "action": action, "units": units})
        self._check(r)

    async def fail_stale_processing(self) -> None:
        """Sunucu yeniden başlayınca yarım kalan işleri hataya çevirir."""
        r = await self._c().patch("/documents", params={"status": "eq.processing"},
                                  json={"status": "failed", "error": "İşlem yarıda kesildi. Lütfen dosyayı yeniden yükleyin."})
        self._check(r)


    # ---- özetler (Faz 3). Sahiplik, çağıran tarafından get_document(doc_id, user_id) ile doğrulanır ----
    async def get_summary(self, doc_id: str, level: str, lang: str = "tr") -> dict | None:
        r = await self._c().get("/summaries", params={
            "select": "level,language,content,model,created_at", "document_id": f"eq.{doc_id}", "level": f"eq.{level}",
            "language": f"eq.{lang}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def list_summaries(self, doc_id: str, lang: str | None = None) -> list[dict]:
        """lang verilirse yalnızca o dildeki özetler; verilmezse tüm diller."""
        params = {"select": "level,language,content,model,created_at", "document_id": f"eq.{doc_id}"}
        if lang:
            params["language"] = f"eq.{lang}"
        r = await self._c().get("/summaries", params=params)
        self._check(r)
        return r.json()

    async def save_summary(self, doc_id: str, level: str, content: str, model: str, lang: str = "tr") -> None:
        r = await self._c().post("/summaries", params={"on_conflict": "document_id,level,language"},
                                 json={"document_id": doc_id, "level": level, "language": lang, "content": content,
                                       "model": model},
                                 headers={"Prefer": "resolution=merge-duplicates"})
        self._check(r)

    async def count_actions_since(self, user_id: str, action: str, since: datetime) -> int:
        r = await self._c().get("/usage_logs", params={
            "select": "id", "user_id": f"eq.{user_id}", "action": f"eq.{action}", "created_at": f"gte.{since.isoformat()}",
            "limit": "1"}, headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0


    async def sum_units_since(self, user_id: str, action: str, since: datetime) -> int:
        """Günlük kota için: bir eylemin 'units' toplamı (ses kotasında karakter sayısı)."""
        r = await self._c().get("/usage_logs", params={
            "select": "units", "user_id": f"eq.{user_id}", "action": f"eq.{action}",
            "created_at": f"gte.{since.isoformat()}", "limit": "5000"})
        self._check(r)
        return sum(int(row.get("units") or 0) for row in r.json())


    # ---- soru-cevap ve testler (Faz 5). Her sorgu user_id ile sınırlıdır ----
    async def add_qa(self, doc_id: str, user_id: str, question: str, answer: str, sources: list, model: str) -> None:
        r = await self._c().post("/qa_messages", json={
            "document_id": doc_id, "user_id": user_id, "question": question,
            "answer": answer, "sources": sources, "model": model})
        self._check(r)

    async def list_qa(self, doc_id: str, user_id: str, limit: int = 50) -> list[dict]:
        """En yeni 'limit' kayıt, eskiden yeniye sıralı döner."""
        r = await self._c().get("/qa_messages", params={
            "select": "id,question,answer,sources,created_at", "document_id": f"eq.{doc_id}",
            "user_id": f"eq.{user_id}", "order": "created_at.desc", "limit": str(limit)})
        self._check(r)
        return list(reversed(r.json()))

    async def delete_qa(self, doc_id: str, user_id: str) -> None:
        r = await self._c().delete("/qa_messages", params={"document_id": f"eq.{doc_id}", "user_id": f"eq.{user_id}"})
        self._check(r)

    async def create_quiz(self, row: dict) -> dict:
        r = await self._c().post("/quizzes", json=row, headers={"Prefer": "return=representation"})
        self._check(r)
        return r.json()[0]

    async def get_quiz(self, quiz_id: str, user_id: str) -> dict | None:
        r = await self._c().get("/quizzes", params={
            "select": "id,document_id,difficulty,question_count,questions,created_at",
            "id": f"eq.{quiz_id}", "user_id": f"eq.{user_id}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def list_quizzes(self, doc_id: str, user_id: str) -> list[dict]:
        r = await self._c().get("/quizzes", params={
            "select": "id,difficulty,question_count,created_at", "document_id": f"eq.{doc_id}",
            "user_id": f"eq.{user_id}", "order": "created_at.desc", "limit": "50"})
        self._check(r)
        return r.json()

    async def count_quizzes(self, doc_id: str, user_id: str) -> int:
        r = await self._c().get("/quizzes", params={
            "select": "id", "document_id": f"eq.{doc_id}", "user_id": f"eq.{user_id}", "limit": "1"},
            headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def delete_quiz(self, quiz_id: str, user_id: str) -> bool:
        r = await self._c().delete("/quizzes", params={"id": f"eq.{quiz_id}", "user_id": f"eq.{user_id}"},
                                   headers={"Prefer": "return=representation"})
        self._check(r)
        return len(r.json()) > 0

    async def add_attempt(self, row: dict) -> dict:
        r = await self._c().post("/quiz_attempts", json=row, headers={"Prefer": "return=representation"})
        self._check(r)
        return r.json()[0]

    async def list_attempts(self, quiz_id: str, user_id: str) -> list[dict]:
        r = await self._c().get("/quiz_attempts", params={
            "select": "id,score,total,created_at", "quiz_id": f"eq.{quiz_id}", "user_id": f"eq.{user_id}",
            "order": "created_at.desc", "limit": "50"})
        self._check(r)
        return r.json()


    # ---- çalışma araçları (Faz 7): notlar, yer imleri, öğrenme kartları. Her sorgu user_id ile sınırlıdır ----
    async def study_list(self, table: str, doc_id: str, user_id: str) -> list[dict]:
        cols, order = STUDY_TABLES[table]
        r = await self._c().get(f"/{table}", params={
            "select": cols, "document_id": f"eq.{doc_id}", "user_id": f"eq.{user_id}", "order": order, "limit": "500"})
        self._check(r)
        return r.json()

    async def study_count(self, table: str, doc_id: str, user_id: str) -> int:
        STUDY_TABLES[table]
        r = await self._c().get(f"/{table}", params={
            "select": "id", "document_id": f"eq.{doc_id}", "user_id": f"eq.{user_id}", "limit": "1"},
            headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def study_add(self, table: str, rows: list[dict]) -> list[dict]:
        STUDY_TABLES[table]
        r = await self._c().post(f"/{table}", json=rows, headers={"Prefer": "return=representation"})
        self._check(r)
        return r.json()

    async def study_update(self, table: str, item_id: str, user_id: str, values: dict) -> dict | None:
        STUDY_TABLES[table]
        r = await self._c().patch(f"/{table}", params={"id": f"eq.{item_id}", "user_id": f"eq.{user_id}"},
                                  json=values, headers={"Prefer": "return=representation"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def study_delete(self, table: str, item_id: str, user_id: str) -> bool:
        STUDY_TABLES[table]
        r = await self._c().delete(f"/{table}", params={"id": f"eq.{item_id}", "user_id": f"eq.{user_id}"},
                                   headers={"Prefer": "return=representation"})
        self._check(r)
        return len(r.json()) > 0

    async def study_delete_all(self, table: str, doc_id: str, user_id: str) -> None:
        STUDY_TABLES[table]
        r = await self._c().delete(f"/{table}", params={"document_id": f"eq.{doc_id}", "user_id": f"eq.{user_id}"})
        self._check(r)


    # ---- yönetim paneli (Faz 6). Yalnızca routers/admin.py çağırır ----
    async def get_profile(self, user_id: str) -> dict | None:
        r = await self._c().get("/profiles", params={
            "select": "id,email,role,is_active,created_at", "id": f"eq.{user_id}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def set_profile(self, user_id: str, values: dict) -> None:
        r = await self._c().patch("/profiles", params={"id": f"eq.{user_id}"}, json=values)
        self._check(r)

    async def count_active_admins(self) -> int:
        r = await self._c().get("/profiles", params={
            "select": "id", "role": "eq.admin", "is_active": "eq.true", "limit": "1"},
            headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def _rpc(self, fn: str, args: dict):
        r = await self._c().post(f"/rpc/{fn}", json=args)
        self._check(r)
        return r.json()

    async def admin_overview(self) -> dict:
        return await self._rpc("admin_overview", {})

    async def admin_users(self, q: str, limit: int, offset: int) -> list[dict]:
        return await self._rpc("admin_user_list", {"p_q": q, "p_limit": limit, "p_offset": offset})

    async def usage_daily(self, start: datetime, end: datetime) -> list[dict]:
        return await self._rpc("admin_usage_daily", {"p_from": start.isoformat(), "p_to": end.isoformat()})

    async def usage_by_user(self, start: datetime, end: datetime, limit: int) -> list[dict]:
        return await self._rpc("admin_usage_by_user", {"p_from": start.isoformat(), "p_to": end.isoformat(), "p_limit": limit})

    async def add_audit(self, row: dict) -> None:
        r = await self._c().post("/admin_audit", json=row)
        self._check(r)

    async def list_audit(self, limit: int) -> list[dict]:
        r = await self._c().get("/admin_audit", params={
            "select": "id,admin_email,action,target_email,detail,created_at", "order": "created_at.desc", "limit": str(limit)})
        self._check(r)
        return r.json()


    # ---- E-posta 2FA (migrations/0011_email_2fa.sql). Anahtar: Supabase oturum kimliği (JWT `session_id`) ----
    async def get_2fa_challenge(self, session_id: str) -> dict | None:
        r = await self._c().get("/login_2fa_challenges", params={
            "select": "session_id,user_id,code_hash,expires_at,attempts,sent_at", "session_id": f"eq.{session_id}", "limit": "1"})
        self._check(r)
        rows = r.json()
        return rows[0] if rows else None

    async def put_2fa_challenge(self, session_id: str, user_id: str, code_hash: str, expires_at: datetime) -> None:
        """Oturum başına tek bekleyen kod: yeni kod eskisini ezer, deneme sayacı sıfırlanır."""
        now = datetime.now(timezone.utc).isoformat()
        r = await self._c().post("/login_2fa_challenges", params={"on_conflict": "session_id"},
                                 json={"session_id": session_id, "user_id": user_id, "code_hash": code_hash,
                                       "expires_at": expires_at.isoformat(), "attempts": 0, "sent_at": now},
                                 headers={"Prefer": "resolution=merge-duplicates"})
        self._check(r)

    async def bump_2fa_attempts(self, session_id: str) -> int | None:
        """Hatalı deneme sayacını ATOMİK artırır (SQL işlevi); yeni değeri döndürür, kod yoksa None."""
        r = await self._c().post("/rpc/login_2fa_bump", json={"p_session": session_id})
        self._check(r)
        v = r.json()
        return int(v) if v is not None else None

    async def delete_2fa_challenge(self, session_id: str) -> None:
        r = await self._c().delete("/login_2fa_challenges", params={"session_id": f"eq.{session_id}"})
        self._check(r)

    async def mark_2fa_verified(self, session_id: str, user_id: str, expires_at: datetime) -> None:
        r = await self._c().post("/login_2fa_sessions", params={"on_conflict": "session_id"},
                                 json={"session_id": session_id, "user_id": user_id,
                                       "verified_at": datetime.now(timezone.utc).isoformat(), "expires_at": expires_at.isoformat()},
                                 headers={"Prefer": "resolution=merge-duplicates"})
        self._check(r)

    async def is_2fa_verified(self, session_id: str, user_id: str) -> bool:
        r = await self._c().get("/login_2fa_sessions", params={
            "select": "session_id", "session_id": f"eq.{session_id}", "user_id": f"eq.{user_id}",
            "expires_at": f"gt.{datetime.now(timezone.utc).isoformat()}", "limit": "1"})
        self._check(r)
        return bool(r.json())

    async def purge_2fa(self) -> None:
        """Süresi dolmuş kodları ve doğrulanmış oturum kayıtlarını siler (başlangıçta çağrılır)."""
        now = datetime.now(timezone.utc).isoformat()
        for table in ("login_2fa_challenges", "login_2fa_sessions"):
            r = await self._c().delete(f"/{table}", params={"expires_at": f"lt.{now}"})
            self._check(r)


    # ---- Öğrenme rotası (migrations/0012_ogrenme_rotasi.sql). Süzgeçler PostgREST biçimindedir: {"status": "eq.todo"} ----
    async def rm_select(self, table: str, user_id: str, filters: dict | None = None, select: str = "*",
                        order: str | None = None, limit: int | None = None) -> list[dict]:
        _rm(table)
        params = {"select": select, **(filters or {}), "user_id": f"eq.{user_id}"}
        if order:
            params["order"] = order
        if limit:
            params["limit"] = str(limit)
        r = await self._c().get(f"/{table}", params=params)
        self._check(r)
        return r.json()

    async def rm_count(self, table: str, user_id: str, filters: dict | None = None) -> int:
        _rm(table)
        r = await self._c().get(f"/{table}", params={"select": "user_id", **(filters or {}), "user_id": f"eq.{user_id}",
                                                     "limit": "1"}, headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def rm_insert(self, table: str, rows: list[dict], on_conflict: str | None = None,
                        ignore_duplicates: bool = False) -> list[dict]:
        """Satırlar kendi user_id'sini taşır (çağıran doğrular). on_conflict verilirse upsert yapılır."""
        _rm(table)
        if not rows:
            return []
        prefer = "return=representation"
        params = {}
        if on_conflict:
            params["on_conflict"] = on_conflict
            prefer += ",resolution=" + ("ignore-duplicates" if ignore_duplicates else "merge-duplicates")
        r = await self._c().post(f"/{table}", params=params, json=rows, headers={"Prefer": prefer})
        self._check(r)
        return r.json()

    async def rm_update(self, table: str, user_id: str, filters: dict, values: dict) -> list[dict]:
        _rm(table)
        r = await self._c().patch(f"/{table}", params={**filters, "user_id": f"eq.{user_id}"}, json=values,
                                  headers={"Prefer": "return=representation"})
        self._check(r)
        return r.json()

    async def rm_delete(self, table: str, user_id: str, filters: dict) -> int:
        _rm(table)
        r = await self._c().delete(f"/{table}", params={**filters, "user_id": f"eq.{user_id}"},
                                   headers={"Prefer": "return=representation"})
        self._check(r)
        return len(r.json())

    async def due_cards(self, user_id: str, roadmap_id: str, now: datetime, limit: int = 50) -> list[dict]:
        """Zamanı gelen kartlar (ön/arka yüz ile). Dönen satır: card_id, topic_position, due_at, front, back, ..."""
        r = await self._c().get("/card_reviews", params={
            "select": "card_id,topic_position,ease,interval_days,repetitions,lapses,due_at,flashcards(front,back,document_id)",
            "user_id": f"eq.{user_id}", "roadmap_id": f"eq.{roadmap_id}", "due_at": f"lte.{now.isoformat()}",
            "order": "due_at.asc", "limit": str(limit)})
        self._check(r)
        out = []
        for row in r.json():
            fc = row.pop("flashcards", None) or {}
            out.append({**row, "front": fc.get("front"), "back": fc.get("back")})
        return out

    async def doc_attempts_since(self, user_id: str, doc_id: str, since: datetime) -> list[dict]:
        """Belgenin testlerindeki deneme kayıtları (rota görevi doğrulaması için)."""
        r = await self._c().get("/quiz_attempts", params={
            "select": "id,quiz_id,answers,score,total,created_at,quizzes!inner(document_id)", "user_id": f"eq.{user_id}",
            "quizzes.document_id": f"eq.{doc_id}", "created_at": f"gte.{since.isoformat()}",
            "order": "created_at.desc", "limit": "50"})
        self._check(r)
        return [{k: v for k, v in row.items() if k != "quizzes"} for row in r.json()]

    async def touch_activity(self, user_id: str, local_date: str, minutes: int = 0) -> None:
        await self._rpc("touch_activity", {"p_user": user_id, "p_date": local_date, "p_minutes": minutes})

    async def reminder_candidates(self, limit: int = 50) -> list[dict]:
        rows = await self._rpc("reminder_candidates", {})
        return rows[:limit]

    async def claim_reminder(self, user_id: str, roadmap_id: str, kind: str, local_date: str) -> bool:
        """Önce kayıt, sonra gönderim: unique(user_id, local_date) ile aynı gün ikinci e-posta engellenir."""
        r = await self._c().post("/reminder_log", json={"user_id": user_id, "roadmap_id": roadmap_id, "kind": kind,
                                                        "local_date": local_date, "status": "pending"})
        if r.status_code == 409:
            return False
        self._check(r)
        return True

    async def finish_reminder(self, user_id: str, local_date: str, status: str, error: str | None = None) -> None:
        values = {"status": status, "error": error}
        if status == "sent":
            values["sent_at"] = datetime.now(timezone.utc).isoformat()
        r = await self._c().patch("/reminder_log", params={"user_id": f"eq.{user_id}", "local_date": f"eq.{local_date}"},
                                  json=values)
        self._check(r)

    async def count_reminders_sent_today(self) -> int:
        since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        r = await self._c().get("/reminder_log", params={"select": "id", "status": "eq.sent",
                                                         "created_at": f"gte.{since.isoformat()}", "limit": "1"},
                                headers={"Prefer": "count=exact"})
        self._check(r)
        total = r.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    async def unsubscribe_by_token(self, token: str) -> bool:
        """Girişsiz tek tıkla kapatma: yalnızca reminder_mode='off' yapar. Geçersiz token → False."""
        r = await self._c().patch("/study_prefs", params={"unsubscribe_token": f"eq.{token}"},
                                  json={"reminder_mode": "off", "updated_at": datetime.now(timezone.utc).isoformat()},
                                  headers={"Prefer": "return=representation"})
        self._check(r)
        return len(r.json()) > 0

    async def list_active_roadmaps(self, limit: int = 2000) -> list[dict]:
        """Yalnızca işçi (jobs/runner.py) kullanır: tüm kullanıcıların etkin rotaları."""
        r = await self._c().get("/roadmaps", params={"select": "*", "status": "eq.active", "limit": str(limit)})
        self._check(r)
        return r.json()

    async def prefs_for_users(self, user_ids: list[str]) -> list[dict]:
        if not user_ids:
            return []
        r = await self._c().get("/study_prefs", params={"select": "user_id,timezone,lang",
                                                        "user_id": "in.(" + ",".join(user_ids) + ")"})
        self._check(r)
        return r.json()

    async def research_export(self, salt: str) -> list[dict]:
        return await self._rpc("research_export", {"p_salt": salt})


_store: SupabaseStore | None = None


def get_store() -> SupabaseStore:
    global _store
    if _store is None:
        _store = SupabaseStore()
    return _store

