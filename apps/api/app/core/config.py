import logging
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
_PLACEHOLDER_SECRET_MARKERS = (
    "your-super-secret",
    "change-me",
    "changeme",
    "placeholder",
    "test-only",
    "example-secret",
)
_DEFAULT_DB_PASSWORDS = {"routeflow", "postgres", "password", "admin", "changeme"}
MIN_SECRET_KEY_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RouteFlow"
    environment: str = "development"
    secret_key: str = ""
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

    # Comma-separated browser origins allowed by CORS, e.g.
    # "https://app.routeflow.example,https://admin.routeflow.example".
    # Unset means localhost defaults in development and a boot refusal
    # in production. Wildcards are always rejected: credentials (the
    # refresh cookie) are allowed, so origins must be explicit.
    cors_origins: str | None = None
    # Only enable behind a trusted reverse proxy that overwrites
    # X-Forwarded-For. With no proxy, clients can spoof that header to
    # dodge IP rate limits.
    trust_proxy: bool = False

    # Rate limits (fixed windows; see app/core/rate_limit.py).
    rate_limit_otp_request_per_hour: int = Field(default=10, ge=1)
    rate_limit_otp_verify_per_hour: int = Field(default=30, ge=1)
    rate_limit_quote_per_minute: int = Field(default=60, ge=1)
    rate_limit_payment_initialize_per_hour: int = Field(default=20, ge=1)
    rate_limit_upload_per_hour: int = Field(default=30, ge=1)
    rate_limit_webhook_per_minute: int = Field(default=600, ge=1)
    rate_limit_admin_mutation_per_minute: int = Field(default=120, ge=1)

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


def parse_cors_origins(settings: Settings) -> list[str]:
    """Explicit CORS origins; localhost defaults only outside production."""
    raw = (settings.cors_origins or "").strip()
    if not raw:
        if settings.environment == "production":
            return []
        return list(DEFAULT_CORS_ORIGINS)
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip().rstrip("/")
        if not origin:
            continue
        if origin == "*":
            raise ValueError(
                "CORS_ORIGINS must list explicit origins, not '*', "
                "because credentialed requests are allowed."
            )
        parsed = urlparse(origin)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                f"CORS origin {origin!r} is not a valid http(s) origin "
                "(scheme and host only, no path)."
            )
        if origin not in origins:
            origins.append(origin)
    return origins


def production_config_problems(settings: Settings) -> tuple[list[str], list[str]]:
    """(errors, warnings) for boot-time config safety. Never includes
    secret values, only which setting is wrong."""
    errors: list[str] = []
    warnings: list[str] = []

    secret = settings.secret_key or ""
    if len(secret) < MIN_SECRET_KEY_LENGTH:
        errors.append(
            f"SECRET_KEY is missing or shorter than {MIN_SECRET_KEY_LENGTH} "
            "characters."
        )
    elif settings.environment == "production" and any(
        marker in secret.lower() for marker in _PLACEHOLDER_SECRET_MARKERS
    ):
        errors.append("SECRET_KEY still looks like a placeholder/example value.")

    cors_invalid = False
    try:
        origins = parse_cors_origins(settings)
    except ValueError as exc:
        errors.append(str(exc))
        origins = []
        cors_invalid = True
    if settings.environment == "production" and not origins and not cors_invalid:
        errors.append(
            "CORS_ORIGINS is not set. List the production web origin(s) "
            "explicitly, for example https://app.example.com."
        )

    if settings.environment == "production":
        db = urlparse(settings.database_url or "")
        password = (db.password or "").lower()
        if password and (password in _DEFAULT_DB_PASSWORDS or password == db.username):
            errors.append(
                "DATABASE_URL uses a default/example password. "
                "Set a unique database password."
            )
        if not settings.termii_api_key:
            warnings.append(
                "TERMII_API_KEY is not set; OTP sign-in will fail in production."
            )
        if not settings.paystack_secret_key:
            warnings.append(
                "PAYSTACK_SECRET_KEY is not set; card checkout and online "
                "remittance will fail plainly, COD still works."
            )
        if not (settings.s3_access_key and settings.s3_secret_key):
            warnings.append(
                "S3 credentials are not both set; photo/document uploads "
                "will be refused in production."
            )
        public = urlparse(settings.public_web_url or "")
        if public.hostname in ("localhost", "127.0.0.1") or public.scheme != "https":
            warnings.append(
                "PUBLIC_WEB_URL is not a public https origin; Paystack "
                "callback redirects will not reach real customers."
            )
    return errors, warnings


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    errors, warnings = production_config_problems(settings)
    if errors:
        raise RuntimeError(
            "Refusing to start with unsafe configuration:\n- "
            + "\n- ".join(errors)
        )
    for warning in warnings:
        logger.warning("config: %s", warning)
    return settings
