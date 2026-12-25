"""Application Configuration Settings via Pydantic Settings."""

import secrets
from typing import Any, List, Optional, Union
from pydantic import ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PRODUCTION_ENVIRONMENTS = {"production", "staging"}
MIN_PRODUCTION_SECRET_LENGTH = 32
MIN_SECRET_DISTINCT_CHARS = 10
KNOWN_INSECURE_SECRET_VALUES = {
    "rootguard_enterprise_super_secret_jwt_key_2026_change_in_production!",
    "dev-secret-key-rootguard-enterprise-2026",
    "secret",
    "changeme",
    "change-me",
    "change_me",
    "password",
    "default",
    "rootguard",
    "jwt_secret",
    "hmac_secret",
    "test-secret",
}
KNOWN_INSECURE_SECRET_SUBSTRINGS = (
    "change_in_production",
    "change-in-production",
    "changeme",
    "placeholder",
)
KNOWN_INSECURE_DB_PASSWORDS = {
    "rootguard_secret",
    "rootguard_dev_only_pw",
    "dev-local-postgres-password",
    "postgres",
    "password",
    "changeme",
    "change-me",
    "change_me",
    "default",
    "rootguard",
    "secret",
    "admin",
    "123456",
}
MIN_PRODUCTION_DB_PASSWORD_LENGTH = 12
MIN_DEMO_PASSWORD_LENGTH = 16
DEFAULT_DEV_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost",
    "http://127.0.0.1",
]


def is_production_like_environment(environment: Optional[str]) -> bool:
    """Return True when environment is production or staging (case-insensitive)."""
    return (environment or "development").strip().lower() in PRODUCTION_ENVIRONMENTS


def validate_secret_strength(secret_value: Optional[str], secret_name: str) -> str:
    """Validate that a cryptographic secret is explicitly configured and strong.

    Raises ValueError without ever interpolating or logging the secret value.
    """
    if secret_value is None or not isinstance(secret_value, str) or not secret_value.strip():
        raise ValueError(
            f"{secret_name} must be explicitly configured in production and staging environments."
        )

    trimmed = secret_value.strip()
    lowered = trimmed.lower()
    if lowered in KNOWN_INSECURE_SECRET_VALUES or any(
        marker in lowered for marker in KNOWN_INSECURE_SECRET_SUBSTRINGS
    ):
        raise ValueError(
            f"{secret_name} cannot use a known development default or placeholder value in production or staging."
        )

    if len(trimmed) < MIN_PRODUCTION_SECRET_LENGTH or len(set(trimmed)) < MIN_SECRET_DISTINCT_CHARS:
        raise ValueError(
            f"{secret_name} is too weak for production or staging "
            f"(requires at least {MIN_PRODUCTION_SECRET_LENGTH} characters and {MIN_SECRET_DISTINCT_CHARS} distinct characters)."
        )

    return trimmed


def validate_database_password_strength(password_value: Optional[str], field_name: str) -> str:
    """Validate database password in production/staging without exposing password text."""
    if password_value is None or not isinstance(password_value, str) or not password_value.strip():
        raise ValueError(
            f"{field_name} must be explicitly configured in production and staging environments."
        )

    trimmed = password_value.strip()
    lowered = trimmed.lower()
    if lowered in KNOWN_INSECURE_DB_PASSWORDS or any(
        marker in lowered for marker in KNOWN_INSECURE_SECRET_SUBSTRINGS
    ):
        raise ValueError(
            f"{field_name} cannot use a known development default or placeholder value in production or staging."
        )

    if len(trimmed) < MIN_PRODUCTION_DB_PASSWORD_LENGTH:
        raise ValueError(
            f"{field_name} is too weak for production or staging "
            f"(requires at least {MIN_PRODUCTION_DB_PASSWORD_LENGTH} characters)."
        )

    return trimmed


def normalize_database_url(raw_url: Optional[str]) -> Optional[str]:
    """Normalize legacy postgres:// URLs (e.g., Render) to postgresql+psycopg2:// without exposing credentials."""
    if raw_url is None:
        return None
    stripped = raw_url.strip()
    if not stripped:
        return ""
    if stripped.startswith("postgres://"):
        return "postgresql+psycopg2://" + stripped[len("postgres://"):]
    return stripped


