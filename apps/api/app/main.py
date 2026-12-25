import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.bootstrap import run_startup_tasks
from app.core.config import get_settings, parse_cors_origins, startup_summary
from app.core.db import async_session_maker, close_db, init_db
from app.core.rate_limit import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.redis import close_redis, init_redis
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.couriers.router import router as couriers_router
from app.modules.customers.router import router as customers_router
from app.modules.deliveries.router import router as deliveries_router
from app.modules.files.router import router as files_router
from app.modules.live.router import router as live_router
from app.modules.payments.router import router as payments_router
from app.modules.pricing.router import router as pricing_router
from app.modules.ratings.router import router as ratings_router
from app.modules.safety.router import router as safety_router

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("RouteFlow API starting: %s", startup_summary(settings))
    await init_db()
    await init_redis()
    # Env-driven first-boot tasks for hosts with no shell (bootstrap
    # admin, FCT polygon seed). Each logs and never blocks boot.
    await run_startup_tasks(settings, async_session_maker)
    yield
    await close_redis()
    await close_db()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url="/redoc" if settings.environment == "development" else None,
    lifespan=lifespan,
)

# Middleware order: CORS outermost (preflight never rate-limited), then
# security headers, then rate limiting closest to the routes.
app.add_middleware(RateLimitMiddleware, settings=settings)
app.add_middleware(SecurityHeadersMiddleware, settings=settings)
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(settings),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-Paystack-Signature",
    ],
    expose_headers=["Retry-After"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred",
            "details": {},
        },
    )


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": settings.app_name}



app.include_router(auth_router, prefix="/v1")
app.include_router(customers_router, prefix="/v1")
app.include_router(couriers_router, prefix="/v1")
app.include_router(deliveries_router, prefix="/v1")
app.include_router(pricing_router, prefix="/v1")
app.include_router(payments_router, prefix="/v1")
app.include_router(ratings_router, prefix="/v1")
app.include_router(safety_router, prefix="/v1")
app.include_router(admin_router, prefix="/v1")
app.include_router(live_router, prefix="/v1")
app.include_router(files_router, prefix="/v1")