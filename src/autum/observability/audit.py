import json
from typing import Any, Optional, Type

from fastapi import Request
from sqlalchemy.orm import Session

from ..config import AutumSettings
from ..observability.logging import get_request_id, sanitize_log_value
from ..security.rate_limit import get_client_ip


def record_audit_event(
    db: Session,
    event_type: str,
    *,
    audit_log_model: Type[Any],
    actor_id: Optional[int] = None,
    target_id: Optional[int] = None,
    request: Optional[Request] = None,
    details: Optional[dict[str, Any]] = None,
    commit: bool = False,
    settings: Optional[AutumSettings] = None,
) -> Any:
    """Persist a security audit event in the configured AuditLog model."""
    sanitized_details = (
        json.dumps(sanitize_log_value(details), default=str)
        if details is not None
        else None
    )
    entry = audit_log_model(
        event_type=event_type,
        actor_id=actor_id,
        target_id=target_id,
        ip_address=get_client_ip(request, settings=settings)
        if request is not None
        else None,
        request_id=get_request_id(),
        details=sanitized_details,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry
