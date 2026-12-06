from .deps import (
    AuthModelRegistry,
    api_key_header,
    configure_auth_models,
    get_auth_models,
    get_current_admin,
    get_current_superadmin,
    get_current_user,
    get_user_by_api_key,
    make_get_current_user,
    make_get_user_by_api_key,
    oauth2_scheme,
    require_role,
)
from .email import EmailService
from .models import (
    AbstractUserMixin,
    APIKeyMixin,
    AuditLogMixin,
    RefreshTokenMixin,
    create_default_auth_models,
)
from .repository import UserRepository
from .router import create_admin_router, create_api_v1_router, create_auth_router
from .service import AuthService

__all__ = [
    "APIKeyMixin",
    "AbstractUserMixin",
    "AuditLogMixin",
    "AuthModelRegistry",
    "AuthService",
    "EmailService",
    "RefreshTokenMixin",
    "UserRepository",
    "api_key_header",
    "configure_auth_models",
    "create_admin_router",
    "create_api_v1_router",
    "create_auth_router",
    "create_default_auth_models",
    "get_auth_models",
    "get_current_admin",
    "get_current_superadmin",
    "get_current_user",
    "get_user_by_api_key",
    "make_get_current_user",
    "make_get_user_by_api_key",
    "oauth2_scheme",
    "require_role",
]
