"""Pure pricing and geography helpers for delivery quotes.

This module deliberately has no database or framework imports so the price
math and the FCT boundary check can be unit-tested without Postgres.
"""

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

OUTSIDE_FCT_MESSAGE = "We only operate within Abuja (FCT)."

# Simplified operational boundary for the Federal Capital Territory,
# as (lng, lat) vertices. This is an APPROXIMATE polygon drawn from the
# general extent of the FCT (Bwari/Kubwa north, Karshi/Nyanya east,
# Abaji south, Gwagwalada/Kwali west) — it is not a survey boundary and
# must be replaced with the authoritative polygon by ops before launch
# (seed it with scripts/seed_service_area.py, or update these vertices).
# It is used when no ServiceArea row is seeded in PostGIS; a seeded row
# takes over the check via ST_Contains.
FCT_POLYGON: tuple[tuple[float, float], ...] = (
    (6.95, 8.90),
    (7.15, 9.12),
    (7.25, 9.30),
    (7.40, 9.35),
    (7.52, 9.25),
    (7.62, 9.10),
    (7.68, 8.95),
    (7.60, 8.75),
    (7.45, 8.58),
    (7.25, 8.48),
    (6.90, 8.42),
    (6.78, 8.60),
)

# Straight-line distance underestimates Abuja road distance, so quotes scale
# it by this factor until a routing provider is wired in.
ROAD_FACTOR = 1.35


@dataclass(frozen=True)
class PriceRuleValues:
    base_kobo: int
    per_km_kobo: int
    per_min_kobo: int
    service_fee_kobo: int
    minimum_kobo: int
    rounding_increment_kobo: int


# Placeholder example rates matching the phase 1 prototype UI. These are not
# final business rates: the owner must set real rates in the price_rules
# table (admin) before launch, and a database rule overrides these defaults.
# minimum_kobo is the minimum subtotal before the service fee, so the minimum
# total a customer pays is minimum_kobo + service_fee_kobo (base + service
# fee for these defaults).
DEFAULT_RULES: dict[str, PriceRuleValues] = {
    "bike": PriceRuleValues(
        base_kobo=120_000,
        per_km_kobo=11_000,
        per_min_kobo=0,
        service_fee_kobo=20_000,
        minimum_kobo=120_000,
        rounding_increment_kobo=5_000,
    ),
    "car": PriceRuleValues(
        base_kobo=250_000,
        per_km_kobo=22_000,
        per_min_kobo=0,
        service_fee_kobo=20_000,
        minimum_kobo=250_000,
        rounding_increment_kobo=5_000,
    ),
    "van": PriceRuleValues(
        base_kobo=450_000,
        per_km_kobo=34_000,
        per_min_kobo=0,
        service_fee_kobo=20_000,
        minimum_kobo=450_000,
        rounding_increment_kobo=5_000,
    ),
}


@dataclass(frozen=True)
class PriceBreakdown:
    base_kobo: int
    distance_kobo: int
    time_kobo: int
    minimum_adjustment_kobo: int
    service_fee_kobo: int
    rounding_adjustment_kobo: int
    total_kobo: int

    def reconciles(self) -> bool:
        return (
            self.base_kobo
            + self.distance_kobo
            + self.time_kobo
            + self.minimum_adjustment_kobo
            + self.service_fee_kobo
            + self.rounding_adjustment_kobo
            == self.total_kobo
        )


def default_rule(vehicle_type: str) -> PriceRuleValues:
    return DEFAULT_RULES.get(vehicle_type, DEFAULT_RULES["bike"])


def round_to_increment(amount_kobo: int, increment_kobo: int) -> int:
    if increment_kobo <= 1:
        return amount_kobo
    return ((amount_kobo + increment_kobo // 2) // increment_kobo) * increment_kobo


def calculate_breakdown(
    rule: PriceRuleValues, distance_km: float, duration_min: int
) -> PriceBreakdown:
    """AGENTS.md formula, in integer kobo.

    total = round_to_increment(max(minimum, base + per_km*km + per_min*min)
                               + service_fee)
    The minimum and rounding adjustments are returned explicitly so the
    breakdown shown to the customer always adds up to the total.
    """
    distance_kobo = int(
        (Decimal(rule.per_km_kobo) * Decimal(str(distance_km))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    time_kobo = rule.per_min_kobo * duration_min
    subtotal = rule.base_kobo + distance_kobo + time_kobo
    minimum_adjustment_kobo = max(0, rule.minimum_kobo - subtotal)
    before_rounding = subtotal + minimum_adjustment_kobo + rule.service_fee_kobo
    total_kobo = round_to_increment(before_rounding, rule.rounding_increment_kobo)
    return PriceBreakdown(
        base_kobo=rule.base_kobo,
        distance_kobo=distance_kobo,
        time_kobo=time_kobo,
        minimum_adjustment_kobo=minimum_adjustment_kobo,
        service_fee_kobo=rule.service_fee_kobo,
        rounding_adjustment_kobo=total_kobo - before_rounding,
        total_kobo=total_kobo,
    )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_km = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return earth_radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def road_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Estimated road distance until a routing provider replaces this."""
    return round(haversine_km(lat1, lng1, lat2, lng2) * ROAD_FACTOR, 2)


def estimate_duration_min(distance_km: float) -> int:
    # Rough Abuja average once moving, plus pickup/handover time. Replaced by
    # routing-provider durations later.
    return max(10, round(distance_km * 2.6 + 8))


_BOUNDARY_EPSILON = 1e-9


def _on_segment(
    lng: float, lat: float, a: tuple[float, float], b: tuple[float, float]
) -> bool:
    cross = (lng - a[0]) * (b[1] - a[1]) - (lat - a[1]) * (b[0] - a[0])
    if abs(cross) > _BOUNDARY_EPSILON:
        return False
    return (
        min(a[0], b[0]) - _BOUNDARY_EPSILON <= lng <= max(a[0], b[0]) + _BOUNDARY_EPSILON
        and min(a[1], b[1]) - _BOUNDARY_EPSILON <= lat <= max(a[1], b[1]) + _BOUNDARY_EPSILON
    )


def point_in_polygon(
    lat: float, lng: float, polygon: tuple[tuple[float, float], ...] = FCT_POLYGON
) -> bool:
    """Ray-casting point-in-polygon; boundary points count as inside."""
    inside = False
    count = len(polygon)
    for i in range(count):
        a = polygon[i]
        b = polygon[(i + 1) % count]
        if _on_segment(lng, lat, a, b):
            return True
        # Cast a ray east; count edge crossings with the half-open rule
        # so vertices are not double-counted.
        if (a[1] > lat) != (b[1] > lat):
            crossing_lng = a[0] + (lat - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if lng < crossing_lng:
                inside = not inside
    return inside


def is_within_fct(lat: float, lng: float) -> bool:
    return point_in_polygon(lat, lng)


def ensure_within_fct(lat: float, lng: float) -> None:
    if not is_within_fct(lat, lng):
        raise ValueError(OUTSIDE_FCT_MESSAGE)


def fct_polygon_wkt() -> str:
    """EWKT for seeding the PostGIS service_area row."""
    ring = [*FCT_POLYGON, FCT_POLYGON[0]]
    coords = ", ".join(f"{lng} {lat}" for lng, lat in ring)
    return f"SRID=4326;POLYGON(({coords}))"


# Backwards-compatible names (the check is a polygon now, not a box).
is_within_fct_bbox = is_within_fct
ensure_within_fct_bbox = ensure_within_fct
