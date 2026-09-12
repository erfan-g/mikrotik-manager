"""MikroTik device endpoints (`/api/mikrotiks`)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    DeviceHealth,
    DeviceSnapshotResult,
    MikrotikDeviceCreate,
    MikrotikDeviceRead,
    MikrotikDeviceUpdate,
)
from app.services import device_service, usage_service

router = APIRouter()


@router.post("", response_model=MikrotikDeviceRead, status_code=201)
def create_mikrotik(payload: MikrotikDeviceCreate, db: Session = Depends(get_db)):
    """Register a new MikroTik device (connectivity is verified first)."""
    return device_service.create_device(
        db,
        name=payload.name,
        host=payload.host,
        api_port=payload.api_port,
        username=payload.username,
        password=payload.password,
        use_ssl=payload.use_ssl,
    )


@router.get("", response_model=list[MikrotikDeviceRead])
def list_mikrotiks(db: Session = Depends(get_db)):
    """List all configured MikroTik devices."""
    return device_service.list_devices(db)


@router.get("/{device_id}", response_model=MikrotikDeviceRead)
def get_mikrotik(device_id: int, db: Session = Depends(get_db)):
    """Get a single MikroTik device."""
    return device_service.get_device(db, device_id)


@router.put("/{device_id}", response_model=MikrotikDeviceRead)
def update_mikrotik(
    device_id: int, payload: MikrotikDeviceUpdate, db: Session = Depends(get_db)
):
    """Update device connection settings."""
    return device_service.update_device(
        db, device_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/{device_id}", status_code=204)
def delete_mikrotik(device_id: int, db: Session = Depends(get_db)):
    """Delete a MikroTik device configuration."""
    device_service.delete_device(db, device_id)
    return None


@router.post("/{device_id}/snapshots", response_model=DeviceSnapshotResult)
def capture_snapshots(device_id: int, db: Session = Depends(get_db)):
    """Capture a usage snapshot for every known User Manager user on a device."""
    return usage_service.capture_device_snapshots(db, device_id=device_id)


@router.get("/{device_id}/health", response_model=DeviceHealth)
def mikrotik_health(device_id: int, db: Session = Depends(get_db)):
    """Check connectivity and User Manager availability of a device."""
    return device_service.get_device_health(db, device_id)
