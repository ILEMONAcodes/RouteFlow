import asyncio

import pytest

from app.modules.pricing.calc import (
    OUTSIDE_FCT_MESSAGE,
    PriceRuleValues,
    calculate_breakdown,
    default_rule,
    ensure_within_fct_bbox,
    estimate_duration_min,
    haversine_km,
    is_within_fct_bbox,
    road_distance_km,
    round_to_increment,
)
from app.modules.pricing.schemas import QuoteRequest
from app.modules.pricing.service import PricingService

WUSE = (9.070, 7.465)
GWARIMPA = (9.109, 7.406)
LAGOS = (6.52, 3.37)


@pytest.mark.parametrize(
    ("vehicle", "expected_total_kobo"),
    [("bike", 250_000), ("car", 490_000), ("van", 810_000)],
)
def test_default_price_math_per_vehicle(vehicle: str, expected_total_kobo: int) -> None:
    # Placeholder example rates at 10 km: base + per_km * 10 + ₦200 service fee.
    breakdown = calculate_breakdown(default_rule(vehicle), distance_km=10, duration_min=34)
    assert breakdown.total_kobo == expected_total_kobo
    assert breakdown.service_fee_kobo == 20_000
    assert breakdown.reconciles()


def test_minimum_fare_applies_before_service_fee() -> None:
    rule = PriceRuleValues(
        base_kobo=100_000,
        per_km_kobo=10_000,
        per_min_kobo=0,
        service_fee_kobo=20_000,
        minimum_kobo=180_000,
        rounding_increment_kobo=5_000,
    )
    breakdown = calculate_breakdown(rule, distance_km=1, duration_min=10)
    assert breakdown.minimum_adjustment_kobo == 70_000
    assert breakdown.total_kobo == 200_000
    assert breakdown.reconciles()


def test_shortest_default_trip_costs_base_plus_service_fee() -> None:
    breakdown = calculate_breakdown(default_rule("bike"), distance_km=0, duration_min=10)
    assert breakdown.total_kobo == 140_000


def test_total_rounds_to_nearest_fifty_naira() -> None:
    assert round_to_increment(263_200, 5_000) == 265_000
    assert round_to_increment(262_400, 5_000) == 260_000
    breakdown = calculate_breakdown(default_rule("bike"), distance_km=11.2, duration_min=37)
    assert breakdown.total_kobo == 265_000
    assert breakdown.total_kobo % 5_000 == 0
    assert breakdown.rounding_adjustment_kobo == 1_800
    assert breakdown.reconciles()


@pytest.mark.parametrize("vehicle", ["bike", "car", "van"])
@pytest.mark.parametrize("distance_km", [0, 0.4, 3.3, 10.52, 24.75])
def test_breakdown_always_reconciles(vehicle: str, distance_km: float) -> None:
    breakdown = calculate_breakdown(
        default_rule(vehicle), distance_km=distance_km, duration_min=30
    )
    assert breakdown.reconciles()
    assert breakdown.total_kobo % 5_000 == 0


def test_fct_accepts_abuja_and_rejects_lagos() -> None:
    assert is_within_fct_bbox(9.0765, 7.3986)
    assert is_within_fct_bbox(*WUSE)
    assert is_within_fct_bbox(*GWARIMPA)
    assert not is_within_fct_bbox(*LAGOS)
    with pytest.raises(ValueError, match=r"We only operate within Abuja \(FCT\)\."):
        ensure_within_fct_bbox(*LAGOS)
    assert OUTSIDE_FCT_MESSAGE == "We only operate within Abuja (FCT)."


def test_wuse_to_gwarimpa_road_distance_is_sane() -> None:
    straight = haversine_km(*WUSE, *GWARIMPA)
    road = road_distance_km(*WUSE, *GWARIMPA)
    assert road > straight
    assert 10 <= road <= 16
    assert estimate_duration_min(road) >= 10


class _EmptyResult:
    def scalars(self) -> "_EmptyResult":
        return self

    def first(self) -> None:
        return None


class _StubSession:
    """No seeded service area and no price rules: defaults + bbox fallback."""

    async def execute(self, _statement: object) -> _EmptyResult:
        return _EmptyResult()


def test_quote_service_with_stub_session() -> None:
    service = PricingService(_StubSession())  # type: ignore[arg-type]
    quote = asyncio.run(
        service.get_quote(
            QuoteRequest(
                pickup_lat=WUSE[0],
                pickup_lng=WUSE[1],
                dropoff_lat=GWARIMPA[0],
                dropoff_lng=GWARIMPA[1],
                vehicle_type="bike",
                speed="standard",
            )
        )
    )
    assert 10 <= quote.distance_km <= 16
    assert set(quote.prices) == {"bike", "car", "van"}
    assert quote.selected_price_kobo == quote.prices["bike"]
    assert (
        quote.base_kobo
        + quote.distance_kobo
        + quote.time_kobo
        + quote.minimum_adjustment_kobo
        + quote.service_fee_kobo
        + quote.rounding_adjustment_kobo
        == quote.selected_price_kobo
    )


def test_quote_service_rejects_outside_fct_without_seeded_polygon() -> None:
    service = PricingService(_StubSession())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"We only operate within Abuja \(FCT\)\."):
        asyncio.run(
            service.get_quote(
                QuoteRequest(
                    pickup_lat=WUSE[0],
                    pickup_lng=WUSE[1],
                    dropoff_lat=LAGOS[0],
                    dropoff_lng=LAGOS[1],
                    vehicle_type="bike",
                    speed="standard",
                )
            )
        )


def test_quote_http_endpoint_with_stub_db() -> None:
    # Exercises routing, validation, and the response shape without Postgres:
    # the stub session means no seeded polygon and no price rules.
    from fastapi.testclient import TestClient

    from app.core.db import get_db
    from app.main import app

    async def stub_db():
        yield _StubSession()

    app.dependency_overrides[get_db] = stub_db
    try:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/v1/pricing/quotes",
            json={
                "pickup_lat": WUSE[0],
                "pickup_lng": WUSE[1],
                "dropoff_lat": GWARIMPA[0],
                "dropoff_lng": GWARIMPA[1],
                "vehicle_type": "bike",
                "speed": "standard",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["selected_price_kobo"] == body["prices"]["bike"]
        assert (
            body["base_kobo"]
            + body["distance_kobo"]
            + body["time_kobo"]
            + body["minimum_adjustment_kobo"]
            + body["service_fee_kobo"]
            + body["rounding_adjustment_kobo"]
            == body["selected_price_kobo"]
        )

        outside = client.post(
            "/v1/pricing/quotes",
            json={
                "pickup_lat": WUSE[0],
                "pickup_lng": WUSE[1],
                "dropoff_lat": LAGOS[0],
                "dropoff_lng": LAGOS[1],
                "vehicle_type": "bike",
                "speed": "standard",
            },
        )
        assert outside.status_code == 400
        assert outside.json()["detail"] == OUTSIDE_FCT_MESSAGE
    finally:
        app.dependency_overrides.pop(get_db, None)
