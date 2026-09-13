"""BPMS user and MikroTik user-mapping management."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import (
    BpmsUser,
    LogLevel,
    MappingStatus,
    MikrotikDevice,
    MikrotikUserMapping,
)
from app.services import device_service
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError


def get_user(db: Session, user_id: int) -> BpmsUser:
    user = db.get(BpmsUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def get_user_by_bpms_id(db: Session, bpms_user_id: str) -> BpmsUser:
    user = (
        db.query(BpmsUser).filter(BpmsUser.bpms_user_id == bpms_user_id).first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="BPMS user not found")
    return user


def list_users(db: Session, only_active: bool = False) -> list[BpmsUser]:
    query = db.query(BpmsUser)
    if only_active:
        query = query.filter(BpmsUser.is_active.is_(True))
    return query.order_by(BpmsUser.id).all()


def create_user(
    db: Session,
    *,
    username: str,
    bpms_user_id: str | None = None,
    full_name: str | None = None,
    password: str | None = None,
    is_active: bool = True,
) -> BpmsUser:
    if db.query(BpmsUser).filter(BpmsUser.username == username).first():
        raise HTTPException(status_code=400, detail="Username already exists")
    if (
        bpms_user_id
        and db.query(BpmsUser).filter(BpmsUser.bpms_user_id == bpms_user_id).first()
    ):
        raise HTTPException(status_code=400, detail="BPMS user id already exists")

    user = BpmsUser(
        username=username,
        bpms_user_id=bpms_user_id,
        full_name=full_name,
        password=password,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_operation(
        db,
        action="user.create",
        entity_type="bpms_user",
        entity_id=user.id,
        message=f"User {user.username} created",
    )
    return user


def update_user(db: Session, user_id: int, updates: dict[str, Any]) -> BpmsUser:
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    user = get_user(db, user_id)

    # If password is being updated, propagate to mapped devices first
    if "password" in updates:
        new_password = updates.pop("password")
        update_password(db, user_id, new_password)
        user = get_user(db, user_id)

    for field, value in updates.items():
        setattr(user, field, value)

    if updates:
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def delete_user(db: Session, user_id: int, remove_on_devices: bool = True) -> None:
    user = get_user(db, user_id)

    if remove_on_devices:
        for mapping in list(user.mappings):
            device = db.get(MikrotikDevice, mapping.device_id)
            if not device:
                continue
            client = device_service.get_client(device)
            try:
                client.remove_user(mapping.mikrotik_username)
            except MikrotikError as exc:
                log_operation(
                    db,
                    action="user.delete",
                    level=LogLevel.ERROR,
                    entity_type="bpms_user",
                    entity_id=user.id,
                    message=f"Failed to remove user on device {device.name}: {exc}",
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
                )

    db.delete(user)
    db.commit()
    log_operation(
        db,
        action="user.delete",
        entity_type="bpms_user",
        entity_id=user_id,
        message="User removed",
    )


def update_password(db: Session, user_id: int, new_password: str) -> BpmsUser:
    """Change the user's password locally and on every mapped device."""
    user = get_user(db, user_id)

    # If the user has mapped devices, update each device first.
    # If any device fails, do NOT update the password in the database!
    for mapping in user.mappings:
        device = db.get(MikrotikDevice, mapping.device_id)
        if not device:
            continue
        client = device_service.get_client(device)
        try:
            client.update_user_password(mapping.mikrotik_username, new_password)
        except MikrotikError as exc:
            log_operation(
                db,
                action="user.password",
                level=LogLevel.ERROR,
                entity_type="bpms_user",
                entity_id=user.id,
                message=f"Password update failed on device {device.name}: {exc}",
            )
            raise HTTPException(
                status_code=502,
                detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
            )

    user.password = new_password
    db.add(user)
    db.commit()
    db.refresh(user)

    log_operation(
        db,
        action="user.password",
        level=LogLevel.INFO,
        entity_type="bpms_user",
        entity_id=user.id,
        message=f"Password updated for {user.username}",
    )
    return user


# --------------------------------------------------------------------------- #
# Mappings
# --------------------------------------------------------------------------- #
def get_mapping(
    db: Session, user_id: int, device_id: int
) -> Optional[MikrotikUserMapping]:
    return (
        db.query(MikrotikUserMapping)
        .filter(
            MikrotikUserMapping.user_id == user_id,
            MikrotikUserMapping.device_id == device_id,
        )
        .first()
    )


def get_or_create_mapping(
    db: Session,
    *,
    user: BpmsUser,
    device: MikrotikDevice,
    mikrotik_username: str | None = None,
    commit: bool = True,
) -> MikrotikUserMapping:
    mapping = get_mapping(db, user.id, device.id)
    if mapping:
        return mapping

    mapping = MikrotikUserMapping(
        user_id=user.id,
        device_id=device.id,
        mikrotik_username=mikrotik_username or user.username,
        status=MappingStatus.ACTIVE,
    )
    db.add(mapping)
    if commit:
        db.commit()
        db.refresh(mapping)
    return mapping


def list_mappings(db: Session, user_id: int) -> list[MikrotikUserMapping]:
    return (
        db.query(MikrotikUserMapping)
        .filter(MikrotikUserMapping.user_id == user_id)
        .order_by(MikrotikUserMapping.id)
        .all()
    )


def sync_users_to_device(
    db: Session,
    *,
    device_id: int,
    user_ids: list[int] | None = None,
    create_missing_on_device: bool = True,
) -> dict[str, Any]:
    """Make sure local users exist on the device and mappings are up to date.

    This is the manual counterpart of the scheduled BPMS synchronization that
    will be added with the BPMS client.
    """
    device = device_service.get_device(db, device_id)
    client = device_service.get_client(device)

    # First verify device connectivity
    try:
        device_service.check_connectivity(
            host=device.host,
            port=device.api_port,
            username=device.username,
            password=device.password,
            use_ssl=device.use_ssl,
        )
    except HTTPException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc.detail}",
        )

    query = db.query(BpmsUser).filter(BpmsUser.is_active.is_(True))
    if user_ids:
        query = query.filter(BpmsUser.id.in_(user_ids))
    users = query.all()

    created = 0
    already = 0
    failed = 0
    errors: list[str] = []

    for user in users:
        mapping = get_or_create_mapping(db, user=user, device=device, commit=False)
        try:
            exists = client.user_exists(mapping.mikrotik_username)
            if exists:
                already += 1
                mapping.status = MappingStatus.ACTIVE
            elif create_missing_on_device:
                um_id = client.ensure_user(
                    mapping.mikrotik_username, user.password or ""
                )
                mapping.um_user_id = um_id
                mapping.status = MappingStatus.ACTIVE
                created += 1
            else:
                mapping.status = MappingStatus.MISSING_ON_DEVICE
            mapping.last_synced_at = datetime.utcnow()
            user.synced_at = datetime.utcnow()
            db.add(mapping)
            db.add(user)
        except MikrotikError as exc:
            failed += 1
            errors.append(f"{user.username}: {exc}")

    if users and failed == len(users):
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {'; '.join(errors)}",
        )

    db.commit()

    result = {
        "device_id": device.id,
        "processed": len(users),
        "created_on_device": created,
        "already_present": already,
        "failed": failed,
        "errors": errors,
    }
    log_operation(
        db,
        action="user.sync",
        level=LogLevel.WARNING if failed else LogLevel.INFO,
        entity_type="mikrotik_device",
        entity_id=device.id,
        message=f"Synced {len(users)} users to {device.name}",
        payload=result,
    )
    return result