def validate_demo_account_settings(cfg: "Settings") -> None:
    """Validate opt-in public demo account settings without ever exposing password text."""
    if not bool(getattr(cfg, "ENABLE_PUBLIC_DEMO_ACCOUNT", False)):
        return

    raw_email = getattr(cfg, "DEMO_USER_EMAIL", None)
    if raw_email is None or not isinstance(raw_email, str) or not raw_email.strip() or "@" not in raw_email:
        raise ValueError(
            "DEMO_USER_EMAIL must be explicitly configured with a valid email when ENABLE_PUBLIC_DEMO_ACCOUNT is enabled."
        )
    if raw_email.strip().lower() == "admin@rootguard.io":
        raise ValueError(
            "DEMO_USER_EMAIL cannot reuse the development administrator identity."
        )

    raw_password = getattr(cfg, "DEMO_USER_PASSWORD", None)
    if raw_password is None or not isinstance(raw_password, str) or not raw_password.strip():
        raise ValueError(
            "DEMO_USER_PASSWORD must be explicitly configured when ENABLE_PUBLIC_DEMO_ACCOUNT is enabled."
        )

    trimmed_pw = raw_password.strip()
    lowered_pw = trimmed_pw.lower()
    if (
        lowered_pw in KNOWN_INSECURE_DB_PASSWORDS
        or lowered_pw in KNOWN_INSECURE_SECRET_VALUES
        or any(marker in lowered_pw for marker in KNOWN_INSECURE_SECRET_SUBSTRINGS)
    ):
        raise ValueError(
            "DEMO_USER_PASSWORD cannot use a known development default or placeholder value."
        )

    if len(trimmed_pw) < MIN_DEMO_PASSWORD_LENGTH or len(set(trimmed_pw)) < MIN_SECRET_DISTINCT_CHARS:
        raise ValueError(
            f"DEMO_USER_PASSWORD is too weak (requires at least {MIN_DEMO_PASSWORD_LENGTH} characters "
            f"and {MIN_SECRET_DISTINCT_CHARS} distinct characters)."
        )


def validate_production_security(cfg: "Settings") -> None:
    """Enforce mandatory cryptographic secret and database credential configuration in production and staging."""
    validate_demo_account_settings(cfg)
    if not is_production_like_environment(cfg.ENVIRONMENT):
        return

    validate_secret_strength(cfg.SECRET_KEY, "SECRET_KEY")
    validate_secret_strength(cfg.GOVERNANCE_HMAC_SECRET, "GOVERNANCE_HMAC_SECRET")

    explicit_db_url = normalize_database_url(getattr(cfg, "DATABASE_URL", None)) or ""
    if explicit_db_url:
        from sqlalchemy.engine import make_url

        try:
            parsed = make_url(explicit_db_url)
        except Exception:
            raise ValueError(
                "DATABASE_URL is malformed and could not be parsed in production or staging."
            ) from None
        if not parsed.drivername.startswith("sqlite"):
            validate_database_password_strength(parsed.password, "DATABASE_URL")
    else:
        validate_database_password_strength(
            getattr(cfg, "POSTGRES_PASSWORD", None), "POSTGRES_PASSWORD"
        )


def _sanitize_validation_error(exc: ValidationError) -> ValidationError:
    """Rebuild ValidationError without raw secret/input values in str, repr, errors(), or json()."""
    line_errors: List[dict[str, Any]] = []
    for err in exc.errors(include_url=False, include_context=True, include_input=False):
        err_type = err.get("type", "value_error")
        loc = err.get("loc", ())
        msg = err.get("msg", "Invalid configuration value.")
        ctx = err.get("ctx")
        if err_type == "value_error":
            raw_err = ctx.get("error") if isinstance(ctx, dict) else None
            err_msg = str(raw_err) if raw_err is not None else msg.removeprefix("Value error, ")
            line_errors.append(
                {
                    "type": "value_error",
                    "loc": loc,
                    "input": "[REDACTED]",
                    "ctx": {"error": err_msg},
                }
            )
        else:
            detail: dict[str, Any] = {"type": err_type, "loc": loc, "input": "[REDACTED]"}
            if ctx:
                detail["ctx"] = {
                    k: ("[REDACTED]" if isinstance(v, str) and len(v) > 64 else v)
                    for k, v in ctx.items()
                }
            line_errors.append(detail)
    try:
        return ValidationError.from_exception_data(exc.title, line_errors, hide_input=True)
    except Exception:
        fallback_errors = [
            {
                "type": "value_error",
                "loc": err.get("loc", ()),
                "input": "[REDACTED]",
                "ctx": {"error": str(err.get("msg", "Invalid configuration value.")).removeprefix("Value error, ")},
            }
            for err in exc.errors(include_url=False, include_context=False, include_input=False)
        ]
        return ValidationError.from_exception_data(exc.title, fallback_errors, hide_input=True)


