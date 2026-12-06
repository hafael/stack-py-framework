import logging
import os
from pathlib import Path
import time
from typing import Any, Callable, Optional, Sequence, Type
import uuid

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import sqlalchemy as sa
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth.deps import configure_auth_models
from .auth.router import create_admin_router, create_api_v1_router, create_auth_router
from .config import AutumSettings, configure_settings
from .database import get_db as default_get_db, init_db
from .i18n import (
    DEFAULT_LOCALE,
    get_supported_locales,
    load_translations,
    normalize_locale,
    reset_current_locale,
    set_current_locale,
    t,
)
from .observability.logging import (
    configure_frontend_logging,
    configure_logging,
    init_sentry,
    request_id_ctx,
)
from .observability.logs_router import create_logs_router


def create_app(
    *,
    settings: Optional[AutumSettings] = None,
    user_model: Optional[Type[Any]] = None,
    api_key_model: Optional[Type[Any]] = None,
    refresh_token_model: Optional[Type[Any]] = None,
    audit_log_model: Optional[Type[Any]] = None,
    routers: Optional[Sequence[APIRouter]] = None,
    get_db: Callable[..., Any] = default_get_db,
    init_database: bool = False,
    app_locales_dir: Optional[Path] = None,
    uploads_dir: Optional[str] = None,
    mount_static: bool = False,
    include_auth: bool = True,
    include_admin: bool = True,
    include_api_v1: bool = True,
    include_logs: bool = True,
    configure_logs: bool = True,
    validate_settings: bool = True,
) -> FastAPI:
    """Application factory that wires middlewares, auth routers, healthcheck, and domain routers."""
    cfg = settings or AutumSettings()
    configure_settings(cfg)
    if validate_settings:
        cfg.validate_security()

    if init_database:
        init_db(cfg.DATABASE_URL)

    if app_locales_dir is not None:
        load_translations(app_locales_dir=app_locales_dir)

    if configure_logs:
        app_logger = configure_logging(
            level=cfg.LOG_LEVEL,
            log_format=cfg.LOG_FORMAT,
            log_dir=cfg.LOG_DIR,
            log_to_file=cfg.LOG_TO_FILE,
            backup_count=cfg.LOG_BACKUP_COUNT,
        )
        configure_frontend_logging(
            level=cfg.LOG_LEVEL,
            log_format=cfg.LOG_FORMAT,
            log_dir=cfg.LOG_DIR,
            log_to_file=cfg.LOG_TO_FILE,
            backup_count=cfg.LOG_BACKUP_COUNT,
        )
        init_sentry(
            dsn=cfg.SENTRY_DSN,
            environment=cfg.ENV,
            traces_sample_rate=cfg.SENTRY_TRACES_SAMPLE_RATE,
        )
    else:
        app_logger = logging.getLogger("autum")

    configure_auth_models(
        user_model=user_model,
        api_key_model=api_key_model,
        refresh_token_model=refresh_token_model,
        audit_log_model=audit_log_model,
    )

    app = FastAPI(
        title=cfg.PROJECT_NAME,
        docs_url="/docs" if cfg.ENABLE_DOCS else None,
        redoc_url="/redoc" if cfg.ENABLE_DOCS else None,
        openapi_url="/openapi.json" if cfg.ENABLE_DOCS else None,
    )

    if mount_static or uploads_dir:
        static_dir = uploads_dir or cfg.STORAGE_LOCAL_DIR
        os.makedirs(static_dir, exist_ok=True)
        app.mount(
            cfg.STORAGE_LOCAL_BASE_URL,
            StaticFiles(directory=static_dir),
            name="static",
        )

    allowed_hosts = [h.strip() for h in cfg.ALLOWED_HOSTS.split(",") if h.strip()]
    if allowed_hosts and allowed_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

    allowed_origins: list[str] = []
    if cfg.ENV.lower() != "production":
        allowed_origins.extend(["http://localhost:5173", "http://localhost:8000"])
    if cfg.FRONTEND_URL:
        allowed_origins.append(cfg.FRONTEND_URL)
    allowed_origins.extend(
        [
            f"https://{cfg.DOMAIN}",
            f"https://www.{cfg.DOMAIN}",
        ]
    )
    if cfg.CORS_ORIGINS:
        allowed_origins.extend(
            [o.strip() for o in cfg.CORS_ORIGINS.split(",") if o.strip()]
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(dict.fromkeys(allowed_origins)),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept-Language",
            "X-API-Key",
            cfg.CSRF_HEADER_NAME,
        ],
    )

    @app.middleware("http")
    async def i18n_and_security_headers_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        req_id_token = request_id_ctx.set(request_id)
        start_time = time.perf_counter()

        accept_language = request.headers.get("Accept-Language")
        locale = normalize_locale(accept_language)
        locale_token = set_current_locale(locale)
        try:
            response = await call_next(request)
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            response.headers["X-Request-ID"] = request_id
            response.headers["Content-Language"] = locale
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault(
                "Referrer-Policy", "strict-origin-when-cross-origin"
            )
            response.headers.setdefault(
                "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
            )
            response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
            if request.url.path not in ("/docs", "/redoc", "/openapi.json"):
                response.headers.setdefault(
                    "Content-Security-Policy",
                    "default-src 'self'; frame-ancestors 'none'; base-uri 'self'",
                )
            app_logger.info(
                "HTTP request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "latency_ms": latency_ms,
                },
            )
            return response
        finally:
            reset_current_locale(locale_token)
            request_id_ctx.reset(req_id_token)

    has_auth_models = all(
        m is not None
        for m in (user_model, api_key_model, refresh_token_model, audit_log_model)
    )
    if include_auth and has_auth_models:
        app.include_router(
            create_auth_router(
                user_model=user_model,  # type: ignore[arg-type]
                api_key_model=api_key_model,  # type: ignore[arg-type]
                refresh_token_model=refresh_token_model,  # type: ignore[arg-type]
                audit_log_model=audit_log_model,  # type: ignore[arg-type]
                get_db=get_db,
                settings=cfg,
            )
        )
    if include_admin and has_auth_models:
        app.include_router(
            create_admin_router(
                user_model=user_model,  # type: ignore[arg-type]
                api_key_model=api_key_model,  # type: ignore[arg-type]
                refresh_token_model=refresh_token_model,  # type: ignore[arg-type]
                audit_log_model=audit_log_model,  # type: ignore[arg-type]
                get_db=get_db,
                settings=cfg,
            )
        )
    if include_api_v1 and api_key_model is not None:
        app.include_router(
            create_api_v1_router(
                api_key_model=api_key_model,
                get_db=get_db,
                settings=cfg,
            )
        )
    if include_logs:
        app.include_router(create_logs_router(settings=cfg))

    for custom_router in routers or ():
        app.include_router(custom_router)

    @app.get("/health", tags=["System"])
    def healthcheck(db: Session = Depends(get_db)):
        try:
            db.execute(sa.text("SELECT 1"))
            return {"status": "ok", "db": "connected"}
        except Exception as exc:
            app_logger.error("Healthcheck database check failed: %s", exc)
            return JSONResponse(
                status_code=503,
                content={"status": "error", "db": "unavailable"},
            )

    @app.get("/locales", tags=["System"])
    def list_locales():
        return {
            "default": DEFAULT_LOCALE,
            "locales": get_supported_locales(),
        }

    @app.get("/", tags=["System"])
    def read_root():
        return {"message": t("system.welcome", project_name=cfg.PROJECT_NAME)}

    return app
