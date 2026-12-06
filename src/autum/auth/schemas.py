from datetime import datetime
import re
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from ..i18n import is_supported_locale, t


def validate_username_rules(v: str) -> str:
    v = v.strip().lower()
    if len(v) < 4:
        raise ValueError(t("validation.username_min_length"))
    if len(v) > 20:
        raise ValueError(t("validation.username_max_length"))
    if not re.match(r"^[a-zA-Z0-9_]+$", v):
        raise ValueError(t("validation.username_chars"))
    if v.isdigit():
        raise ValueError(t("validation.username_digits_only"))
    return v


COMMON_WEAK_PASSWORDS = {
    "12345678",
    "123456789",
    "1234567890",
    "password",
    "password1",
    "qwerty123",
    "admin123",
    "letmein1",
}


def validate_password_rules(v: str) -> str:
    if len(v) < 8:
        raise ValueError(t("validation.password_min_length"))
    if len(v) > 128:
        raise ValueError(t("validation.password_max_length"))
    if v.lower() in COMMON_WEAK_PASSWORDS:
        raise ValueError(t("validation.password_too_common"))
    if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
        raise ValueError(t("validation.password_complexity"))
    return v


def validate_language_rule(v: Optional[str]) -> Optional[str]:
    if v is None:
        return v
    if not is_supported_locale(v):
        raise ValueError(t("auth.invalid_language", language=v))
    return v


class UserBase(BaseModel):
    username: str
    email: EmailStr


class UserCreate(UserBase):
    password: str
    language: Optional[str] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return validate_username_rules(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return validate_password_rules(v)

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: Optional[str]) -> Optional[str]:
        return validate_language_rule(v)


class UserUpdate(BaseModel):
    username: Optional[str] = None
    email: Optional[EmailStr] = None
    password: Optional[str] = None
    full_name: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    language: Optional[str] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return validate_username_rules(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return v
        return validate_password_rules(v)

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: Optional[str]) -> Optional[str]:
        return validate_language_rule(v)


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    language: str = "en"
    is_verified: bool = False
    email_verified_at: Optional[datetime] = None
    last_login: Optional[datetime] = None
    role: str = "user"
    is_active: bool = True
    created_at: Optional[datetime] = None


class Token(BaseModel):
    access_token: str
    token_type: str
    refresh_token: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class TokenData(BaseModel):
    username: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return validate_password_rules(v)


class LocationStat(BaseModel):
    city: str
    state: Optional[str] = None
    count: int


class UserMetricsResponse(BaseModel):
    total_users: int
    active_users_7d: int
    total_api_keys: int
    top_locations: List[LocationStat]


class UserAdminResponse(UserResponse):
    created_at: datetime
    api_key_count: Optional[int] = 0


class UserPaginationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: List[UserAdminResponse]
    total: int
    page: int
    size: int
    pages: int


class UserRoleUpdate(BaseModel):
    role: str


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserStats(BaseModel):
    last_login: Optional[datetime] = None


class UserDetailAdminResponse(UserAdminResponse):
    stats: UserStats


class APIKeyBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class APIKeyCreate(APIKeyBase):
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)
    scopes: Optional[List[str]] = None


class APIKeyResponse(APIKeyBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    prefix: str
    scopes: Optional[str] = None
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    created_at: datetime


class APIKeyCreatedResponse(APIKeyResponse):
    raw_key: str


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    actor_id: Optional[int] = None
    target_id: Optional[int] = None
    ip_address: Optional[str] = None
    request_id: Optional[str] = None
    details: Optional[str] = None
    created_at: datetime


class AuditLogPaginationResponse(BaseModel):
    items: List[AuditLogResponse]
    total: int
    page: int
    size: int
    pages: int
