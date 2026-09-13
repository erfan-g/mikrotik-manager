"""Internet charge processing.

A charge request is **idempotent**: the same ``request_id`` is never applied to
the device twice. A request goes through the states
``pending -> in_progress -> success | failed`` and a failed request can be
retried without creating a new record.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import (
    BpmsUser,
    ChargeRequest,
    ChargeSource,
    ChargeStatus,
    InternetPackage,
    LogLevel,
    MappingStatus,
    MikrotikDevice,
)
from app.services import device_service, package_service, user_service
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError


def get_charge(db: Session, request_id: str) -> ChargeRequest:
    charge = (
        db.query(ChargeRequest).filter(ChargeRequest.request_id == request_id).first()
    )
    if not charge:
        raise HTTPException(status_code=404, detail="Charge request not found")
    return charge


def list_charges(
    db: Session,
    *,
    user_id: Optional[int] = None,
    device_id: Optional[int] = None,
    status: Optional[ChargeStatus] = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ChargeRequest]:
    query = db.query(ChargeRequest)
    if user_id is not None:
        query = query.filter(ChargeRequest.user_id == user_id)
    if device_id is not None:
        query = query.filter(ChargeRequest.device_id == device_id)
    if status is not None:
        query = query.filter(ChargeRequest.status == status)
    return (
        query.order_by(ChargeRequest.created_at.desc())
        .offset(offset)
        .limit(min(limit, 500))
        .all()
    )


def _resolve_user(
    db: Session, user_id: Optional[int], bpms_user_id: Optional[str]
) -> BpmsUser:
    if user_id is not None:
        return user_service.get_user(db, user_id)
    return user_service.get_user_by_bpms_id(db, bpms_user_id or "")


def _resolve_package(
    db: Session, package_id: Optional[int], package_code: Optional[str]
) -> InternetPackage:
    if package_id is not None:
        package = package_service.get_package(db, package_id)
    else:
        package = package_service.get_package_by_code(db, package_code or "")

    if not package.is_active:
        raise HTTPException(status_code=400, detail="Package is not active")
    return package


def create_charge(
    db: Session,
    *,
    request_id: str,
    device_id: int,
    transaction_id: Optional[str] = None,
    user_id: Optional[int] = None,
    bpms_user_id: Optional[str] = None,
    package_id: Optional[int] = None,
    package_code: Optional[str] = None,
    source: ChargeSource = ChargeSource.MANUAL,
) -> ChargeRequest:
    """Register and apply a charge request (idempotent on ``request_id``)."""
    existing = (
        db.query(ChargeRequest).filter(ChargeRequest.request_id == request_id).first()
    )
    if existing:
        log_operation(
            db,
            action="charge.duplicate",
            entity_type="charge_request",
            entity_id=existing.id,
            request_id=request_id,
            message="Duplicate charge request ignored",
            payload={"status": existing.status.value},
        )
        if existing.status == ChargeStatus.FAILED:
            # A previously failed request is re-attempted instead of duplicated.
            return apply_charge(db, existing)
        return existing

    device = device_service.get_device(db, device_id)
    user = _resolve_user(db, user_id, bpms_user_id)
    package = _resolve_package(db, package_id, package_code)

    if (
        transaction_id
        and db.query(ChargeRequest)
        .filter(ChargeRequest.transaction_id == transaction_id)
        .first()
    ):
        raise HTTPException(status_code=409, detail="Transaction id already used")

    charge = ChargeRequest(
        request_id=request_id,
        transaction_id=transaction_id,
        user_id=user.id,
        device_id=device.id,
        package_id=package.id,
        source=source,
        status=ChargeStatus.PENDING,
    )
    db.add(charge)
    db.commit()
    db.refresh(charge)

    log_operation(
        db,
        action="charge.create",
        entity_type="charge_request",
        entity_id=charge.id,
        request_id=request_id,
        message=f"Charge registered for {user.username} / package {package.code}",
    )

    return apply_charge(db, charge)


def retry_charge(db: Session, request_id: str) -> ChargeRequest:
    """Retry a pending or failed charge request."""
    charge = get_charge(db, request_id)
    if charge.status == ChargeStatus.SUCCESS:
        raise HTTPException(
            status_code=409, detail="Charge already applied successfully"
        )
    return apply_charge(db, charge)


def delete_charge(db: Session, request_id: str) -> None:
    """Remove a charge record without changing live RouterOS access.

    This is intentionally database-only. A removed successful charge is no
    longer eligible for database-to-device restoration during synchronization.
    """
    charge = get_charge(db, request_id)
    charge_id = charge.id
    db.delete(charge)
    db.commit()
    log_operation(
        db,
        action="charge.delete",
        entity_type="charge_request",
        entity_id=charge_id,
        request_id=request_id,
        message="Charge record removed; RouterOS access was left unchanged",
    )


def apply_charge(db: Session, charge: ChargeRequest) -> ChargeRequest:
    """Apply a charge on the MikroTik device and record the outcome."""
    if charge.status == ChargeStatus.SUCCESS:
        return charge

    device: MikrotikDevice = device_service.get_device(db, charge.device_id)
    user: BpmsUser = user_service.get_user(db, charge.user_id)
    package: InternetPackage = package_service.get_package(db, charge.package_id)

    charge.status = ChargeStatus.IN_PROGRESS
    charge.attempts += 1
    db.add(charge)
    db.commit()

    mapping = user_service.get_or_create_mapping(db, user=user, device=device)
    client = device_service.get_client(device)

    try:
        # Packages are global catalog entries. Materialize the required User
        # Manager profile/limitation on this device only when it is used.
        package_service.provision_package(client, package)
        result = client.assign_package(
            username=mapping.mikrotik_username,
            password=user.password or "",
            profile_name=package.profile_name,
            shared_users=package.shared_users,
        )
    except MikrotikError as exc:
        err_msg = f"Cannot connect to MikroTik device '{device.name}': {exc}"
        charge.status = ChargeStatus.FAILED
        charge.last_error = err_msg
        db.add(charge)
        db.commit()
        db.refresh(charge)
        log_operation(
            db,
            action="charge.failed",
            level=LogLevel.ERROR,
            entity_type="charge_request",
            entity_id=charge.id,
            request_id=charge.request_id,
            message=err_msg,
            payload={"attempts": charge.attempts},
        )
        return charge

    now = datetime.utcnow()
    valid_until = (
        now + timedelta(days=package.validity_days) if package.validity_days else None
    )

    charge.status = ChargeStatus.SUCCESS
    charge.last_error = None
    charge.applied_at = now
    charge.valid_until = valid_until
    charge.result = {
        "profile": package.profile_name,
        "username": mapping.mikrotik_username,
        "um_user_id": result.get("um_user_id"),
        "already_assigned": result.get("already_assigned", False),
        "data_limit_bytes": package.data_limit_bytes,
        "validity_days": package.validity_days,
    }

    mapping.current_package_id = package.id
    mapping.valid_until = valid_until
    mapping.status = MappingStatus.ACTIVE
    mapping.um_user_id = result.get("um_user_id") or mapping.um_user_id
    mapping.last_synced_at = now

    db.add(charge)
    db.add(mapping)
    db.commit()
    db.refresh(charge)

    log_operation(
        db,
        action="charge.success",
        entity_type="charge_request",
        entity_id=charge.id,
        request_id=charge.request_id,
        message=(
            f"Package {package.code} applied to {mapping.mikrotik_username} "
            f"on {device.name}"
        ),
        payload=charge.result,
    )
    return charge
