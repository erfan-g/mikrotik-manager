"""Internet package catalog endpoints (`/api/packages`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    InternetPackageCreate,
    InternetPackageRead,
    InternetPackageUpdate,
)
from app.services import package_service

router = APIRouter()


@router.post("", response_model=InternetPackageRead, status_code=201)
def create_package(payload: InternetPackageCreate, db: Session = Depends(get_db)):
    """Define an internet package and provision its profile on the device."""
    return package_service.create_package(
        db,
        code=payload.code,
        name=payload.name,
        device_id=payload.device_id,
        description=payload.description,
        profile_name=payload.profile_name,
        limitation_name=payload.limitation_name,
        data_limit_gb=payload.data_limit_gb,
        validity_days=payload.validity_days,
        rate_limit=payload.rate_limit,
        shared_users=payload.shared_users,
        is_active=payload.is_active,
    )


@router.get("", response_model=list[InternetPackageRead])
def list_packages(
    device_id: Optional[int] = Query(default=None),
    only_active: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    """List defined internet packages."""
    return package_service.list_packages(db, device_id=device_id, only_active=only_active)


@router.get("/{package_id}", response_model=InternetPackageRead)
def get_package(package_id: int, db: Session = Depends(get_db)):
    """Get a single package."""
    return package_service.get_package(db, package_id)


@router.put("/{package_id}", response_model=InternetPackageRead)
def update_package(
    package_id: int, payload: InternetPackageUpdate, db: Session = Depends(get_db)
):
    """Update a package and re-apply it to the device profile/limitation."""
    return package_service.update_package(
        db, package_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/{package_id}", status_code=204)
def delete_package(
    package_id: int,
    remove_on_device: bool = Query(
        default=False, description="Also delete the profile/limitation on the device"
    ),
    db: Session = Depends(get_db),
):
    """Delete a package definition."""
    package_service.delete_package(db, package_id, remove_on_device=remove_on_device)
    return None
