import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import audio_cache
from .activity import ActivityMiddleware, local_date
from .active_guard import ACTIVE_CACHE, ActiveGuard
from .auth import decode_token
from .config import get_settings
from .i18n import lang_from_request, translate
from .routers import admin, audio, documents, me, qa, quiz, reviews, roadmap, study, summaries, two_factor as two_factor_router, voice, youtube
from .store import StoreError, get_store
from .two_factor import VERIFIED_CACHE, TwoFactorGuard, validate_config

log = logging.getLogger(__name__)
s = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_config(get_settings())   # EMAIL_2FA_ENABLED=true ama ayar eksikse başlamaz (yarım yapılandırma herkesi kilitler)
    try:
        await get_store().fail_stale_processing()
    except Exception:
        log.warning("Yarım kalan işler temizlenemedi", exc_info=True)
    if get_settings().email_2fa_enabled:
        try:
            await get_store().purge_2fa()
        except Exception:
            log.warning("Süresi dolmuş 2FA kayıtları temizlenemedi", exc_info=True)
    cleaner = asyncio.create_task(audio_cache.cleanup_loop())
    yield
    cleaner.cancel()
    await get_store().close()


app = FastAPI(title="yzders API", version="0.5.0", lifespan=lifespan)

async def _is_active(user_id: str) -> bool | None:
    p = await get_store().get_profile(user_id)
    return None if p is None else bool(p.get("is_active", True))


# Devre dışı hesapları mevcut jetonlarıyla bile durdurur. CORS'tan ÖNCE eklenir ki CORS en dışta kalsın
# (403 yanıtı da CORS başlıklarını alsın). Yalnızca yönetici anahtarı yapılandırılmışken (üretimde) çalışır.
app.add_middleware(ActiveGuard, decode=decode_token, lookup=_is_active, cache=ACTIVE_CACHE,
                   enabled=lambda: bool(get_settings().supabase_service_role_key))

def _store():
    """Testlerde bağımlılık geçersiz kılmaları (dependency_overrides) bekçide de geçerli olsun."""
    return app.dependency_overrides.get(get_store, get_store)()


async def _is_verified(session_id: str, user_id: str) -> bool:
    return await _store().is_2fa_verified(session_id, user_id)


# E-posta 2FA: doğrulanmamış oturumları, 2FA uç noktaları dışında durdurur. Yalnızca EMAIL_2FA_ENABLED=true iken çalışır.
# ActiveGuard'dan SONRA eklenir (daha dış katman): 403 yanıtı CORS başlıklarını alır, devre dışı hesap kontrolü yine çalışır.
app.add_middleware(TwoFactorGuard, decode=decode_token, is_verified=_is_verified, cache=VERIFIED_CACHE,
                   enabled=lambda: get_settings().email_2fa_enabled)

async def _record_activity(user_id: str) -> None:
    from datetime import datetime, timezone
    st = _store()
    rows = await st.rm_select("study_prefs", user_id)
    await st.touch_activity(user_id, local_date(datetime.now(timezone.utc), rows[0].get("timezone") if rows else None))


# Günlük etkinlik (hatırlatma ve uyum ölçümü için). Yalnızca ROADMAP_ENABLED=true iken çalışır.
app.add_middleware(ActivityMiddleware, decode=decode_token, record=_record_activity, enabled=lambda: get_settings().roadmap_enabled)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Lang"],
)

@app.exception_handler(StarletteHTTPException)
async def localized_http_exception(request, exc):
    """Kullanıcıya görünen hata iletilerini isteğin diline (X-Lang) çevirir; kodda iletiler Türkçe yazılır."""
    if isinstance(exc.detail, str):
        exc.detail = translate(exc.detail, lang_from_request(request))
    return await http_exception_handler(request, exc)


@app.exception_handler(StoreError)
async def store_error_handler(request, exc):
    log.error("Veri katmanı hatası: %s", exc)
    msg = translate("Veritabanına şu anda ulaşılamıyor, lütfen tekrar deneyin.", lang_from_request(request))
    return JSONResponse({"detail": msg}, status_code=502)


# Her yeni router varsayılan olarak girişli olmalıdır (Depends(get_current_user)).
app.include_router(me.router)
app.include_router(documents.router)
app.include_router(summaries.router)
app.include_router(audio.router)
app.include_router(qa.router)
app.include_router(quiz.router)
app.include_router(study.router)
app.include_router(youtube.router)
app.include_router(admin.router)
app.include_router(voice.router)
app.include_router(two_factor_router.router)
app.include_router(roadmap.router)
app.include_router(roadmap.public_router)   # girişsiz: yalnızca abonelikten çıkma (jeton ile)
app.include_router(reviews.router)


@app.get("/health", include_in_schema=False)  # tek kamusal uç nokta (izleme için)
def health():
    return {"status": "ok"}
