from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import FareRule, VehicleCategory, ServiceArea
from app.modules.pricing.schemas import QuoteRequest, QuoteResponse, FareRuleCreate, FareRuleUpdate, FareRuleResponse

settings = get_settings()


class PricingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def calculate_fare(self, category: VehicleCategory, distance_km: float, duration_min: int) -> int:
        rule = await self._get_active_rule(category)
        if not rule:
            rule = await self._get_default_rule(category)

        base = rule.base_kobo
        per_km = rule.per_km_kobo
        per_min = rule.per_min_kobo

        fare = base + int(Decimal(str(per_km)) * Decimal(str(distance_km))) + (per_min * duration_min)
        fare = max(fare, rule.minimum_kobo)

        increment = rule.rounding_increment_kobo
        fare = ((fare + increment // 2) // increment) * increment

        return fare

    async def get_booking_fee(self, category: VehicleCategory) -> int:
        rule = await self._get_active_rule(category)
        if not rule:
            rule = await self._get_default_rule(category)
        return rule.booking_fee_kobo

    async def get_quote(self, data: QuoteRequest) -> QuoteResponse:
        await self._validate_service_area(data.pickup_lat, data.pickup_lng)
        await self._validate_service_area(data.dropoff_lat, data.dropoff_lng)

        distance_km, duration_min, _ = await self._get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )

        fares = {}
        for category in VehicleCategory:
            fare = await self.calculate_fare(category, distance_km, duration_min)
            booking_fee = await self.get_booking_fee(category)
            fares[category.value] = fare + booking_fee

        return QuoteResponse(
            distance_km=distance_km,
            duration_min=duration_min,
            fares=fares,
        )

    async def create_fare_rule(self, data: FareRuleCreate) -> FareRuleResponse:
        rule = FareRule(
            category=VehicleCategory(data.category),
            base_kobo=data.base_kobo,
            per_km_kobo=data.per_km_kobo,
            per_min_kobo=data.per_min_kobo,
            booking_fee_kobo=data.booking_fee_kobo,
            minimum_kobo=data.minimum_kobo,
            rounding_increment_kobo=data.rounding_increment_kobo,
        )
        self.db.add(rule)
        await self.db.flush()
        return FareRuleResponse.model_validate(rule)

    async def update_fare_rule(self, category: str, data: FareRuleUpdate) -> FareRuleResponse:
        rule = await self._get_rule_by_category(VehicleCategory(category))
        if not rule:
            raise ValueError("Fare rule not found")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(rule, field, value)
        await self.db.flush()
        return FareRuleResponse.model_validate(rule)

    async def get_fare_rules(self) -> list[FareRuleResponse]:
        result = await self.db.execute(select(FareRule).order_by(FareRule.category))
        return [FareRuleResponse.model_validate(r) for r in result.scalars().all()]

    async def _get_active_rule(self, category: VehicleCategory):
        result = await self.db.execute(
            select(FareRule).where(FareRule.category == category, FareRule.is_active == True)
        )
        return result.scalars().first()

    async def _get_rule_by_category(self, category: VehicleCategory):
        result = await self.db.execute(select(FareRule).where(FareRule.category == category))
        return result.scalars().first()

    async def _get_default_rule(self, category: VehicleCategory):
        defaults = {
            VehicleCategory.ECONOMY: {"base": 500, "per_km": 200, "per_min": 50, "booking_fee": 100, "minimum": 800, "rounding": 50},
            VehicleCategory.COMFORT: {"base": 800, "per_km": 300, "per_min": 80, "booking_fee": 150, "minimum": 1200, "rounding": 50},
            VehicleCategory.PREMIUM: {"base": 1500, "per_km": 500, "per_min": 120, "booking_fee": 200, "minimum": 2500, "rounding": 50},
        }
        d = defaults.get(category, defaults[VehicleCategory.ECONOMY])
        return type("Rule", (), d)()

    async def _validate_service_area(self, lat: float, lng: float):
        result = await self.db.execute(select(ServiceArea).where(ServiceArea.is_active == True).limit(1))
        area = result.scalars().first()
        if not area:
            return
        from geoalchemy2.functions import ST_Contains, ST_SetSRID, ST_MakePoint
        contains = await self.db.execute(
            select(ST_Contains(area.boundary, ST_SetSRID(ST_MakePoint(lng, lat), 4326)))
        )
        if not contains.scalar():
            raise ValueError("We only operate within Abuja (FCT).")

    async def _get_route(self, pickup_lat: float, pickup_lng: float, dropoff_lat: float, dropoff_lng: float) -> tuple[float, int, dict]:
        import math
        R = 6371
        dlat = math.radians(dropoff_lat - pickup_lat)
        dlng = math.radians(dropoff_lng - pickup_lng)
        a = math.sin(dlat/2)**2 + math.cos(math.radians(pickup_lat)) * math.cos(math.radians(dropoff_lat)) * math.sin(dlng/2)**2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        distance_km = R * c
        duration_min = max(5, int(distance_km * 3))
        return round(distance_km, 2), duration_min, {"type": "LineString", "coordinates": [[pickup_lng, pickup_lat], [dropoff_lng, dropoff_lat]]}