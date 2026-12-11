"""Günlük etkinlik izleme ("kullanıcı bugün siteye girdi mi?"): hatırlatma e-postalarının ve uyum ölçümünün girdisi.

Girişli her istekte (jetonu geçerliyse) kullanıcı için günlük etkinlik işaretlenir; ama veritabanına en çok
`THROTTLE_S` saniyede bir yazılır (bellek içi sınır). Yazım arka planda yapılır: yanıtı geciktirmez, hata istekleri bozmaz.
Saf ASGI: SSE akışlarını bozmaz. Yalnızca ROADMAP_ENABLED=true iken çalışır."""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger(__name__)

THROTTLE_S = 600.0
DEFAULT_TZ = "Europe/Istanbul"
SKIP = {("GET", "/health"), ("OPTIONS", None)}
_last: dict[str, float] = {}
_tasks: set = set()   # arka plan görevleri çöp toplanmasın


def local_date(now: datetime, tz_name: str | None) -> str:
    try:
        tz = ZoneInfo(tz_name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(DEFAULT_TZ)
    return now.astimezone(tz).date().isoformat()


class ActivityMiddleware:
    def __init__(self, app: Any, decode: Callable[[str], dict], record: Callable[[str], Awaitable[None]],
                 enabled: Callable[[], bool] = lambda: True, clock: Callable[[], float] = time.monotonic):
        self.app, self.decode, self.record, self.enabled, self.clock = app, decode, record, enabled, clock

    @staticmethod
    def _bearer(scope: dict) -> str | None:
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                parts = v.decode("latin-1").split(" ", 1)
                if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                    return parts[1].strip()
        return None

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("method") != "OPTIONS" and scope.get("path") != "/health" and self.enabled():
            token = self._bearer(scope)
            if token:
                try:
                    claims = await asyncio.to_thread(self.decode, token)
                    uid = str(claims.get("sub") or "")
                except Exception:
                    uid = ""
                if uid:
                    now = self.clock()
                    if now - _last.get(uid, -THROTTLE_S) >= THROTTLE_S:
                        if len(_last) > 5000:
                            _last.clear()
                        _last[uid] = now
                        t = asyncio.create_task(self._safe(uid))
                        _tasks.add(t)
                        t.add_done_callback(_tasks.discard)
        return await self.app(scope, receive, send)

    async def _safe(self, uid: str) -> None:
        try:
            await self.record(uid)
        except Exception:
            log.warning("Günlük etkinlik yazılamadı", exc_info=True)
