from datetime import datetime, timedelta
import secrets
from typing import Any, Callable, List, Optional, Type

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.security import OAuth2PasswordRequestForm
import sqlalchemy as sa
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import AutumSettings, get_settings
from ..database import get_db as default_get_db
from ..i18n import t
from ..observability.audit import record_audit_event
from ..security import (
    account_lockout,
    generate_api_key,
    get_api_key_prefix,
    get_password_hash,
    get_secure_filename,
    rate_limit_api,
    rate_limit_auth,
    validate_image_file,
)
from ..storage import get_storage_service
from . import schemas
from .deps import (
    make_get_current_user,
    make_get_user_by_api_key,
    require_role,
)
from .repository import UserRepository
from .service import AuthService


def _set_auth_cookies(
    response: Response,
    refresh_token: str,
    cfg: AutumSettings,
    remember: bool = False,
) -> None:
    ttl_days = (
        cfg.REFRESH_TOKEN_REMEMBER_DAYS
        if remember
        else cfg.REFRESH_TOKEN_EXPIRE_DAYS
    )
    max_age = ttl_days * 86400
    response.set_cookie(
        key=cfg.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=bool(cfg.COOKIE_SECURE),
        samesite=cfg.COOKIE_SAMESITE,
        path="/auth",
        max_age=max_age,
    )
    response.set_cookie(
        key=cfg.CSRF_COOKIE_NAME,
        value=secrets.token_urlsafe(32),
        httponly=False,
        secure=bool(cfg.COOKIE_SECURE),
        samesite=cfg.COOKIE_SAMESITE,
        path="/",
        max_age=max_age,
    )


def _clear_auth_cookies(response: Response, cfg: AutumSettings) -> None:
    response.delete_cookie(key=cfg.REFRESH_COOKIE_NAME, path="/auth")
    response.delete_cookie(key=cfg.CSRF_COOKIE_NAME, path="/")


def _resolve_refresh_token(
    request: Request,
    body_token: Optional[str],
    cfg: AutumSettings,
    require_token: bool = True,
) -> Optional[str]:
    if body_token:
        return body_token

    cookie_token = request.cookies.get(cfg.REFRESH_COOKIE_NAME)
    if cookie_token:
        csrf_cookie = request.cookies.get(cfg.CSRF_COOKIE_NAME)
        csrf_header = request.headers.get(cfg.CSRF_HEADER_NAME)
        if (
            not csrf_cookie
            or not csrf_header
            or not secrets.compare_digest(csrf_cookie, csrf_header)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t("auth.csrf_invalid"),
            )
        return cookie_token

    if require_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=t("auth.invalid_refresh_token"),
        )
    return None


