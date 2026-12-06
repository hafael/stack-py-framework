import pytest

from autum.config import (
    DEFAULT_SECRET_KEY,
    AutumSettings,
    configure_settings,
    get_settings,
)


def test_autum_settings_defaults_and_subclassing():
    class AppSettings(AutumSettings):
        CUSTOM_FLAG: bool = True

    cfg = AppSettings(ENV="development", DOMAIN="localhost")
    assert cfg.CUSTOM_FLAG is True
    assert cfg.FRONTEND_URL == "http://localhost:5173"
    assert cfg.ENABLE_DOCS is True
    assert cfg.COOKIE_SECURE is False


def test_autum_settings_production_computed_defaults():
    cfg = AutumSettings(
        ENV="production",
        DOMAIN="example.com",
        SECRET_KEY="x" * 32,
        ADMIN_PASSWORD="strong-admin-password",
        SUPERADMIN_PASSWORD="strong-super-password",
    )
    assert cfg.FRONTEND_URL == "https://example.com"
    assert cfg.ENABLE_DOCS is False
    assert cfg.COOKIE_SECURE is True
    cfg.validate_security()


def test_validate_security_rejects_weak_production_config():
    prod_default = AutumSettings(ENV="production", SECRET_KEY=DEFAULT_SECRET_KEY)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        prod_default.validate_security()

    prod_short = AutumSettings(ENV="production", SECRET_KEY="short-key")
    with pytest.raises(RuntimeError, match="at least 32"):
        prod_short.validate_security()

    prod_default_admin = AutumSettings(
        ENV="production",
        SECRET_KEY="a" * 32,
        ADMIN_PASSWORD="admin",
    )
    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        prod_default_admin.validate_security()


def test_configure_and_get_settings():
    custom = AutumSettings(PROJECT_NAME="Custom App")
    configure_settings(custom)
    try:
        assert get_settings().PROJECT_NAME == "Custom App"
    finally:
        configure_settings(None)
