from datetime import datetime, timedelta
import logging
import secrets
from typing import Any, Optional, Type

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session

from ..config import AutumSettings, get_settings
from ..i18n import get_current_locale, t
from ..observability.audit import record_audit_event
from ..security import (
    create_access_token,
    create_email_verification_token,
    create_password_reset_token,
    generate_refresh_token,
    get_password_fingerprint,
    get_password_hash,
    hash_token,
    verify_email_verification_token,
    verify_password,
    verify_password_reset_token,
)
from . import schemas
from .email import EmailService
from .repository import UserRepository

logger = logging.getLogger("autum.auth.service")


class AuthService:
    """Extensible authentication and session lifecycle service."""

    def __init__(
        self,
        user_repo: UserRepository,
        *,
        user_model: Type[Any],
        refresh_token_model: Type[Any],
        audit_log_model: Type[Any],
        settings: Optional[AutumSettings] = None,
    ) -> None:
        self.user_repo = user_repo
        self.user_model = user_model
        self.refresh_token_model = refresh_token_model
        self.audit_log_model = audit_log_model
        self._settings = settings

    def _cfg(self) -> AutumSettings:
        return self._settings or get_settings()

    def register_user(
        self,
        db: Session,
        user_in: schemas.UserCreate,
        background_tasks: BackgroundTasks,
    ) -> Any:
        cfg = self._cfg()
        if self.user_repo.get_by_username(db, user_in.username):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=t("auth.username_already_registered"),
            )

        if self.user_repo.get_by_email(db, user_in.email):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=t("auth.email_already_registered"),
            )

        hashed_password = get_password_hash(user_in.password)
        user_language = user_in.language or get_current_locale()

        db_user = self.user_model(
            username=user_in.username,
            email=user_in.email,
            password_hash=hashed_password,
            language=user_language,
        )
        db.add(db_user)
        db.commit()
        db.refresh(db_user)

        background_tasks.add_task(
            EmailService.send_welcome_email,
            db_user.email,
            db_user.username,
            db_user.language,
            settings=cfg,
        )
        verify_token = create_email_verification_token(db_user.email, settings=cfg)
        verify_link = (
            f"{(cfg.FRONTEND_URL or '').rstrip('/')}/verify-email?token={verify_token}"
        )
        background_tasks.add_task(
            EmailService.send_verification_email,
            db_user.email,
            db_user.username,
            verify_link,
            db_user.language,
            settings=cfg,
        )
        return db_user

    def authenticate(
        self, db: Session, username: str, password: str
    ) -> Optional[Any]:
        user = self.user_repo.get_by_username(db, username)
        if not user or not verify_password(password, user.password_hash):
            return None
        return user

    def create_login_token(
        self, user: Any, remember: bool = False
    ) -> dict[str, str]:
        cfg = self._cfg()
        expires = timedelta(days=30) if remember else None
        access_token = create_access_token(
            subject=user.username,
            expires_delta=expires,
            token_version=user.token_version,
            settings=cfg,
        )
        return {"access_token": access_token, "token_type": "bearer"}

    def issue_tokens(
        self, db: Session, user: Any, remember: bool = False
    ) -> dict[str, str]:
        cfg = self._cfg()
        access_token = create_access_token(
            subject=user.username, token_version=user.token_version, settings=cfg
        )
        raw_refresh = generate_refresh_token()
        ttl_days = (
            cfg.REFRESH_TOKEN_REMEMBER_DAYS
            if remember
            else cfg.REFRESH_TOKEN_EXPIRE_DAYS
        )
        db_refresh = self.refresh_token_model(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=datetime.utcnow() + timedelta(days=ttl_days),
        )
        db.add(db_refresh)
        db.commit()
        return {
            "access_token": access_token,
            "refresh_token": raw_refresh,
            "token_type": "bearer",
        }

    def revoke_all_user_sessions(
        self, db: Session, user: Any, commit: bool = False
    ) -> None:
        now = datetime.utcnow()
        (
            db.query(self.refresh_token_model)
            .filter(
                self.refresh_token_model.user_id == user.id,
                self.refresh_token_model.revoked_at.is_(None),
            )
            .update(
                {self.refresh_token_model.revoked_at: now}, synchronize_session=False
            )
        )
        user.token_version = (user.token_version or 0) + 1
        if commit:
            db.commit()

    def refresh_tokens(self, db: Session, raw_refresh_token: str) -> dict[str, str]:
        token_hash = hash_token(raw_refresh_token)
        db_token = (
            db.query(self.refresh_token_model)
            .filter(self.refresh_token_model.token_hash == token_hash)
            .first()
        )
        if not db_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=t("auth.invalid_refresh_token"),
            )

        if db_token.revoked_at is not None:
            logger.warning(
                "Refresh token reuse detected; revoking all sessions",
                extra={"user_id": db_token.user_id},
            )
            self.revoke_all_user_sessions(db, db_token.user, commit=True)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=t("auth.invalid_refresh_token"),
            )

        if db_token.expires_at <= datetime.utcnow():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=t("auth.invalid_refresh_token"),
            )

        user = db_token.user
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=t("auth.account_disabled"),
            )
        db_token.revoked_at = datetime.utcnow()
        db.commit()

        return self.issue_tokens(db, user, remember=False)

    def revoke_refresh_token(
        self, db: Session, raw_refresh_token: Optional[str]
    ) -> None:
        if not raw_refresh_token:
            return
        token_hash = hash_token(raw_refresh_token)
        db_token = (
            db.query(self.refresh_token_model)
            .filter(
                self.refresh_token_model.token_hash == token_hash,
                self.refresh_token_model.revoked_at.is_(None),
            )
            .first()
        )
        if db_token:
            db_token.revoked_at = datetime.utcnow()
            db.commit()

    def verify_email(self, db: Session, token: str) -> str:
        email = verify_email_verification_token(token, settings=self._cfg())
        if not email:
            raise HTTPException(
                status_code=400, detail=t("auth.invalid_or_expired_token")
            )

        user = self.user_repo.get_by_email(db, email)
        if not user:
            raise HTTPException(status_code=404, detail=t("auth.user_not_found"))

        if user.is_verified:
            return t("auth.email_already_verified")

        user.is_verified = True
        user.email_verified_at = datetime.utcnow()
        db.commit()
        return t("auth.email_verified")

    def resend_verification(
        self, db: Session, email: str, background_tasks: BackgroundTasks
    ) -> None:
        cfg = self._cfg()
        user = self.user_repo.get_by_email(db, email)
        if not user or user.is_verified:
            return

        verify_token = create_email_verification_token(user.email, settings=cfg)
        verify_link = (
            f"{(cfg.FRONTEND_URL or '').rstrip('/')}/verify-email?token={verify_token}"
        )
        background_tasks.add_task(
            EmailService.send_verification_email,
            user.email,
            user.username,
            verify_link,
            user.language,
            settings=cfg,
        )

    def request_password_recovery(
        self, db: Session, email: str, background_tasks: BackgroundTasks
    ) -> None:
        cfg = self._cfg()
        user = self.user_repo.get_by_email(db, email)
        if not user:
            return

        token = create_password_reset_token(
            email=user.email, password_hash=user.password_hash, settings=cfg
        )
        reset_link = (
            f"{(cfg.FRONTEND_URL or '').rstrip('/')}/reset-password?token={token}"
        )
        background_tasks.add_task(
            EmailService.send_password_recovery_email,
            user.email,
            user.username,
            reset_link,
            user.language,
            settings=cfg,
        )

    def reset_password(self, db: Session, token: str, new_password: str) -> None:
        cfg = self._cfg()
        parsed = verify_password_reset_token(token, settings=cfg)
        if not parsed:
            raise HTTPException(
                status_code=400, detail=t("auth.invalid_or_expired_token")
            )
        email, token_fingerprint = parsed

        user = self.user_repo.get_by_email(db, email)
        if not user:
            raise HTTPException(status_code=404, detail=t("auth.user_not_found"))

        current_fingerprint = get_password_fingerprint(user.password_hash)
        if not secrets.compare_digest(current_fingerprint, token_fingerprint):
            raise HTTPException(
                status_code=400, detail=t("auth.invalid_or_expired_token")
            )

        user.password_hash = get_password_hash(new_password)
        self.revoke_all_user_sessions(db, user, commit=False)
        record_audit_event(
            db,
            "password_reset",
            audit_log_model=self.audit_log_model,
            actor_id=user.id,
            target_id=user.id,
            settings=cfg,
        )
        db.commit()
