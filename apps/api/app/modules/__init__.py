from app.modules.admin import router as admin_router
from app.modules.auth import router as auth_router
from app.modules.couriers import router as couriers_router
from app.modules.customers import router as customers_router
from app.modules.deliveries import router as deliveries_router
from app.modules.payments import router as payments_router
from app.modules.pricing import router as pricing_router
from app.modules.ratings import router as ratings_router
from app.modules.safety import router as safety_router

__all__ = [
    "auth_router",
    "customers_router",
    "couriers_router",
    "deliveries_router",
    "pricing_router",
    "payments_router",
    "ratings_router",
    "safety_router",
    "admin_router",
]