"""Database-to-MikroTik reconciliation endpoints (`/api/sync`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import MikrotikDeviceSyncResult, MikrotikSyncStatusRead
from app.services import sync_service

router = APIRouter()


@router.post("/mikrotiks/{device_id}", response_model=MikrotikDeviceSyncResult)
def sync_mikrotik_device(device_id: int, db: Session = Depends(get_db)):
    """Restore active database users and assigned packages missing on a device.

    Existing User Manager users are refreshed into local mappings and usage
    snapshots. Device-only users are left untouched and reported as untracked.
    """
    return sync_service.sync_mikrotik_device(db, device_id=device_id)


@router.get("/status", response_model=MikrotikSyncStatusRead)
def sync_status(
    device_id: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Return current, latest, and recent MikroTik synchronization jobs."""
    return sync_service.get_sync_status(db, device_id=device_id, limit=limit)
