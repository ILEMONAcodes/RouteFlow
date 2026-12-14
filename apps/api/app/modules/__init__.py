from app.modules.admin import router as admin_router
from app.modules.auth import router as auth_router
from app.modules.drivers import router as drivers_router
from app.modules.offers import router as offers_router
from app.modules.payments import router as payments_router
from app.modules.pricing import router as pricing_router
from app.modules.ratings import router as ratings_router
from app.modules.riders import router as riders_router
from app.modules.safety import router as safety_router
from app.modules.trips import router as trips_router

__all__ = [
    "auth_router",
    "riders_router",
    "drivers_router",
    "trips_router",
    "pricing_router",
    "offers_router",
    "payments_router",
    "ratings_router",
    "safety_router",
    "admin_router",
]