class Settings(BaseSettings):
    def __init__(self, **values: Any) -> None:
        try:
            super().__init__(**values)
        except ValidationError as exc:
            raise _sanitize_validation_error(exc) from None
    PROJECT_NAME: str = "RootGuard Enterprise API"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"

    # Security & JWT Settings
    SECRET_KEY: Optional[str] = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    GOVERNANCE_HMAC_SECRET: Optional[str] = None
    ENVIRONMENT: str = "development"
    FORWARDED_ALLOW_IPS: str = "127.0.0.1"
    TRUST_X_FORWARDED_PROTO: bool = False
    ALLOW_PUBLIC_REGISTRATION: Optional[bool] = None
    ENABLE_PUBLIC_DEMO_ACCOUNT: bool = False
    DEMO_USER_EMAIL: Optional[str] = None
    DEMO_USER_PASSWORD: Optional[str] = None
    ENABLE_LOGIN_RATE_LIMIT: Optional[bool] = None
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60
    LOGIN_RATE_LIMIT_MAX_BUCKETS: int = 4096

    @model_validator(mode="after")
    def validate_and_initialize_security(self) -> "Settings":
        from sqlalchemy.engine import URL

        prod_like = is_production_like_environment(self.ENVIRONMENT)
        if self.ALLOW_PUBLIC_REGISTRATION is None:
            self.ALLOW_PUBLIC_REGISTRATION = not prod_like
        if self.ENABLE_LOGIN_RATE_LIMIT is None:
            self.ENABLE_LOGIN_RATE_LIMIT = prod_like

        validate_demo_account_settings(self)

        if prod_like:
            validate_production_security(self)
            # Production/staging must never implicitly trust localhost CORS defaults;
            # same-origin Nginx deployments require no cross-origin entries unless explicitly set.
            if self.BACKEND_CORS_ORIGINS is None or "BACKEND_CORS_ORIGINS" not in self.model_fields_set:
                self.BACKEND_CORS_ORIGINS = []
        else:
            if not self.SECRET_KEY or not self.SECRET_KEY.strip():
                # Development/test ephemeral process secret avoids shipping any hardcoded JWT fallback
                self.SECRET_KEY = secrets.token_urlsafe(48)
            if not self.DATABASE_URL and (
                not self.POSTGRES_PASSWORD or not self.POSTGRES_PASSWORD.strip()
            ):
                self.POSTGRES_PASSWORD = "dev-local-postgres-password"
            if self.BACKEND_CORS_ORIGINS is None:
                self.BACKEND_CORS_ORIGINS = list(DEFAULT_DEV_CORS_ORIGINS)

        if not self.DATABASE_URL or not self.DATABASE_URL.strip():
            self.DATABASE_URL = URL.create(
                drivername="postgresql+psycopg2",
                username=self.POSTGRES_USER,
                password=self.POSTGRES_PASSWORD,
                host=self.POSTGRES_SERVER,
                port=self.POSTGRES_PORT,
                database=self.POSTGRES_DB,
            ).render_as_string(hide_password=False)
        else:
            self.DATABASE_URL = normalize_database_url(self.DATABASE_URL)

        cleaned_origins: List[str] = []
        for origin in self.BACKEND_CORS_ORIGINS:
            norm = str(origin).strip().rstrip("/")
            if not norm:
                continue
            if "*" in norm:
                raise ValueError(
                    "Wildcard CORS origins are prohibited when allow_credentials=True is enabled."
                )
            if not (norm.startswith("http://") or norm.startswith("https://")):
                raise ValueError(
                    f"CORS origin '{norm}' must include an explicit http:// or https:// scheme."
                )
            cleaned_origins.append(norm)
        self.BACKEND_CORS_ORIGINS = cleaned_origins
        return self

    def get_alembic_database_url(self) -> str:
        """Return DATABASE_URL escaped for Alembic ConfigParser interpolation (`%` -> `%%`)."""
        return (self.DATABASE_URL or "").replace("%", "%%")

    # CORS Configuration
    BACKEND_CORS_ORIGINS: Optional[List[str]] = None

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str], None]) -> Optional[List[str]]:
        if v is None:
            return None
        if isinstance(v, str):
            stripped = v.strip()
            if not stripped:
                return None
            if stripped.startswith("[") and stripped.endswith("]"):
                import json
                return json.loads(stripped)
            return [i.strip() for i in stripped.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        raise ValueError(v)

    # Database Settings (single source of truth via DATABASE_URL or POSTGRES_* components)
    POSTGRES_SERVER: str = "db"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: Optional[str] = None
    POSTGRES_DB: str = "rootguard_enterprise"
    POSTGRES_PORT: int = 5432
    DATABASE_URL: Optional[str] = None

    # Redis & Async Worker Settings
    REDIS_URL: str = "redis://localhost:6379/0"
    ENABLE_ASYNC_WORKERS: bool = False
    REDIS_CONNECT_TIMEOUT_SECONDS: float = 2.0
    REDIS_SOCKET_TIMEOUT_SECONDS: float = 5.0
    MAX_TELEMETRY_QUEUE_DEPTH: int = 10000
    WORKER_HEARTBEAT_KEY_PREFIX: str = "rootguard:worker:heartbeat"
    WORKER_HEARTBEAT_TTL_SECONDS: int = 45
    WORKER_HEARTBEAT_INTERVAL_SECONDS: int = 15
    WORKER_WATCHDOG_INTERVAL_SECONDS: int = 60
    WORKER_STARTUP_MAX_ATTEMPTS: int = 5
    WORKER_STARTUP_RETRY_BASE_SECONDS: float = 0.5
    REQUIRE_ACTIVE_WORKER_FOR_INGEST: bool = False
    ENABLE_SHARED_HEALTH_ACCUMULATOR: bool = False
    REMEDIATION_VERIFICATION_WINDOW_SECONDS: int = 120
    # Conservative defaults derived from TelemetryNormalizerService contract (each single-request
    # event defaults to request_count=1; aggregate buckets carry explicit request_count >= 1).
    # Requiring >= 3 independent in-window observations AND >= 3 represented requests prevents
    # one transient probe or single bucket from resolving an incident.
    REMEDIATION_VERIFICATION_MIN_SAMPLES: int = 3
    REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME: int = 3
    REMEDIATION_RECONCILIATION_INTERVAL_SECONDS: int = 15
    REMEDIATION_RECONCILIATION_BATCH_SIZE: int = 25
    REMEDIATION_PENDING_STALE_SECONDS: int = 300
    REMEDIATION_EXECUTING_STALE_SECONDS: int = 300

    @field_validator("REMEDIATION_VERIFICATION_WINDOW_SECONDS")
    @classmethod
    def validate_remediation_verification_window(cls, v: int) -> int:
        if v < 1 or v > 3600:
            raise ValueError(
                "REMEDIATION_VERIFICATION_WINDOW_SECONDS must be between 1 and 3600 seconds."
            )
        return v

    @field_validator("REMEDIATION_VERIFICATION_MIN_SAMPLES")
    @classmethod
    def validate_remediation_verification_min_samples(cls, v: int) -> int:
        if v < 1 or v > 1000:
            raise ValueError(
                "REMEDIATION_VERIFICATION_MIN_SAMPLES must be between 1 and 1000."
            )
        return v

    @field_validator("REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME")
    @classmethod
    def validate_remediation_verification_min_request_volume(cls, v: int) -> int:
        if v < 1 or v > 1000000:
            raise ValueError(
                "REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME must be between 1 and 1000000."
            )
        return v

    @field_validator("REMEDIATION_RECONCILIATION_INTERVAL_SECONDS")
    @classmethod
    def validate_remediation_reconciliation_interval(cls, v: int) -> int:
        if v < 1 or v > 3600:
            raise ValueError(
                "REMEDIATION_RECONCILIATION_INTERVAL_SECONDS must be between 1 and 3600 seconds."
            )
        return v

    @field_validator("REMEDIATION_RECONCILIATION_BATCH_SIZE")
    @classmethod
    def validate_remediation_reconciliation_batch_size(cls, v: int) -> int:
        if v < 1 or v > 500:
            raise ValueError(
                "REMEDIATION_RECONCILIATION_BATCH_SIZE must be between 1 and 500."
            )
        return v

    @field_validator("REMEDIATION_PENDING_STALE_SECONDS")
    @classmethod
    def validate_remediation_pending_stale_seconds(cls, v: int) -> int:
        if v < 1 or v > 86400:
            raise ValueError(
                "REMEDIATION_PENDING_STALE_SECONDS must be between 1 and 86400 seconds."
            )
        return v

    @field_validator("REMEDIATION_EXECUTING_STALE_SECONDS")
    @classmethod
    def validate_remediation_executing_stale_seconds(cls, v: int) -> int:
        if v < 1 or v > 86400:
            raise ValueError(
                "REMEDIATION_EXECUTING_STALE_SECONDS must be between 1 and 86400 seconds."
            )
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )


settings = Settings()
