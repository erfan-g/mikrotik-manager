"""Internet charge endpoints (`/api/internet`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.models import ChargeStatus
from app.schemas.schemas import ChargeCreate, ChargeRead
from app.services import charge_service

router = APIRouter()


@router.post("/charge", response_model=ChargeRead)
def charge(payload: ChargeCreate, db: Session = Depends(get_db)):
    """Apply an internet package to a user.

    The call is idempotent on ``request_id``: replaying the same request returns
    the original result instead of charging the user twice.
    """
    return charge_service.create_charge(
        db,
        request_id=payload.request_id,
        transaction_id=payload.transaction_id,
        user_id=payload.user_id,
        bpms_user_id=payload.bpms_user_id,
        device_id=payload.device_id,
        package_id=payload.package_id,
        package_code=payload.package_code,
        source=payload.source,
    )


@router.get("/charges", response_model=list[ChargeRead])
def list_charges(
    user_id: Optional[int] = Query(default=None),
    device_id: Optional[int] = Query(default=None),
    status: Optional[ChargeStatus] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """List charge requests."""
    return charge_service.list_charges(
        db,
        user_id=user_id,
        device_id=device_id,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get("/charges/{request_id}", response_model=ChargeRead)
def get_charge(request_id: str, db: Session = Depends(get_db)):
    """Get the result of a charge request."""
    return charge_service.get_charge(db, request_id)


@router.post("/charges/{request_id}/retry", response_model=ChargeRead)
def retry_charge(request_id: str, db: Session = Depends(get_db)):
    """Retry a pending or failed charge request."""
    return charge_service.retry_charge(db, request_id)


@router.delete("/charges/{request_id}", status_code=204)
def delete_charge(request_id: str, db: Session = Depends(get_db)):
    """Delete a charge record without changing live RouterOS access."""
    charge_service.delete_charge(db, request_id)
