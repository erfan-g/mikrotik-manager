"""Internet package (service catalog) management.

Profiles and limitations are defined once per package on the MikroTik device.
Charging a user only assigns an existing profile, so no per-purchase objects are
created on the router.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import InternetPackage, LogLevel
from app.services import device_service
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError, UserManagerClient


def _gb_to_bytes(gb: float | None) -> int | None:
    if gb is None:
        return None
    return UserManagerClient.gb_to_bytes(gb)


def get_package(db: Session, package_id: int) -> InternetPackage:
    package = db.get(InternetPackage, package_id)
    if not package:
        raise HTTPException(status_code=404, detail="Package not found")
    return package


def get_package_by_code(db: Session, device_id: int, code: str) -> InternetPackage:
    package = (
        db.query(InternetPackage)
        .filter(
            InternetPackage.device_id == device_id,
            InternetPackage.code == code,
        )
        .first()
    )
    if not package:
        raise HTTPException(
            status_code=404, detail=f"Package '{code}' not found on this device"
        )
    return package


def list_packages(
    db: Session, device_id: Optional[int] = None, only_active: bool = False
) -> list[InternetPackage]:
    query = db.query(InternetPackage)
    if device_id is not None:
        query = query.filter(InternetPackage.device_id == device_id)
    if only_active:
        query = query.filter(InternetPackage.is_active.is_(True))
    return query.order_by(InternetPackage.id).all()


def create_package(
    db: Session,
    *,
    code: str,
    name: str,
    device_id: int,
    description: str | None = None,
    profile_name: str | None = None,
    limitation_name: str | None = None,
    data_limit_gb: float | None = None,
    validity_days: int | None = None,
    rate_limit: str | None = None,
    shared_users: int | None = None,
    is_active: bool = True,
) -> InternetPackage:
    """Define a package and provision its profile/limitation on the device."""
    device = device_service.get_device(db, device_id)

    exists = (
        db.query(InternetPackage)
        .filter(
            InternetPackage.device_id == device_id, InternetPackage.code == code
        )
        .first()
    )
    if exists:
        raise HTTPException(
            status_code=400, detail="Package code already exists on this device"
        )

    profile_name = profile_name or f"pkg_{code}"
    data_limit_bytes = _gb_to_bytes(data_limit_gb)
    if limitation_name is None and (data_limit_bytes or rate_limit):
        limitation_name = f"lim_{code}"

    client = device_service.get_client(device)
    try:
        client.ensure_package(
            profile_name=profile_name,
            limitation_name=limitation_name,
            data_limit_bytes=data_limit_bytes,
            validity_days=validity_days,
            rate_limit=rate_limit,
        )
    except MikrotikError as exc:
        log_operation(
            db,
            action="package.create",
            level=LogLevel.ERROR,
            entity_type="internet_package",
            entity_id=code,
            message=str(exc),
        )
        raise HTTPException(
            status_code=502, detail=f"Failed to provision package on device: {exc}"
        )

    package = InternetPackage(
        code=code,
        name=name,
        description=description,
        device_id=device.id,
        profile_name=profile_name,
        limitation_name=limitation_name,
        data_limit_bytes=data_limit_bytes,
        validity_days=validity_days,
        rate_limit=rate_limit,
        shared_users=shared_users,
        is_active=is_active,
        synced_at=datetime.utcnow(),
    )
    db.add(package)
    db.commit()
    db.refresh(package)

    log_operation(
        db,
        action="package.create",
        entity_type="internet_package",
        entity_id=package.id,
        message=f"Package {package.code} provisioned as profile {profile_name}",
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
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    package = get_package(db, package_id)
    device = device_service.get_device(db, package.device_id)

    if "data_limit_gb" in updates:
        package.data_limit_bytes = _gb_to_bytes(updates.pop("data_limit_gb"))
        if package.data_limit_bytes and not package.limitation_name:
            package.limitation_name = f"lim_{package.code}"

    for field, value in updates.items():
        setattr(package, field, value)

    client = device_service.get_client(device)
    try:
        client.ensure_package(
            profile_name=package.profile_name,
            limitation_name=package.limitation_name,
            data_limit_bytes=package.data_limit_bytes,
            validity_days=package.validity_days,
            rate_limit=package.rate_limit,
        )
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502, detail=f"Failed to update package on device: {exc}"
        )

    package.synced_at = datetime.utcnow()
    db.add(package)
    db.commit()
    db.refresh(package)

    log_operation(
        db,
        action="package.update",
        entity_type="internet_package",
        entity_id=package.id,
        message=f"Package {package.code} updated",
    )
    return package


def delete_package(db: Session, package_id: int, remove_on_device: bool = False) -> None:
    package = get_package(db, package_id)
    device = device_service.get_device(db, package.device_id)

    if remove_on_device:
        client = device_service.get_client(device)
        try:
            client.remove_package(package.profile_name, package.limitation_name)
        except MikrotikError as exc:
            raise HTTPException(
                status_code=502, detail=f"Failed to remove package on device: {exc}"
            )

    db.delete(package)
    db.commit()
    log_operation(
        db,
        action="package.delete",
        entity_type="internet_package",
        entity_id=package_id,
        message="Package removed",
        payload={"removed_on_device": remove_on_device},
    )
