from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RouteFlow"
    environment: str = "development"
    secret_key: str = Field(..., min_length=32)
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    database_url: str
    redis_url: str

    termii_api_key: str | None = None
    termii_sender_id: str = "RouteFlow"

    paystack_secret_key: str | None = None
    paystack_public_key: str | None = None
    paystack_webhook_secret: str | None = None

    map_provider: str = "maplibre"
    map_api_key: str | None = None
    map_style_url: str | None = None

    s3_endpoint: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_bucket: str = "routeflow"
    s3_region: str = "us-east-1"

    fct_boundary_geojson: str | None = None

    matching_initial_radius_km: float = 3.0
    matching_expanded_radius_km: float = 5.0
    matching_max_radius_km: float = 8.0
    matching_request_timeout_seconds: int = 20
    matching_delivery_expiry_minutes: int = 3


    commission_percentage: float = 0.20
    courier_debt_limit_kobo: int = 50000

    price_base_kobo: int = 500
    price_per_km_kobo: int = 200
    price_per_min_kobo: int = 50
    price_service_fee_kobo: int = 100
    price_minimum_kobo: int = 800
    price_rounding_increment_kobo: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()