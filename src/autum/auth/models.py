from datetime import datetime
from typing import Type

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    false,
    true,
)
from sqlalchemy.orm import declared_attr, relationship


class AbstractUserMixin:
    """Reusable SQLAlchemy mixin for Autum user accounts.

    Subclasses can add custom columns (e.g. ``tenant_id``, ``plan_id``) and
    override ``__tablename__``, ``__api_key_model__``, or ``__refresh_token_model__``
    if they rename the related models.
    """

    __api_key_model__: str = "APIKey"
    __refresh_token_model__: str = "RefreshToken"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)

    full_name = Column(String(255), nullable=True)
    avatar_url = Column(String(500), nullable=True)

    city = Column(String(120), nullable=True)
    state = Column(String(120), nullable=True)
    language = Column(String(16), default="en", server_default="en", nullable=False)
    is_verified = Column(Boolean, default=False, server_default=false(), nullable=False)
    email_verified_at = Column(DateTime, nullable=True)
    last_login = Column(DateTime, nullable=True)

    role = Column(String(32), default="user")
    is_active = Column(Boolean, default=True, server_default=true(), nullable=False)
    token_version = Column(Integer, default=0, server_default="0", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    @declared_attr
    def api_keys(cls):
        return relationship(
            cls.__api_key_model__, back_populates="user", cascade="all, delete-orphan"
        )

    @declared_attr
    def refresh_tokens(cls):
        return relationship(
            cls.__refresh_token_model__,
            back_populates="user",
            cascade="all, delete-orphan",
        )


class APIKeyMixin:
    """Reusable SQLAlchemy mixin for API keys bound to a user model."""

    __user_tablename__: str = "users"
    __user_model__: str = "User"

    id = Column(Integer, primary_key=True, index=True)

    @declared_attr
    def user_id(cls):
        return Column(
            Integer, ForeignKey(f"{cls.__user_tablename__}.id"), nullable=False
        )

    name = Column(String(100), nullable=False)
    prefix = Column(String(16), nullable=False)
    hashed_key = Column(String(255), nullable=False)
    scopes = Column(String(255), nullable=True)

    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    @declared_attr
    def user(cls):
        return relationship(cls.__user_model__, back_populates="api_keys")


class RefreshTokenMixin:
    """Reusable SQLAlchemy mixin for opaque refresh tokens."""

    __user_tablename__: str = "users"
    __user_model__: str = "User"

    id = Column(Integer, primary_key=True, index=True)

    @declared_attr
    def user_id(cls):
        return Column(
            Integer,
            ForeignKey(f"{cls.__user_tablename__}.id"),
            nullable=False,
            index=True,
        )

    token_hash = Column(String(128), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    @declared_attr
    def user(cls):
        return relationship(cls.__user_model__, back_populates="refresh_tokens")


class AuditLogMixin:
    """Reusable SQLAlchemy mixin for security audit log entries."""

    __user_tablename__: str = "users"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(64), index=True, nullable=False)

    @declared_attr
    def actor_id(cls):
        return Column(
            Integer,
            ForeignKey(f"{cls.__user_tablename__}.id"),
            nullable=True,
            index=True,
        )

    target_id = Column(Integer, nullable=True, index=True)
    ip_address = Column(String(64), nullable=True)
    request_id = Column(String(64), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


def create_default_auth_models(
    base: Type,
    *,
    user_tablename: str = "users",
) -> tuple[Type, Type, Type, Type]:
    """Create concrete ``(User, APIKey, RefreshToken, AuditLog)`` models on ``base``."""

    class User(AbstractUserMixin, base):
        __tablename__ = user_tablename

    class APIKey(APIKeyMixin, base):
        __tablename__ = "api_keys"
        __user_tablename__ = user_tablename

    class RefreshToken(RefreshTokenMixin, base):
        __tablename__ = "refresh_tokens"
        __user_tablename__ = user_tablename

    class AuditLog(AuditLogMixin, base):
        __tablename__ = "audit_logs"
        __user_tablename__ = user_tablename

    return User, APIKey, RefreshToken, AuditLog
