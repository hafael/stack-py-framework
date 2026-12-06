import json
import logging
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field, field_validator

from ..config import AutumSettings
from ..security.rate_limit import rate_limit_logs

LogLevelName = Literal["DEBUG", "INFO", "WARNING", "WARN", "ERROR", "CRITICAL"]

_LEVEL_MAP: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "WARN": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class FrontendLogEntry(BaseModel):
    level: LogLevelName = "INFO"
    message: str = Field(..., min_length=1, max_length=4000)
    context: Optional[dict[str, Any]] = None
    url: Optional[str] = Field(default=None, max_length=512)
    client_timestamp: Optional[str] = Field(default=None, max_length=64)

    @field_validator("context")
    @classmethod
    def validate_context_size(
        cls, v: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        if v is not None and len(json.dumps(v, default=str)) > 8192:
            raise ValueError("Log context exceeds maximum allowed size (8192 bytes)")
        return v


def create_logs_router(
    *,
    settings: Optional[AutumSettings] = None,
    prefix: str = "/logs",
) -> APIRouter:
    """Create the frontend log ingestion router."""
    router = APIRouter(prefix=prefix, tags=["Observability"])

    @router.post(
        "/frontend",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(rate_limit_logs(settings=settings))],
    )
    def ingest_frontend_log(
        entry: FrontendLogEntry, request: Request
    ) -> dict[str, str]:
        """Receive structured frontend log events and write them to logs/frontend.log."""
        fe_logger = logging.getLogger("autum.frontend")
        numeric_level = _LEVEL_MAP[entry.level]
        extra: dict[str, Any] = {
            "source": "frontend",
            "url": entry.url,
            "client_timestamp": entry.client_timestamp,
            "client_ip": request.client.host if request.client else None,
            "user_agent": request.headers.get("user-agent"),
        }
        if entry.context:
            extra["context"] = entry.context

        fe_logger.log(numeric_level, entry.message, extra=extra)
        return {"status": "accepted"}

    return router
