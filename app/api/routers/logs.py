"""Operation log endpoints (`/api/logs`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.models import LogLevel
from app.schemas.schemas import OperationLogRead
from app.services import log_service

router = APIRouter()


@router.get("", response_model=list[OperationLogRead])
def list_logs(
    action: Optional[str] = Query(default=None),
    level: Optional[LogLevel] = Query(default=None),
    request_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """List operation and error logs."""
    return log_service.list_logs(
        db,
        action=action,
        level=level,
        request_id=request_id,
        limit=limit,
        offset=offset,
    )
