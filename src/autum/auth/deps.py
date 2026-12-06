from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional, Type

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..config import AutumSettings, get_settings
from ..database import get_db as default_get_db
from ..i18n import t
from ..security import (
    get_api_key_prefix,
    verify_access_token,
    verify_password,
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass
class AuthModelRegistry:
    user_model: Optional[Type[Any]] = None
    api_key_model: Optional[Type[Any]] = None
    refresh_token_model: Optional[Type[Any]] = None
    audit_log_model: Optional[Type[Any]] = None


_registry = AuthModelRegistry()


def configure_auth_models(
    *,
    user_model: Optional[Type[Any]] = None,
    api_key_model: Optional[Type[Any]] = None,
    refresh_token_model: Optional[Type[Any]] = None,
    audit_log_model: Optional[Type[Any]] = None,
) -> None:
    """Register the concrete SQLAlchemy models used by Autum auth dependencies."""
    _registry.user_model = user_model
    _registry.api_key_model = api_key_model
    _registry.refresh_token_model = refresh_token_model
    _registry.audit_log_model = audit_log_model


def get_auth_models() -> AuthModelRegistry:
    """Return the active auth model registry."""
    return _registry


def make_get_current_user(
    *,
    user_model: Optional[Type[Any]] = None,
    get_db: Callable[..., Any] = default_get_db,
    settings: Optional[AutumSettings] = None,
):
    """Build a FastAPI dependency that resolves and validates the current JWT user."""

    async def _get_current_user(
        db: Session = Depends(get_db),
        token: str = Depends(oauth2_scheme),
    ) -> Any:
        model = user_model or _registry.user_model
        if model is None:
            raise RuntimeError(
                "User model not configured. Call configure_auth_models() or create_app()."
            )

        credentials_exception = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=t("auth.credentials_invalid"),
            headers={"WWW-Authenticate": "Bearer"},
        )
        cfg = settings or get_settings()
        verified = verify_access_token(token, settings=cfg)
        if not verified:
            raise credentials_exception
        username, token_version = verified

        user = db.query(model).filter(model.username == username).first()
        if user is None or user.token_version != token_version:
            raise credentials_exception
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t("auth.account_disabled"),
            )
        return user

    return _get_current_user


get_current_user = make_get_current_user()


def require_role(*roles: str, current_user_dep: Callable[..., Any] = get_current_user):
    """Build a FastAPI dependency requiring ``current_user.role`` to be in ``roles``."""

    async def _require_role(current_user: Any = Depends(current_user_dep)) -> Any:
        if current_user.role not in roles:
            detail_key = (
                "auth.superadmin_only"
                if roles == ("superadmin",)
                else "auth.admin_only"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t(detail_key),
            )
        return current_user

    return _require_role


get_current_admin = require_role("admin", "superadmin")
get_current_superadmin = require_role("superadmin")


def make_get_user_by_api_key(
    *,
    api_key_model: Optional[Type[Any]] = None,
    get_db: Callable[..., Any] = default_get_db,
):
    """Build a FastAPI dependency that authenticates requests via ``X-API-Key``."""

    async def _get_user_by_api_key(
        db: Session = Depends(get_db),
        api_key: Optional[str] = Depends(api_key_header),
    ) -> Any:
        model = api_key_model or _registry.api_key_model
        if model is None:
            raise RuntimeError(
                "APIKey model not configured. Call configure_auth_models() or create_app()."
            )

        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=t("auth.api_key_missing"),
                headers={"WWW-Authenticate": "X-API-Key"},
            )

        try:
            prefix = get_api_key_prefix(api_key)
        except Exception:
            raise HTTPException(status_code=401, detail=t("auth.api_key_invalid_format"))

        db_keys = (
            db.query(model)
            .filter(
                model.prefix == prefix,
                model.revoked_at.is_(None),
            )
            .all()
        )

        now = datetime.utcnow()
        for db_key in db_keys:
            if db_key.expires_at is not None and db_key.expires_at <= now:
                continue
            if verify_password(api_key, db_key.hashed_key):
                if not db_key.user.is_active:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=t("auth.account_disabled"),
                    )
                db_key.last_used_at = now
                db.commit()
                return db_key.user

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=t("auth.api_key_invalid"),
            headers={"WWW-Authenticate": "X-API-Key"},
        )

    return _get_user_by_api_key


get_user_by_api_key = make_get_user_by_api_key()
