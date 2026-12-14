from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.db import close_db, init_db
from app.core.redis import close_redis, init_redis
from app.core.security import get_current_user_token

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await init_redis()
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "message": "An unexpected error occurred", "details": {}},
    )


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": settings.app_name}


@app.get("/v1/auth/me")
async def get_me(token_data=__import__("fastapi").Depends(get_current_user_token)):
    return {"user_id": str(token_data.sub), "role": token_data.role}


from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.drivers.router import router as drivers_router
from app.modules.offers.router import router as offers_router
from app.modules.payments.router import router as payments_router
from app.modules.pricing.router import router as pricing_router
from app.modules.ratings.router import router as ratings_router
from app.modules.riders.router import router as riders_router
from app.modules.safety.router import router as safety_router
from app.modules.trips.router import router as trips_router

app.include_router(auth_router, prefix="/v1")
app.include_router(riders_router, prefix="/v1")
app.include_router(drivers_router, prefix="/v1")
app.include_router(trips_router, prefix="/v1")
app.include_router(pricing_router, prefix="/v1")
app.include_router(offers_router, prefix="/v1")
app.include_router(payments_router, prefix="/v1")
app.include_router(ratings_router, prefix="/v1")
app.include_router(safety_router, prefix="/v1")
app.include_router(admin_router, prefix="/v1")