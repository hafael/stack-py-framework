import logging
from typing import Optional

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("autum.config")

DEFAULT_SECRET_KEY = "sua_chave_secreta_super_segura"


class AutumSettings(BaseSettings):
    """Base configuration for Autum applications using pydantic-settings.

    Applications should subclass ``AutumSettings`` to override defaults or add
    domain-specific settings without triggering side effects at import time.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    ENV: str = "development"
    PROJECT_NAME: str = "App Boilerplate"
    DOMAIN: str = "localhost"
    FRONTEND_URL: Optional[str] = None
    ENABLE_DOCS: Optional[bool] = None
    ALLOWED_HOSTS: str = "*"
    CORS_ORIGINS: str = ""
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REFRESH_TOKEN_REMEMBER_DAYS: int = 30
    REFRESH_COOKIE_NAME: str = "autum_refresh_token"
    CSRF_COOKIE_NAME: str = "autum_csrf_token"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"
    COOKIE_SECURE: Optional[bool] = None
    COOKIE_SAMESITE: str = "lax"
    REQUIRE_EMAIL_VERIFICATION: bool = False
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_MAX_REQUESTS: int = 20
    RATE_LIMIT_AUTH_WINDOW_SECONDS: int = 60
    RATE_LIMIT_LOGS_MAX_REQUESTS: int = 60
    RATE_LIMIT_LOGS_WINDOW_SECONDS: int = 60
    RATE_LIMIT_API_MAX_REQUESTS: int = 120
    RATE_LIMIT_API_WINDOW_SECONDS: int = 60
    TRUSTED_PROXIES: str = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    MAX_API_KEYS_PER_USER: int = 10
    ACCOUNT_LOCKOUT_ENABLED: bool = True
    ACCOUNT_LOCKOUT_MAX_ATTEMPTS: int = 5
    ACCOUNT_LOCKOUT_WINDOW_SECONDS: int = 300
    ACCOUNT_LOCKOUT_DURATION_SECONDS: int = 300
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "onboarding@resend.dev"
    ADMIN_PASSWORD: str = "admin"
    SUPERADMIN_PASSWORD: str = "superadmin"

    # Storage
    STORAGE_DRIVER: str = "local"
    STORAGE_LOCAL_DIR: str = "uploads"
    STORAGE_LOCAL_BASE_URL: str = "/static"
    STORAGE_S3_BUCKET: str = ""
    STORAGE_S3_REGION: str = "us-east-1"
    STORAGE_S3_ENDPOINT_URL: str = ""
    STORAGE_S3_PUBLIC_URL: str = ""
    STORAGE_GCS_BUCKET: str = ""
    STORAGE_GCS_PUBLIC_URL: str = ""

    # Observability
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    LOG_DIR: str = "logs"
    LOG_TO_FILE: bool = True
    LOG_BACKUP_COUNT: int = 14
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    # Async Queue / Redis (optional)
    REDIS_URL: str = ""

    # Database
    DATABASE_URL: str = "postgresql://admin:secret@db:5432/autum_appname_db"

    @model_validator(mode="after")
    def _apply_computed_defaults(self) -> "AutumSettings":
        if not self.FRONTEND_URL:
            self.FRONTEND_URL = (
                "http://localhost:5173"
                if self.DOMAIN == "localhost"
                else f"https://{self.DOMAIN}"
            )
        if self.ENABLE_DOCS is None:
            self.ENABLE_DOCS = self.ENV.lower() != "production"
        if self.COOKIE_SECURE is None:
            self.COOKIE_SECURE = self.ENV.lower() == "production"
        return self

    def validate_security(self) -> None:
        """Validate security-sensitive configuration values.

        Raises ``RuntimeError`` in production when default or weak credentials
        are detected. Logs a warning in non-production environments.
        """
        is_prod = self.ENV.lower() == "production"
        is_default_secret = not self.SECRET_KEY or self.SECRET_KEY == DEFAULT_SECRET_KEY
        if is_default_secret:
            if is_prod:
                raise RuntimeError(
                    "SECRET_KEY must be configured with a secure value in production!"
                )
            logger.warning("Using default SECRET_KEY; configure a secure value in .env")
            return

        if is_prod:
            if len(self.SECRET_KEY) < 32:
                raise RuntimeError(
                    "SECRET_KEY must be at least 32 characters long in production!"
                )
            if self.ADMIN_PASSWORD in ("", "admin") or self.SUPERADMIN_PASSWORD in (
                "",
                "superadmin",
            ):
                raise RuntimeError(
                    "Default ADMIN_PASSWORD and SUPERADMIN_PASSWORD must be changed in production!"
                )


_active_settings: Optional[AutumSettings] = None


def configure_settings(settings: Optional[AutumSettings]) -> None:
    """Set or clear the active global AutumSettings instance."""
    global _active_settings
    _active_settings = settings


def get_settings() -> AutumSettings:
    """Return the active AutumSettings instance, lazily creating one if needed."""
    global _active_settings
    if _active_settings is None:
        _active_settings = AutumSettings()
    return _active_settings
