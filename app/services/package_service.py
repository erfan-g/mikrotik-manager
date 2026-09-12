"""Global internet-package catalog management.

Packages are defined once in the local database. Their User Manager profile and
limitation are provisioned lazily on a target MikroTik during a charge or sync.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import InternetPackage
from app.services.log_service import log_operation
from app.services.mikrotik_client import UserManagerClient


def _gb_to_bytes(gb: float | None) -> int | None:
    return UserManagerClient.gb_to_bytes(gb) if gb is not None else None


def get_package(db: Session, package_id: int) -> InternetPackage:
    package = db.get(InternetPackage, package_id)
    if not package:
        raise HTTPException(status_code=404, detail="Package not found")
    return package


def get_package_by_code(db: Session, code: str) -> InternetPackage:
    package = db.query(InternetPackage).filter(InternetPackage.code == code).first()
    if not package:
        raise HTTPException(status_code=404, detail=f"Package '{code}' not found")
    return package


def list_packages(db: Session, only_active: bool = False) -> list[InternetPackage]:
    query = db.query(InternetPackage)
    if only_active:
        query = query.filter(InternetPackage.is_active.is_(True))
    return query.order_by(InternetPackage.id).all()


def create_package(
    db: Session,
    *,
    code: str,
    name: str,
    description: str | None = None,
    profile_name: str | None = None,
    limitation_name: str | None = None,
    data_limit_gb: float | None = None,
    validity_days: int | None = None,
    rate_limit: str | None = None,
    shared_users: int | None = None,
    is_active: bool = True,
) -> InternetPackage:
    """Create a global package without contacting a MikroTik device."""
    if db.query(InternetPackage).filter(InternetPackage.code == code).first():
        raise HTTPException(status_code=400, detail="Package code already exists")

    profile_name = profile_name or f"pkg_{code}"
    data_limit_bytes = _gb_to_bytes(data_limit_gb)
    if limitation_name is None and (data_limit_bytes or rate_limit):
        limitation_name = f"lim_{code}"

    package = InternetPackage(
        code=code,
        name=name,
        description=description,
        profile_name=profile_name,
        limitation_name=limitation_name,
        data_limit_bytes=data_limit_bytes,
        validity_days=validity_days,
        rate_limit=rate_limit,
        shared_users=shared_users,
        is_active=is_active,
    )
    db.add(package)
    db.commit()
    db.refresh(package)

    log_operation(
        db,
        action="package.create",
        entity_type="internet_package",
        entity_id=package.id,
        message=f"Global package {package.code} created",
        payload={
            "profile": profile_name,
            "limitation": limitation_name,
            "data_limit_bytes": data_limit_bytes,
            "validity_days": validity_days,
        },
    )
    return package


def update_package(
    db: Session, package_id: int, updates: dict[str, Any]
) -> InternetPackage:
    """Update the global catalog definition.

    The amended definition is applied to a device the next time it is charged
    against or synchronized.
    """
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    package = get_package(db, package_id)
    if "data_limit_gb" in updates:
        package.data_limit_bytes = _gb_to_bytes(updates.pop("data_limit_gb"))
        if package.data_limit_bytes and not package.limitation_name:
            package.limitation_name = f"lim_{package.code}"

    for field, value in updates.items():
        setattr(package, field, value)

    db.add(package)
    db.commit()
    db.refresh(package)

    log_operation(
        db,
        action="package.update",
        entity_type="internet_package",
        entity_id=package.id,
        message=f"Global package {package.code} updated",
    )
    return package


def delete_package(db: Session, package_id: int) -> None:
    """Delete a global package definition without removing device objects."""
    package = get_package(db, package_id)
    db.delete(package)
    db.commit()
    log_operation(
        db,
        action="package.delete",
        entity_type="internet_package",
        entity_id=package_id,
        message="Global package removed; device profiles were left untouched",
    )


def provision_package(client: UserManagerClient, package: InternetPackage) -> None:
    """Ensure a global catalog package exists on one MikroTik device."""
    client.ensure_package(
        profile_name=package.profile_name,
        limitation_name=package.limitation_name,
        data_limit_bytes=package.data_limit_bytes,
        validity_days=package.validity_days,
        rate_limit=package.rate_limit,
    )
    package.synced_at = datetime.utcnow()