def create_auth_router(
    *,
    user_model: Type[Any],
    api_key_model: Type[Any],
    refresh_token_model: Type[Any],
    audit_log_model: Type[Any],
    get_db: Callable[..., Any] = default_get_db,
    settings: Optional[AutumSettings] = None,
    user_repo: Optional[UserRepository] = None,
    auth_service_dep: Optional[Callable[..., AuthService]] = None,
    current_user_dep: Optional[Callable[..., Any]] = None,
    storage_service_factory: Optional[Callable[[], Any]] = None,
    prefix: str = "/auth",
) -> APIRouter:
    """Build the ``/auth`` router parameterized with concrete models and dependencies."""
    router = APIRouter(prefix=prefix, tags=["Authentication"])
    repo = user_repo or UserRepository(user_model)

    def _default_auth_service() -> AuthService:
        return AuthService(
            repo,
            user_model=user_model,
            refresh_token_model=refresh_token_model,
            audit_log_model=audit_log_model,
            settings=settings,
        )

    service_dep = auth_service_dep or _default_auth_service
    get_user_dep = current_user_dep or make_get_current_user(
        user_model=user_model, get_db=get_db, settings=settings
    )

    def _cfg() -> AutumSettings:
        return settings or get_settings()

    @router.post(
        "/register",
        response_model=schemas.UserResponse,
        dependencies=[Depends(rate_limit_auth("register", settings=settings))],
    )
    def register(
        user: schemas.UserCreate,
        background_tasks: BackgroundTasks,
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        return service.register_user(db, user, background_tasks)

    @router.get("/verify-email")
    def verify_email(
        token: str,
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        msg = service.verify_email(db, token)
        return {"message": msg}

    @router.post(
        "/resend-verification",
        dependencies=[
            Depends(rate_limit_auth("resend_verification", settings=settings))
        ],
    )
    def resend_verification(
        request: schemas.ResendVerificationRequest,
        background_tasks: BackgroundTasks,
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        service.resend_verification(db, request.email, background_tasks)
        return {"message": t("auth.verification_sent")}

    @router.post(
        "/forgot-password",
        dependencies=[Depends(rate_limit_auth("forgot_password", settings=settings))],
    )
    def forgot_password(
        request: schemas.ForgotPasswordRequest,
        background_tasks: BackgroundTasks,
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        service.request_password_recovery(db, request.email, background_tasks)
        return {"message": t("auth.password_recovery_sent")}

    @router.post(
        "/reset-password",
        dependencies=[Depends(rate_limit_auth("reset_password", settings=settings))],
    )
    def reset_password(
        request: schemas.ResetPasswordRequest,
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        service.reset_password(db, request.token, request.new_password)
        return {"message": t("auth.password_updated")}

    @router.post(
        "/login",
        response_model=schemas.Token,
        dependencies=[Depends(rate_limit_auth("login", settings=settings))],
    )
    async def login(
        request: Request,
        response: Response,
        form_data: OAuth2PasswordRequestForm = Depends(),
        remember: bool = Form(False),
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        cfg = _cfg()
        account_lockout.check_locked(form_data.username)

        user = service.authenticate(db, form_data.username, form_data.password)
        if not user:
            account_lockout.record_failure(form_data.username)
            record_audit_event(
                db,
                "login_failed",
                audit_log_model=audit_log_model,
                request=request,
                details={"username": form_data.username},
                commit=True,
                settings=cfg,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=t("auth.invalid_credentials"),
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t("auth.account_disabled"),
            )

        if cfg.REQUIRE_EMAIL_VERIFICATION and not user.is_verified:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t("auth.email_not_verified"),
            )

        account_lockout.clear(form_data.username)
        user.last_login = datetime.utcnow()
        record_audit_event(
            db,
            "login_success",
            audit_log_model=audit_log_model,
            actor_id=user.id,
            target_id=user.id,
            request=request,
            settings=cfg,
        )
        db.commit()

        tokens = service.issue_tokens(db, user, remember)
        _set_auth_cookies(response, tokens["refresh_token"], cfg, remember=remember)
        return tokens

    @router.post(
        "/refresh",
        response_model=schemas.Token,
        dependencies=[Depends(rate_limit_auth("refresh", settings=settings))],
    )
    def refresh_token(
        request: Request,
        response: Response,
        payload: Optional[schemas.RefreshTokenRequest] = Body(default=None),
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        cfg = _cfg()
        raw_refresh = _resolve_refresh_token(
            request,
            payload.refresh_token if payload else None,
            cfg,
            require_token=True,
        )
        tokens = service.refresh_tokens(db, raw_refresh or "")
        _set_auth_cookies(response, tokens["refresh_token"], cfg, remember=False)
        return tokens

    @router.post("/logout")
    def logout(
        request: Request,
        response: Response,
        payload: Optional[schemas.LogoutRequest] = Body(default=None),
        db: Session = Depends(get_db),
        service: AuthService = Depends(service_dep),
    ):
        cfg = _cfg()
        raw_refresh = _resolve_refresh_token(
            request,
            payload.refresh_token if payload else None,
            cfg,
            require_token=False,
        )
        service.revoke_refresh_token(db, raw_refresh)
        _clear_auth_cookies(response, cfg)
        return {"message": t("auth.logged_out")}

    @router.get("/me", response_model=schemas.UserResponse)
    def read_user_me(current_user: Any = Depends(get_user_dep)):
        return current_user

    @router.put("/me", response_model=schemas.UserResponse)
    async def update_user_profile(
        user_update: schemas.UserUpdate,
        db: Session = Depends(get_db),
        current_user: Any = Depends(get_user_dep),
        service: AuthService = Depends(service_dep),
    ):
        update_data = user_update.model_dump(exclude_unset=True)

        if (
            "username" in update_data
            and update_data["username"].lower() != current_user.username.lower()
        ):
            if repo.get_by_username(db, update_data["username"]):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=t("auth.username_in_use"),
                )

        if "password" in update_data:
            new_password = update_data.pop("password")
            if new_password:
                current_user.password_hash = get_password_hash(new_password)
                service.revoke_all_user_sessions(db, current_user, commit=False)

        repo.update(db, db_obj=current_user, obj_in=update_data)
        return current_user

    @router.post("/upload-avatar")
    async def upload_avatar(
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
        current_user: Any = Depends(get_user_dep),
    ):
        file_content = await validate_image_file(file, max_size_mb=5)
        ext = "png" if file.content_type == "image/png" else "jpg"
        filename = get_secure_filename(file.filename or "avatar", ext)
        storage = (
            storage_service_factory()
            if storage_service_factory is not None
            else get_storage_service(settings=settings)
        )
        url = storage.save(
            f"avatars/{filename}", file_content, content_type=file.content_type
        )

        current_user.avatar_url = url
        db.commit()
        return {"url": url}

    @router.post("/api-keys", response_model=schemas.APIKeyCreatedResponse)
    def create_api_key(
        request: Request,
        key_in: schemas.APIKeyCreate,
        db: Session = Depends(get_db),
        current_user: Any = Depends(get_user_dep),
    ):
        cfg = _cfg()
        active_count = (
            db.query(api_key_model)
            .filter(
                api_key_model.user_id == current_user.id,
                api_key_model.revoked_at.is_(None),
            )
            .count()
        )
        if active_count >= cfg.MAX_API_KEYS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=t("auth.api_key_limit_reached", limit=cfg.MAX_API_KEYS_PER_USER),
            )

        raw_key = generate_api_key()
        prefix_str = get_api_key_prefix(raw_key)
        hashed_key = get_password_hash(raw_key)
        expires_at = (
            datetime.utcnow() + timedelta(days=key_in.expires_in_days)
            if key_in.expires_in_days
            else None
        )
        scopes_str = (
            ",".join(s.strip() for s in key_in.scopes if s.strip())
            if key_in.scopes
            else None
        )

        db_key = api_key_model(
            user_id=current_user.id,
            name=key_in.name,
            prefix=prefix_str,
            hashed_key=hashed_key,
            scopes=scopes_str,
            expires_at=expires_at,
        )
        db.add(db_key)
        db.commit()
        db.refresh(db_key)
        record_audit_event(
            db,
            "api_key_created",
            audit_log_model=audit_log_model,
            actor_id=current_user.id,
            target_id=db_key.id,
            request=request,
            details={"name": db_key.name},
            commit=True,
            settings=cfg,
        )

        return schemas.APIKeyCreatedResponse(
            id=db_key.id,
            name=db_key.name,
            prefix=db_key.prefix,
            scopes=db_key.scopes,
            expires_at=db_key.expires_at,
            revoked_at=db_key.revoked_at,
            last_used_at=db_key.last_used_at,
            created_at=db_key.created_at,
            raw_key=raw_key,
        )

    @router.get("/api-keys", response_model=List[schemas.APIKeyResponse])
    def list_api_keys(
        db: Session = Depends(get_db),
        current_user: Any = Depends(get_user_dep),
    ):
        return (
            db.query(api_key_model)
            .filter(api_key_model.user_id == current_user.id)
            .all()
        )

    @router.delete("/api-keys/{key_id}")
    def delete_api_key(
        key_id: int,
        request: Request,
        db: Session = Depends(get_db),
        current_user: Any = Depends(get_user_dep),
    ):
        db_key = (
            db.query(api_key_model)
            .filter(
                api_key_model.id == key_id,
                api_key_model.user_id == current_user.id,
            )
            .first()
        )

        if not db_key:
            raise HTTPException(status_code=404, detail=t("auth.api_key_not_found"))

        record_audit_event(
            db,
            "api_key_revoked",
            audit_log_model=audit_log_model,
            actor_id=current_user.id,
            target_id=key_id,
            request=request,
            settings=_cfg(),
        )

        db.delete(db_key)
        db.commit()
        return {"message": t("auth.api_key_revoked")}

    return router


def create_admin_router(
    *,
    user_model: Type[Any],
    api_key_model: Type[Any],
    refresh_token_model: Type[Any],
    audit_log_model: Type[Any],
    get_db: Callable[..., Any] = default_get_db,
    settings: Optional[AutumSettings] = None,
    user_repo: Optional[UserRepository] = None,
    auth_service_dep: Optional[Callable[..., AuthService]] = None,
    superadmin_dep: Optional[Callable[..., Any]] = None,
    prefix: str = "/admin",
) -> APIRouter:
    """Build the ``/admin`` router for user management and audit logs."""
    router = APIRouter(prefix=prefix, tags=["Admin"])
    repo = user_repo or UserRepository(user_model)

    def _default_auth_service() -> AuthService:
        return AuthService(
            repo,
            user_model=user_model,
            refresh_token_model=refresh_token_model,
            audit_log_model=audit_log_model,
            settings=settings,
        )

    service_dep = auth_service_dep or _default_auth_service
    get_superadmin = superadmin_dep or require_role(
        "superadmin",
        current_user_dep=make_get_current_user(
            user_model=user_model, get_db=get_db, settings=settings
        ),
    )

    @router.get("/users/metrics", response_model=schemas.UserMetricsResponse)
    def get_users_metrics(
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
    ):
        total_users = db.query(user_model).count()
        seven_days_ago = datetime.utcnow() - timedelta(days=7)
        active_users_7d = (
            db.query(user_model)
            .filter(
                sa.or_(
                    user_model.last_login >= seven_days_ago,
                    user_model.created_at >= seven_days_ago,
                )
            )
            .count()
        )
        total_api_keys = db.query(api_key_model).count()

        top_locations_query = (
            db.query(
                user_model.city,
                user_model.state,
                func.count(user_model.id).label("count"),
            )
            .filter(user_model.city.isnot(None))
            .group_by(user_model.city, user_model.state)
            .order_by(sa.desc("count"))
            .limit(5)
            .all()
        )

        top_locations = [
            {"city": loc.city, "state": loc.state, "count": loc.count}
            for loc in top_locations_query
        ]

        return {
            "total_users": total_users,
            "active_users_7d": active_users_7d,
            "total_api_keys": total_api_keys,
            "top_locations": top_locations,
        }

    @router.get("/users", response_model=schemas.UserPaginationResponse)
    def list_users(
        page: int = Query(1, ge=1),
        size: int = Query(10, ge=1, le=100),
        search: Optional[str] = None,
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
    ):
        query = db.query(user_model)

        if search:
            search_term = f"%{search}%"
            query = query.filter(
                sa.or_(
                    user_model.username.ilike(search_term),
                    user_model.email.ilike(search_term),
                    user_model.full_name.ilike(search_term),
                )
            )

        total = query.count()
        pages = (total + size - 1) // size if size > 0 else 0
        users = (
            query.order_by(user_model.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )

        user_ids = [u.id for u in users]
        key_counts: dict[int, int] = {}
        if user_ids:
            rows = (
                db.query(api_key_model.user_id, func.count(api_key_model.id))
                .filter(api_key_model.user_id.in_(user_ids))
                .group_by(api_key_model.user_id)
                .all()
            )
            key_counts = {uid: cnt for uid, cnt in rows}

        results = [
            schemas.UserAdminResponse.model_validate(user).model_copy(
                update={"api_key_count": key_counts.get(user.id, 0)}
            )
            for user in users
        ]

        return {
            "items": results,
            "total": total,
            "page": page,
            "size": size,
            "pages": pages,
        }

    @router.get("/users/{user_id}", response_model=schemas.UserDetailAdminResponse)
    def get_user_detail(
        user_id: int,
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
    ):
        u = db.query(user_model).filter(user_model.id == user_id).first()
        if not u:
            raise HTTPException(status_code=404, detail=t("admin.user_not_found"))

        api_key_count = (
            db.query(api_key_model).filter(api_key_model.user_id == u.id).count()
        )

        base_data = schemas.UserAdminResponse.model_validate(u).model_dump()
        base_data["api_key_count"] = api_key_count
        base_data["stats"] = {"last_login": u.last_login}
        return base_data

    @router.post("/users/{user_id}/role", response_model=schemas.UserResponse)
    def update_user_role(
        user_id: int,
        role_update: schemas.UserRoleUpdate,
        request: Request,
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
    ):
        user = db.query(user_model).filter(user_model.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail=t("admin.user_not_found"))

        if user.role == "superadmin":
            raise HTTPException(
                status_code=400,
                detail=t("admin.cannot_change_superadmin_role"),
            )

        if role_update.role not in ["user", "admin"]:
            raise HTTPException(status_code=400, detail=t("admin.invalid_role"))

        user.role = role_update.role
        record_audit_event(
            db,
            "role_changed",
            audit_log_model=audit_log_model,
            actor_id=admin.id,
            target_id=user.id,
            request=request,
            details={"new_role": role_update.role},
            settings=settings,
        )
        db.commit()
        db.refresh(user)
        return user

    @router.post("/users/{user_id}/status", response_model=schemas.UserResponse)
    def update_user_status(
        user_id: int,
        status_update: schemas.UserStatusUpdate,
        request: Request,
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
        service: AuthService = Depends(service_dep),
    ):
        user = db.query(user_model).filter(user_model.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail=t("admin.user_not_found"))

        if user.role == "superadmin" and not status_update.is_active:
            raise HTTPException(
                status_code=400,
                detail=t("admin.cannot_disable_superadmin"),
            )

        user.is_active = status_update.is_active
        if not status_update.is_active:
            service.revoke_all_user_sessions(db, user, commit=False)
        record_audit_event(
            db,
            "user_status_changed",
            audit_log_model=audit_log_model,
            actor_id=admin.id,
            target_id=user.id,
            request=request,
            details={"is_active": status_update.is_active},
            settings=settings,
        )
        db.commit()
        db.refresh(user)
        return user

    @router.get("/audit-logs", response_model=schemas.AuditLogPaginationResponse)
    def list_audit_logs(
        page: int = Query(1, ge=1),
        size: int = Query(20, ge=1, le=100),
        event_type: Optional[str] = None,
        db: Session = Depends(get_db),
        admin: Any = Depends(get_superadmin),
    ):
        query = db.query(audit_log_model)
        if event_type:
            query = query.filter(audit_log_model.event_type == event_type)

        total = query.count()
        pages = (total + size - 1) // size if size > 0 else 0
        items = (
            query.order_by(
                audit_log_model.created_at.desc(), audit_log_model.id.desc()
            )
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "size": size,
            "pages": pages,
        }

    return router


def create_api_v1_router(
    *,
    api_key_model: Type[Any],
    get_db: Callable[..., Any] = default_get_db,
    settings: Optional[AutumSettings] = None,
    api_key_user_dep: Optional[Callable[..., Any]] = None,
    prefix: str = "/api/v1",
) -> APIRouter:
    """Build the ``/api/v1`` external API router protected by ``X-API-Key``."""
    router = APIRouter(
        prefix=prefix,
        tags=["External API"],
        dependencies=[Depends(rate_limit_api(settings=settings))],
    )
    get_api_user = api_key_user_dep or make_get_user_by_api_key(
        api_key_model=api_key_model, get_db=get_db
    )

    @router.get("/ping")
    def external_ping(user: Any = Depends(get_api_user)):
        return {"status": "ok", "authenticated_as": user.username}

    @router.get("/me", response_model=schemas.UserResponse)
    def external_me(user: Any = Depends(get_api_user)):
        return user

    return router
