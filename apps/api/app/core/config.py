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
    # Optional override only. Paystack signs webhooks with the secret key;
    # leave this empty unless operations deliberately rotates a separate
    # webhook secret. Webhooks are rejected when neither is configured.
    paystack_webhook_secret: str | None = None
    # Browser origin Paystack returns to after checkout.
    public_web_url: str = "http://localhost:3000"

    map_provider: str = "maplibre"
    map_api_key: str | None = None
    map_style_url: str | None = None

    s3_endpoint: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_bucket: str = "routeflow"
    s3_region: str = "us-east-1"
    # Local photo storage for development only, used when no S3
    # credentials are set. Production refuses uploads without S3.
    upload_dir: str = "uploads"

    fct_boundary_geojson: str | None = None

    matching_initial_radius_km: float = 3.0
    matching_expanded_radius_km: float = 5.0
    matching_max_radius_km: float = 8.0
    matching_request_timeout_seconds: int = 20
    # How long an unaccepted request stays open for riders. Scheduled
    # deliveries get this window after their pickup time.
    matching_delivery_expiry_minutes: int = 15
    # Scheduled deliveries appear to riders this many minutes before pickup.
    matching_scheduled_lead_minutes: int = 60


    # Placeholder commission: 2000 basis points = 20%. The owner has not
    # set a final rate; change COMMISSION_BPS in the environment. Applied
    # to the delivery price estimate excluding the service fee.
    commission_bps: int = Field(default=2000, ge=0, le=10000)
    # Placeholder COD debt ceiling (₦20,000). A courier whose wallet is
    # below -limit cannot go online or accept until they remit.
    courier_debt_limit_kobo: int = Field(default=2_000_000, ge=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
