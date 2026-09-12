"""Internet package catalog endpoints (`/api/packages`)."""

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
    """Define a global internet package.

    The User Manager profile is provisioned on a device only when it is used by
    a charge or reconciliation operation.
    """
    return package_service.create_package(
        db,
        code=payload.code,
        name=payload.name,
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
    only_active: bool = Query(default=False), db: Session = Depends(get_db)
):
    """List global internet packages."""
    return package_service.list_packages(db, only_active=only_active)


@router.get("/{package_id}", response_model=InternetPackageRead)
def get_package(package_id: int, db: Session = Depends(get_db)):
    """Get a single package."""
    return package_service.get_package(db, package_id)


@router.put("/{package_id}", response_model=InternetPackageRead)
def update_package(
    package_id: int, payload: InternetPackageUpdate, db: Session = Depends(get_db)
):
    """Update a global package; changes apply on the next charge or sync."""
    return package_service.update_package(
        db, package_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/{package_id}", status_code=204)
def delete_package(package_id: int, db: Session = Depends(get_db)):
    """Delete a global package definition without deleting device profiles."""
    package_service.delete_package(db, package_id)
    return None
