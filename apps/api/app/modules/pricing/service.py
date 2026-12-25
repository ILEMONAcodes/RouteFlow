from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_audit
from app.models import PriceRule, ServiceArea, VehicleType
from app.modules.pricing.calc import (
    OUTSIDE_FCT_MESSAGE,
    PriceBreakdown,
    PriceRuleValues,
    calculate_breakdown,
    default_rule,
    ensure_within_fct,
    estimate_duration_min,
    road_distance_km,
)
from app.modules.pricing.schemas import (
    PriceRuleCreate,
    PriceRuleResponse,
    PriceRuleUpdate,
    QuoteRequest,
    QuoteResponse,
)


class PricingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def calculate_breakdown(
        self, vehicle_type: VehicleType, distance_km: float, duration_min: int
    ) -> PriceBreakdown:
        rule = await self._rule_values(vehicle_type)
        return calculate_breakdown(rule, distance_km, duration_min)

    async def calculate_price(
        self, vehicle_type: VehicleType, distance_km: float, duration_min: int
    ) -> int:
        # Delivery records store the estimate and the service fee separately
        # and add them for the final price, so this returns total minus the
        # service fee. Quote responses use the full breakdown total.
        breakdown = await self.calculate_breakdown(vehicle_type, distance_km, duration_min)
        return breakdown.total_kobo - breakdown.service_fee_kobo

    async def get_service_fee(self, vehicle_type: VehicleType) -> int:
        rule = await self._rule_values(vehicle_type)
        return rule.service_fee_kobo

    async def get_quote(self, data: QuoteRequest) -> QuoteResponse:
        await self.validate_service_area(data.pickup_lat, data.pickup_lng)
        await self.validate_service_area(data.dropoff_lat, data.dropoff_lng)

        distance_km, duration_min, _ = await self.get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )

        breakdowns = {}
        for vehicle_type in VehicleType:
            breakdowns[vehicle_type.value] = await self.calculate_breakdown(
                vehicle_type, distance_km, duration_min
            )
        selected = breakdowns[data.vehicle_type]

        return QuoteResponse(
            distance_km=distance_km,
            duration_min=duration_min,
            vehicle_type=data.vehicle_type,
            speed=data.speed,
            selected_price_kobo=selected.total_kobo,
            prices={vehicle: b.total_kobo for vehicle, b in breakdowns.items()},
            base_kobo=selected.base_kobo,
            distance_kobo=selected.distance_kobo,
            time_kobo=selected.time_kobo,
            minimum_adjustment_kobo=selected.minimum_adjustment_kobo,
            service_fee_kobo=selected.service_fee_kobo,
            rounding_adjustment_kobo=selected.rounding_adjustment_kobo,
        )

    @staticmethod
    def _rule_response(
        vehicle_type: str, rule: PriceRule | None
    ) -> PriceRuleResponse:
        if rule is not None:
            return PriceRuleResponse(
                id=str(rule.id),
                vehicle_type=rule.vehicle_type.value,
                base_kobo=rule.base_kobo,
                per_km_kobo=rule.per_km_kobo,
                per_min_kobo=rule.per_min_kobo,
                service_fee_kobo=rule.service_fee_kobo,
                minimum_kobo=rule.minimum_kobo,
                rounding_increment_kobo=rule.rounding_increment_kobo,
                is_active=rule.is_active,
                is_default=False,
            )
        values = default_rule(vehicle_type)
        return PriceRuleResponse(
            id=None,
            vehicle_type=vehicle_type,
            base_kobo=values.base_kobo,
            per_km_kobo=values.per_km_kobo,
            per_min_kobo=values.per_min_kobo,
            service_fee_kobo=values.service_fee_kobo,
            minimum_kobo=values.minimum_kobo,
            rounding_increment_kobo=values.rounding_increment_kobo,
            is_active=True,
            is_default=True,
        )

    @staticmethod
    def _validate_rule_values(values: dict) -> None:
        if values["base_kobo"] <= 0 and values["per_km_kobo"] <= 0:
            raise ValueError(
                "Set a base price or a per-kilometre price above zero."
            )
        if values["rounding_increment_kobo"] % 100 != 0:
            raise ValueError("Rounding must be a whole naira amount.")

    async def create_price_rule(
        self, data: PriceRuleCreate, admin_id: UUID | None = None
    ) -> PriceRuleResponse:
        vehicle_type = VehicleType(data.vehicle_type)
        if await self._get_rule_by_vehicle_type(vehicle_type):
            raise ValueError(
                "A price rule already exists for this vehicle. Edit it instead."
            )
        values = data.model_dump(exclude={"vehicle_type"})
        self._validate_rule_values(values)
        rule = PriceRule(vehicle_type=vehicle_type, **values)
        self.db.add(rule)
        await self.db.flush()
        if admin_id is not None:
            add_audit(
                self.db,
                actor_id=admin_id,
                action="price_rule.create",
                resource_type="price_rule",
                resource_id=rule.id,
                changes={"vehicle_type": data.vehicle_type, "new": values},
            )
            await self.db.flush()
        return self._rule_response(data.vehicle_type, rule)

    async def update_price_rule(
        self,
        vehicle_type: str,
        data: PriceRuleUpdate,
        admin_id: UUID | None = None,
    ) -> PriceRuleResponse:
        """Create-or-update the rule for a vehicle type.

        Editing a placeholder default creates the database rule from the
        default values plus the admin's changes, so fields the dashboard
        does not show (per-minute, rounding) keep their current values.
        """
        try:
            parsed = VehicleType(vehicle_type)
        except ValueError as exc:
            raise ValueError("Choose bike, car, or van.") from exc
        updates = {
            key: value
            for key, value in data.model_dump(exclude_unset=True).items()
            if value is not None
        }
        rule = await self._get_rule_by_vehicle_type(parsed)
        created = rule is None
        if rule is None:
            defaults = default_rule(vehicle_type)
            old = {
                "base_kobo": defaults.base_kobo,
                "per_km_kobo": defaults.per_km_kobo,
                "per_min_kobo": defaults.per_min_kobo,
                "service_fee_kobo": defaults.service_fee_kobo,
                "minimum_kobo": defaults.minimum_kobo,
                "rounding_increment_kobo": defaults.rounding_increment_kobo,
                "is_active": True,
                "is_default": True,
            }
            rule = PriceRule(
                vehicle_type=parsed,
                base_kobo=defaults.base_kobo,
                per_km_kobo=defaults.per_km_kobo,
                per_min_kobo=defaults.per_min_kobo,
                service_fee_kobo=defaults.service_fee_kobo,
                minimum_kobo=defaults.minimum_kobo,
                rounding_increment_kobo=defaults.rounding_increment_kobo,
                is_active=True,
            )
            self.db.add(rule)
        else:
            old = {
                "base_kobo": rule.base_kobo,
                "per_km_kobo": rule.per_km_kobo,
                "per_min_kobo": rule.per_min_kobo,
                "service_fee_kobo": rule.service_fee_kobo,
                "minimum_kobo": rule.minimum_kobo,
                "rounding_increment_kobo": rule.rounding_increment_kobo,
                "is_active": rule.is_active,
                "is_default": False,
            }
        for field, value in updates.items():
            setattr(rule, field, value)
        if created and "is_active" not in updates:
            rule.is_active = True
        new = {
            "base_kobo": rule.base_kobo,
            "per_km_kobo": rule.per_km_kobo,
            "per_min_kobo": rule.per_min_kobo,
            "service_fee_kobo": rule.service_fee_kobo,
            "minimum_kobo": rule.minimum_kobo,
            "rounding_increment_kobo": rule.rounding_increment_kobo,
            "is_active": rule.is_active,
            "is_default": False,
        }
        self._validate_rule_values(new)
        await self.db.flush()
        if admin_id is not None:
            add_audit(
                self.db,
                actor_id=admin_id,
                action="price_rule.create" if created else "price_rule.update",
                resource_type="price_rule",
                resource_id=rule.id,
                changes={"vehicle_type": vehicle_type, "old": old, "new": new},
            )
            await self.db.flush()
        return self._rule_response(vehicle_type, rule)

    async def get_price_rules(self) -> list[PriceRuleResponse]:
        """Effective rule per vehicle: active DB rule, else placeholder."""
        result = await self.db.execute(select(PriceRule))
        active = {
            rule.vehicle_type.value: rule
            for rule in result.scalars().all()
            if rule.is_active
        }
        return [
            self._rule_response(vehicle, active.get(vehicle))
            for vehicle in ("bike", "car", "van")
        ]

    async def validate_service_area(self, lat: float, lng: float) -> None:
        result = await self.db.execute(
            select(ServiceArea).where(ServiceArea.is_active.is_(True)).limit(1)
        )
        area = result.scalars().first()
        if not area:
            # No seeded PostGIS polygon yet: fall back to the bundled
            # approximate FCT polygon so outside-FCT quotes are still
            # rejected. Seeding service_area (scripts/seed_service_area.py)
            # replaces this with the PostGIS check.
            ensure_within_fct(lat, lng)
            return
        from geoalchemy2.functions import ST_Contains, ST_MakePoint, ST_SetSRID

        contains = await self.db.execute(
            select(ST_Contains(area.boundary, ST_SetSRID(ST_MakePoint(lng, lat), 4326)))
        )
        if not contains.scalar():
            raise ValueError(OUTSIDE_FCT_MESSAGE)

    async def get_route(
        self, pickup_lat: float, pickup_lng: float, dropoff_lat: float, dropoff_lng: float
    ) -> tuple[float, int, dict]:
        # Estimated road distance (straight line scaled by a road factor)
        # until a routing provider is wired in. See pricing/calc.py.
        distance_km = road_distance_km(pickup_lat, pickup_lng, dropoff_lat, dropoff_lng)
        duration_min = estimate_duration_min(distance_km)
        geometry = {
            "type": "LineString",
            "coordinates": [[pickup_lng, pickup_lat], [dropoff_lng, dropoff_lat]],
        }
        return distance_km, duration_min, geometry

    async def _rule_values(self, vehicle_type: VehicleType) -> PriceRuleValues:
        rule = await self._get_active_rule(vehicle_type)
        if not rule:
            # Placeholder example rates; a price_rules row overrides them.
            return default_rule(vehicle_type.value)
        return PriceRuleValues(
            base_kobo=rule.base_kobo,
            per_km_kobo=rule.per_km_kobo,
            per_min_kobo=rule.per_min_kobo,
            service_fee_kobo=rule.service_fee_kobo,
            minimum_kobo=rule.minimum_kobo,
            rounding_increment_kobo=rule.rounding_increment_kobo,
        )

    async def _get_active_rule(self, vehicle_type: VehicleType) -> PriceRule | None:
        result = await self.db.execute(
            select(PriceRule).where(
                PriceRule.vehicle_type == vehicle_type, PriceRule.is_active.is_(True)
            )
        )
        return result.scalars().first()

    async def _get_rule_by_vehicle_type(self, vehicle_type: VehicleType) -> PriceRule | None:
        result = await self.db.execute(
            select(PriceRule).where(PriceRule.vehicle_type == vehicle_type)
        )
        return result.scalars().first()
