"""Günlük etkinlik izleme (öğrenme rotası hatırlatmaları için): girişli bir kullanıcı bir gün içinde API'yi kullandıysa
`user_daily_activity`'ye işlenir. Bekçilerden SONRA çalışır (yalnızca geçerli, etkin ve doğrulanmış oturumlar sayılır).
Kullanıcı başına TTL ile sınırlı (10 dk'da en çok bir yazma), istek yolunu bekletmez (arka plan görevi)."""
import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)


class ActivityTracker:
    def __init__(self, app: Any, decode: Callable[[str], dict], touch: Callable[[str], Awaitable[None]],
                 enabled: Callable[[], bool] = lambda: True, ttl: float = 600.0,
                 clock: Callable[[], float] = time.monotonic):
        self.app, self.decode, self.touch, self.enabled, self.ttl, self.clock = app, decode, touch, enabled, ttl, clock
        self._seen: dict[str, float] = {}
        self._tasks: set[asyncio.Task] = set()

    @staticmethod
    def _bearer(scope: dict) -> str | None:
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                parts = v.decode("latin-1").split(" ", 1)
                if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                    return parts[1].strip()
        return None

    async def _run(self, user_id: str) -> None:
        try:
            await self.touch(user_id)
        except Exception:
            self._seen.pop(user_id, None)            # başarısızsa bir sonraki istekte yeniden dene
            log.debug("Etkinlik işlenemedi (%s)", user_id, exc_info=True)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method") == "OPTIONS" or not self.enabled():
            return await self.app(scope, receive, send)
        token = self._bearer(scope)
        if token:
            try:
                claims = await asyncio.to_thread(self.decode, token)
                uid = str(claims.get("sub") or "") if isinstance(claims, dict) else ""
            except Exception:
                uid = ""
            now = self.clock()
            if uid and now - self._seen.get(uid, -1e12) >= self.ttl:
                self._seen[uid] = now
                if len(self._seen) > 5000:                       # bellek sınırı
                    self._seen = {k: v for k, v in self._seen.items() if now - v < self.ttl}
                task = asyncio.create_task(self._run(uid))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
        return await self.app(scope, receive, send)
