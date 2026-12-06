from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any, Optional, Union

import jwt

from ..config import AutumSettings, get_settings


def _resolve_jwt_params(
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> tuple[str, str, AutumSettings]:
    cfg = settings or get_settings()
    return secret_key or cfg.SECRET_KEY, algorithm or cfg.ALGORITHM, cfg


def create_access_token(
    subject: Union[str, Any],
    expires_delta: Optional[timedelta] = None,
    token_version: int = 0,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> str:
    """Create a signed JWT access token."""
    key, alg, cfg = _resolve_jwt_params(secret_key, algorithm, settings)
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=cfg.ACCESS_TOKEN_EXPIRE_MINUTES
        )

    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "purpose": "access",
        "tv": token_version,
    }
    return jwt.encode(to_encode, key, algorithm=alg)


def verify_access_token(
    token: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> Optional[tuple[str, int]]:
    """Verify a JWT access token and return ``(subject, token_version)`` or ``None``."""
    key, alg, _ = _resolve_jwt_params(secret_key, algorithm, settings)
    try:
        payload = jwt.decode(token, key, algorithms=[alg])
        purpose = payload.get("purpose", "access")
        if purpose != "access":
            return None
        sub = payload.get("sub")
        if not sub:
            return None
        tv = int(payload.get("tv", 0))
        return sub, tv
    except Exception:
        return None


def verify_token(
    token: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> Optional[str]:
    """Verify a JWT access token and return only the subject."""
    result = verify_access_token(
        token, secret_key=secret_key, algorithm=algorithm, settings=settings
    )
    return result[0] if result else None


def get_password_fingerprint(password_hash: str) -> str:
    """Short hash of password_hash used to make password reset tokens single-use."""
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def create_password_reset_token(
    email: str,
    password_hash: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> str:
    """Create a single-use password reset JWT bound to the current password hash."""
    key, alg, _ = _resolve_jwt_params(secret_key, algorithm, settings)
    expire = datetime.now(timezone.utc) + timedelta(hours=1)
    to_encode = {
        "exp": expire,
        "sub": email,
        "purpose": "password_reset",
        "ph": get_password_fingerprint(password_hash),
    }
    return jwt.encode(to_encode, key, algorithm=alg)


def verify_password_reset_token(
    token: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> Optional[tuple[str, str]]:
    """Verify a password reset JWT and return ``(email, password_fingerprint)``."""
    key, alg, _ = _resolve_jwt_params(secret_key, algorithm, settings)
    try:
        payload = jwt.decode(token, key, algorithms=[alg])
        if payload.get("purpose") != "password_reset":
            return None
        email = payload.get("sub")
        ph = payload.get("ph")
        if not email or not ph:
            return None
        return email, ph
    except Exception:
        return None


def generate_api_key() -> str:
    """Generate a secure random API key with a prefix."""
    return f"ak_live_{secrets.token_urlsafe(32)}"


def get_api_key_prefix(key: str) -> str:
    """Extract the first characters for visual identification."""
    return key[:12] + "..."


def generate_refresh_token() -> str:
    """Generate a cryptographically secure opaque refresh token."""
    return f"rt_{secrets.token_urlsafe(48)}"


def hash_token(token: str) -> str:
    """Hash a token using SHA-256 for safe database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_email_verification_token(
    email: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> str:
    """Create a 24-hour JWT for email verification."""
    key, alg, _ = _resolve_jwt_params(secret_key, algorithm, settings)
    expire = datetime.now(timezone.utc) + timedelta(hours=24)
    to_encode = {"exp": expire, "sub": email, "purpose": "email_verify"}
    return jwt.encode(to_encode, key, algorithm=alg)


def verify_email_verification_token(
    token: str,
    *,
    secret_key: Optional[str] = None,
    algorithm: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> Optional[str]:
    """Verify an email verification JWT and return the email address."""
    key, alg, _ = _resolve_jwt_params(secret_key, algorithm, settings)
    try:
        payload = jwt.decode(token, key, algorithms=[alg])
        if payload.get("purpose") != "email_verify":
            return None
        return payload.get("sub")
    except Exception:
        return None
