from fastapi import APIRouter
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer
from sqlalchemy.orm import declarative_base

from autum import AutumSettings, create_app, init_db, reset_db
from autum.auth import (
    AbstractUserMixin,
    APIKeyMixin,
    AuditLogMixin,
    RefreshTokenMixin,
    create_default_auth_models,
)
from autum.migrations import FRAMEWORK_MIGRATIONS_DIR, get_version_locations


def test_migrations_locations_helper(tmp_path):
    assert FRAMEWORK_MIGRATIONS_DIR.exists()
    files = list(FRAMEWORK_MIGRATIONS_DIR.glob("autum_*.py"))
    assert len(files) >= 6

    locs = get_version_locations(tmp_path / "versions")
    assert str(FRAMEWORK_MIGRATIONS_DIR) in locs
    assert str(tmp_path / "versions") in locs


def test_create_app_end_to_end_with_custom_user_mixin(tmp_path):
    LocalBase = declarative_base()

    class CustomUser(AbstractUserMixin, LocalBase):
        __tablename__ = "users"
        tenant_id = Column(Integer, nullable=True, default=1)

    class APIKey(APIKeyMixin, LocalBase):
        __tablename__ = "api_keys"
        __user_model__ = "CustomUser"

    class RefreshToken(RefreshTokenMixin, LocalBase):
        __tablename__ = "refresh_tokens"
        __user_model__ = "CustomUser"

    class AuditLog(AuditLogMixin, LocalBase):
        __tablename__ = "audit_logs"

    extra_router = APIRouter(prefix="/custom", tags=["Custom"])

    @extra_router.get("/hello")
    def custom_hello():
        return {"hello": "world"}

    db_file = tmp_path / "app.db"
    cfg = AutumSettings(
        ENV="development",
        PROJECT_NAME="Autum Test App",
        SECRET_KEY="test-secret-key-with-more-than-32-bytes",
        DATABASE_URL=f"sqlite:///{db_file}",
        LOG_TO_FILE=False,
        RATE_LIMIT_ENABLED=False,
    )

    engine, _ = init_db(cfg.DATABASE_URL)
    try:
        LocalBase.metadata.create_all(bind=engine)
        app = create_app(
            settings=cfg,
            user_model=CustomUser,
            api_key_model=APIKey,
            refresh_token_model=RefreshToken,
            audit_log_model=AuditLog,
            routers=[extra_router],
            configure_logs=False,
        )
        client = TestClient(app)

        # System endpoints + security headers
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "db": "connected"}
        assert "X-Request-ID" in health.headers
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert "Content-Security-Policy" in health.headers

        locales = client.get("/locales")
        assert locales.status_code == 200
        assert locales.json()["default"] == "en"

        assert client.get("/custom/hello").json() == {"hello": "world"}

        # Register, login, /auth/me, /auth/refresh, /auth/logout
        reg = client.post(
            "/auth/register",
            json={
                "username": "alice_dev",
                "email": "alice@example.com",
                "password": "Password123",
            },
        )
        assert reg.status_code == 200

        login = client.post(
            "/auth/login",
            data={"username": "alice_dev", "password": "Password123"},
        )
        assert login.status_code == 200
        tokens = login.json()
        assert "access_token" in tokens
        assert "refresh_token" in tokens

        me = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["username"] == "alice_dev"

        # API Key + /api/v1/ping
        key_resp = client.post(
            "/auth/api-keys",
            json={"name": "CI Key"},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert key_resp.status_code == 200
        raw_key = key_resp.json()["raw_key"]

        ping = client.get("/api/v1/ping", headers={"X-API-Key": raw_key})
        assert ping.status_code == 200
        assert ping.json()["authenticated_as"] == "alice_dev"

        # Frontend log ingestion
        log_resp = client.post(
            "/logs/frontend",
            json={"level": "INFO", "message": "Page loaded"},
        )
        assert log_resp.status_code == 202
    finally:
        reset_db()


def test_create_default_auth_models_helper():
    LocalBase = declarative_base()
    User, APIKey, RefreshToken, AuditLog = create_default_auth_models(LocalBase)
    assert User.__tablename__ == "users"
    assert APIKey.__tablename__ == "api_keys"
    assert RefreshToken.__tablename__ == "refresh_tokens"
    assert AuditLog.__tablename__ == "audit_logs"
