from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import PriceRule, ServiceArea, VehicleType
from app.modules.pricing.schemas import (
    PriceRuleCreate,
    PriceRuleResponse,
    PriceRuleUpdate,
    QuoteRequest,
    QuoteResponse,
)

settings = get_settings()


class PricingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def calculate_price(self, vehicle_type: VehicleType, distance_km: float, duration_min: int) -> int:
        rule = await self._get_active_rule(vehicle_type)
        if not rule:
            rule = await self._get_default_rule(vehicle_type)

        base = rule.base_kobo
        per_km = rule.per_km_kobo
        per_min = rule.per_min_kobo

        price = base + int(Decimal(str(per_km)) * Decimal(str(distance_km))) + (per_min * duration_min)
        price = max(price, rule.minimum_kobo)

        increment = rule.rounding_increment_kobo
        price = ((price + increment // 2) // increment) * increment

        return price

    async def get_service_fee(self, vehicle_type: VehicleType) -> int:
        rule = await self._get_active_rule(vehicle_type)
        if not rule:
            rule = await self._get_default_rule(vehicle_type)
        return rule.service_fee_kobo

    async def get_quote(self, data: QuoteRequest) -> QuoteResponse:
        await self._validate_service_area(data.pickup_lat, data.pickup_lng)
        await self._validate_service_area(data.dropoff_lat, data.dropoff_lng)

        distance_km, duration_min, _ = await self._get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )

        prices = {}
        for vehicle_type in VehicleType:
            price = await self.calculate_price(vehicle_type, distance_km, duration_min)
            service_fee = await self.get_service_fee(vehicle_type)
            prices[vehicle_type.value] = price + service_fee

        return QuoteResponse(
            distance_km=distance_km,
            duration_min=duration_min,
            vehicle_type=data.vehicle_type,
            speed=data.speed,
            selected_price_kobo=prices[data.vehicle_type],
            prices=prices,
        )

    async def create_price_rule(self, data: PriceRuleCreate) -> PriceRuleResponse:
        rule = PriceRule(
            vehicle_type=VehicleType(data.vehicle_type),
            base_kobo=data.base_kobo,
            per_km_kobo=data.per_km_kobo,
            per_min_kobo=data.per_min_kobo,
            service_fee_kobo=data.service_fee_kobo,
            minimum_kobo=data.minimum_kobo,
            rounding_increment_kobo=data.rounding_increment_kobo,
        )
        self.db.add(rule)
        await self.db.flush()
        return PriceRuleResponse.model_validate(rule)

    async def update_price_rule(self, vehicle_type: str, data: PriceRuleUpdate) -> PriceRuleResponse:
        rule = await self._get_rule_by_vehicle_type(VehicleType(vehicle_type))
        if not rule:
            raise ValueError("Price rule not found")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(rule, field, value)
        await self.db.flush()
        return PriceRuleResponse.model_validate(rule)

    async def get_price_rules(self) -> list[PriceRuleResponse]:
        result = await self.db.execute(select(PriceRule).order_by(PriceRule.vehicle_type))
        return [PriceRuleResponse.model_validate(r) for r in result.scalars().all()]

    async def _get_active_rule(self, vehicle_type: VehicleType):
        result = await self.db.execute(
            select(PriceRule).where(PriceRule.vehicle_type == vehicle_type, PriceRule.is_active == True)
        )
        return result.scalars().first()

    async def _get_rule_by_vehicle_type(self, vehicle_type: VehicleType):
        result = await self.db.execute(select(PriceRule).where(PriceRule.vehicle_type == vehicle_type))
        return result.scalars().first()

    async def _get_default_rule(self, vehicle_type: VehicleType):
        defaults = {
            VehicleType.BIKE: {"base_kobo": 500, "per_km_kobo": 200, "per_min_kobo": 50, "service_fee_kobo": 100, "minimum_kobo": 800, "rounding_increment_kobo": 50},
            VehicleType.CAR: {"base_kobo": 800, "per_km_kobo": 300, "per_min_kobo": 80, "service_fee_kobo": 150, "minimum_kobo": 1200, "rounding_increment_kobo": 50},
            VehicleType.VAN: {"base_kobo": 1500, "per_km_kobo": 500, "per_min_kobo": 120, "service_fee_kobo": 200, "minimum_kobo": 2500, "rounding_increment_kobo": 50},
        }
        d = defaults.get(vehicle_type, defaults[VehicleType.BIKE])
        return type("Rule", (), d)()

    async def _validate_service_area(self, lat: float, lng: float):
        result = await self.db.execute(select(ServiceArea).where(ServiceArea.is_active == True).limit(1))
        area = result.scalars().first()
        if not area:
            return
        from geoalchemy2.functions import ST_Contains, ST_MakePoint, ST_SetSRID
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