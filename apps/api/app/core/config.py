import logging
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
# Hosted environments serve the web app and API from different origins,
# so localhost CORS defaults are useless there and explicit origins are
# required at boot. Development/test keep the localhost defaults.
HOSTED_ENVIRONMENTS = ("staging", "production")
# Environments where developer conveniences are allowed: OTP codes in
# the API log instead of SMS, and uploads on local disk. Anything else
# (including a typo) fails safe like production.
DEV_CONVENIENCE_ENVIRONMENTS = ("development", "staging", "test")
COOKIE_SAMESITE_VALUES = ("lax", "none", "strict")
# libpq sslmode values asyncpg understands as its `ssl` parameter.
_ASYNCPG_SSL_MODES = ("disable", "prefer", "require", "verify-ca", "verify-full")


def normalize_database_url(url: str) -> str:
    """Make a hosted Postgres URL usable by the asyncpg driver.

    Render (and most hosts) supply ``postgres://`` or ``postgresql://``
    connection strings, which SQLAlchemy would hand to the sync psycopg2
    driver. Rewrite the scheme to ``postgresql+asyncpg://`` and translate
    libpq's ``sslmode`` query parameter to asyncpg's ``ssl``. Other query
    parameters and the credentials/host part are preserved exactly.
    Non-Postgres URLs pass through untouched.
    """
    if not url:
        return url
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql", "postgresql+asyncpg"):
        return url
    params = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            if value in _ASYNCPG_SSL_MODES:
                params.append(("ssl", value))
            # Unknown sslmode values are dropped rather than passed to
            # asyncpg, which would reject the whole connection.
        else:
            params.append((key, value))
    return urlunsplit(
        (
            "postgresql+asyncpg",
            parts.netloc,
            parts.path,
            urlencode(params),
            parts.fragment,
        )
    )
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
    # Refresh-cookie SameSite policy. "lax" fits local development and
    # same-site production domains. When web and API live on different
    # sites (e.g. two *.onrender.com subdomains in staging) the browser
    # only sends the cookie cross-site with "none", which also forces
    # Secure. See app/core/security.py.
    cookie_samesite: str = "lax"
    # First-boot admin for hosts with no shell (Render free tier): when
    # set, startup creates an admin with this phone if no user has it.
    # An existing customer/courier is never promoted. Remove both
    # variables after the first successful admin sign-in.
    bootstrap_admin_phone: str | None = None
    bootstrap_admin_name: str | None = None
    # Seed the bundled approximate FCT polygon into PostGIS on startup
    # (idempotent). The same polygon is checked in code until seeded,
    # so this is belt-and-braces for hosted staging.
    seed_fct_polygon: bool = False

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

    @field_validator("database_url", mode="after")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("cookie_samesite", mode="after")
    @classmethod
    def _validate_cookie_samesite(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in COOKIE_SAMESITE_VALUES:
            raise ValueError(
                "COOKIE_SAMESITE must be one of: "
                + ", ".join(COOKIE_SAMESITE_VALUES)
                + "."
            )
        return normalized

    @field_validator(
        "termii_api_key",
        "paystack_secret_key",
        "paystack_public_key",
        "paystack_webhook_secret",
        "map_api_key",
        "map_style_url",
        "s3_endpoint",
        "s3_access_key",
        "s3_secret_key",
        "fct_boundary_geojson",
        "bootstrap_admin_phone",
        "bootstrap_admin_name",
        "cors_origins",
        mode="after",
    )
    @classmethod
    def _blank_optional_is_unset(cls, value: str | None) -> str | None:
        # Hosted dashboards (Render sync:false prompts) leave unset
        # variables as empty strings. An empty optional setting must
        # behave as unset, not as a configured empty credential.
        if value is not None and not value.strip():
            return None
        return value

    @field_validator("termii_sender_id", "public_web_url", "s3_bucket", "s3_region", mode="after")
    @classmethod
    def _blank_defaulted_keeps_default(cls, value: str, info: ValidationInfo) -> str:
        defaults = {
            "termii_sender_id": "RouteFlow",
            "public_web_url": "http://localhost:3000",
            "s3_bucket": "routeflow",
            "s3_region": "us-east-1",
        }
        if not (value or "").strip():
            return defaults[info.field_name]
        return value


def parse_cors_origins(settings: Settings) -> list[str]:
    """Explicit CORS origins; localhost defaults only in development."""
    raw = (settings.cors_origins or "").strip()
    if not raw:
        if settings.environment in HOSTED_ENVIRONMENTS:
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
    if settings.environment in HOSTED_ENVIRONMENTS and not origins and not cors_invalid:
        errors.append(
            "CORS_ORIGINS is not set. List the web origin(s) explicitly, "
            "for example https://routeflow-web.onrender.com in staging or "
            "https://app.example.com in production. Localhost defaults "
            "only apply in development."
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
    warnings.extend(_staging_warnings(settings))
    return errors, warnings


def _staging_warnings(settings: Settings) -> list[str]:
    if settings.environment != "staging":
        return []
    warnings = []
    if not settings.termii_api_key:
        warnings.append(
            "Staging without TERMII_API_KEY: OTP codes are printed "
            "to the API log instead of sent by SMS. Anyone with log "
            "access can sign in as any number — test data only."
        )
    if not (settings.s3_access_key and settings.s3_secret_key):
        warnings.append(
            "Staging without S3 credentials: photos/documents go to "
            "local disk and are lost on restart or redeploy."
        )
    return warnings


def startup_summary(settings: Settings) -> str:
    """One log line describing the deployment mode. No secret values."""
    if settings.termii_api_key:
        sms_mode = "termii"
    elif settings.environment in DEV_CONVENIENCE_ENVIRONMENTS:
        sms_mode = "dev-log (codes printed to API log)"
    else:
        sms_mode = "unconfigured (OTP requests will fail)"
    if settings.s3_access_key and settings.s3_secret_key:
        storage_mode = "s3"
    elif settings.environment in DEV_CONVENIENCE_ENVIRONMENTS:
        storage_mode = "local-ephemeral (lost on restart/redeploy)"
    else:
        storage_mode = "unconfigured (uploads refused)"
    paystack_mode = "configured" if settings.paystack_secret_key else "not configured"
    return (
        f"environment={settings.environment} sms={sms_mode} "
        f"storage={storage_mode} paystack={paystack_mode} "
        f"cookie_samesite={settings.cookie_samesite}"
    )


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
