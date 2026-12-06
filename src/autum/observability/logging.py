import contextvars
from datetime import datetime, timezone
import json
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
import sys
from typing import Any, Optional

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_ctx.get()


class RequestIdFilter(logging.Filter):
    """Injects the current request_id from contextvars into log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


_RESERVED_KEYS = {
    "name",
    "msg",
    "args",
    "levelname",
    "levelno",
    "pathname",
    "filename",
    "module",
    "exc_info",
    "exc_text",
    "stack_info",
    "lineno",
    "funcName",
    "created",
    "msecs",
    "relativeCreated",
    "thread",
    "threadName",
    "processName",
    "process",
    "message",
    "request_id",
    "taskName",
}

SENSITIVE_LOG_KEYS = {
    "password",
    "password_hash",
    "new_password",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "secret_key",
    "authorization",
    "x-api-key",
    "api_key",
    "raw_key",
    "csrf_token",
    "x-csrf-token",
}


def sanitize_log_value(value: Any, key_name: Optional[str] = None) -> Any:
    if key_name and key_name.lower() in SENSITIVE_LOG_KEYS:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: sanitize_log_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_log_value(item) for item in value]
    return value


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects."""

    _RESERVED = _RESERVED_KEYS

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", get_request_id()),
        }
        for key, value in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                payload[key] = sanitize_log_value(value, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _build_formatter(log_format: str) -> logging.Formatter:
    if log_format.lower() == "json":
        return JsonLogFormatter()
    return logging.Formatter("[%(asctime)s] %(levelname)s [%(request_id)s] %(name)s: %(message)s")


def _build_file_handler(
    file_path: Path,
    numeric_level: int,
    formatter: logging.Formatter,
    backup_count: int = 14,
) -> TimedRotatingFileHandler:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        filename=str(file_path),
        when="midnight",
        interval=1,
        backupCount=backup_count,
        encoding="utf-8",
        utc=True,
    )
    handler.setLevel(numeric_level)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(formatter)
    return handler


def configure_logging(
    level: str = "INFO",
    log_format: str = "json",
    log_dir: Optional[str] = None,
    log_to_file: bool = False,
    backup_count: int = 14,
) -> logging.Logger:
    """Configure backend logging (stdout + optional daily rotating backend.log)."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    formatter = _build_formatter(log_format)

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(numeric_level)
    stream_handler.addFilter(RequestIdFilter())
    stream_handler.setFormatter(formatter)

    for old_handler in list(root_logger.handlers):
        old_handler.close()
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)

    if log_to_file and log_dir:
        file_handler = _build_file_handler(
            Path(log_dir) / "backend.log",
            numeric_level=numeric_level,
            formatter=formatter,
            backup_count=backup_count,
        )
        root_logger.addHandler(file_handler)

    return logging.getLogger("autum")


def configure_frontend_logging(
    level: str = "INFO",
    log_format: str = "json",
    log_dir: Optional[str] = None,
    log_to_file: bool = True,
    backup_count: int = 14,
) -> logging.Logger:
    """Configure dedicated frontend logger writing to frontend.log with level tags."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    formatter = _build_formatter(log_format)

    fe_logger = logging.getLogger("autum.frontend")
    fe_logger.setLevel(numeric_level)
    fe_logger.propagate = False

    for old_handler in list(fe_logger.handlers):
        old_handler.close()
    fe_logger.handlers.clear()

    if log_to_file and log_dir:
        file_handler = _build_file_handler(
            Path(log_dir) / "frontend.log",
            numeric_level=numeric_level,
            formatter=formatter,
            backup_count=backup_count,
        )
        fe_logger.addHandler(file_handler)
    else:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setLevel(numeric_level)
        stream_handler.addFilter(RequestIdFilter())
        stream_handler.setFormatter(formatter)
        fe_logger.addHandler(stream_handler)

    return fe_logger


def init_sentry(
    dsn: str, environment: str = "development", traces_sample_rate: float = 0.1
) -> bool:
    """Initialize Sentry SDK when SENTRY_DSN is configured."""
    if not dsn:
        return False
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=dsn,
            environment=environment,
            traces_sample_rate=traces_sample_rate,
        )
        return True
    except ImportError:
        logging.getLogger("autum").warning(
            "SENTRY_DSN is set but sentry-sdk is not installed; skipping Sentry initialization."
        )
        return False
