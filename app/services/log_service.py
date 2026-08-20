"""Operation logging helpers.

Every meaningful action (charge, sync, device call failure) is written both to
the Python logger and to the ``operation_logs`` table so it can be surfaced by
``GET /api/logs``.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.models import LogLevel, OperationLog

logger = logging.getLogger("app.operations")


def log_operation(
    db: Session,
    *,
    action: str,
    level: LogLevel = LogLevel.INFO,
    message: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str | int] = None,
    request_id: Optional[str] = None,
    payload: Optional[dict[str, Any]] = None,
    commit: bool = True,
) -> OperationLog:
    """Persist an operation log entry."""
    entry = OperationLog(
        level=level,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        request_id=request_id,
        message=message,
        payload=payload,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)

    log_line = f"[{action}] {message or ''}"
    if level == LogLevel.ERROR:
        logger.error(log_line)
    elif level == LogLevel.WARNING:
        logger.warning(log_line)
    else:
        logger.info(log_line)

    return entry


def list_logs(
    db: Session,
    *,
    action: Optional[str] = None,
    level: Optional[LogLevel] = None,
    request_id: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> list[OperationLog]:
    query = db.query(OperationLog)
    if action:
        query = query.filter(OperationLog.action == action)
    if level:
        query = query.filter(OperationLog.level == level)
    if request_id:
        query = query.filter(OperationLog.request_id == request_id)
    return (
        query.order_by(OperationLog.created_at.desc())
        .offset(offset)
        .limit(min(limit, 500))
        .all()
    )
