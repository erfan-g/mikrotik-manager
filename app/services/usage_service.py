"""Usage / remaining-quota reading and snapshotting.

The MikroTik device is the source of truth for the real internet status. The
local database only caches it, so every read also detects *conflicts* (state
changed manually on the router) and stores a snapshot.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import (
    BpmsUser,
    InternetPackage,
    LogLevel,
    MappingStatus,
    MikrotikUserMapping,
    UsageSnapshot,
)
from app.services import device_service, user_service
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError


def refresh_user_status(
    db: Session, *, user_id: int, device_id: int, store_snapshot: bool = True
) -> dict[str, Any]:
    """Read the live state of a user from the device and reconcile it."""
    user = user_service.get_user(db, user_id)
    device = device_service.get_device(db, device_id)
    mapping = user_service.get_mapping(db, user.id, device.id)
    username = mapping.mikrotik_username if mapping else user.username

    client = device_service.get_client(device)
    try:
        state = client.get_user_state(username)
    except MikrotikError as exc:
        log_operation(
            db,
            action="usage.refresh",
            level=LogLevel.ERROR,
            entity_type="bpms_user",
            entity_id=user.id,
            message=str(exc),
        )
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )

    expected_package: Optional[InternetPackage] = None
    if mapping and mapping.current_package_id:
        expected_package = db.get(InternetPackage, mapping.current_package_id)

    state = _with_usage_offset(state, mapping.usage_offset_bytes if mapping else 0)
    conflict, detail = _detect_conflict(state, expected_package)

    now = datetime.utcnow()
    if mapping:
        if not state["exists"]:
            mapping.status = MappingStatus.MISSING_ON_DEVICE
        elif state.get("disabled"):
            mapping.status = MappingStatus.DISABLED
        else:
            mapping.status = MappingStatus.ACTIVE
        mapping.last_synced_at = now
        db.add(mapping)

    if store_snapshot:
        snapshot = UsageSnapshot(
            user_id=user.id,
            device_id=device.id,
            limit_bytes=state.get("limit_bytes"),
            consumed_bytes=state.get("consumed_bytes", 0),
            remaining_bytes=state.get("remaining_bytes"),
            valid_until=mapping.valid_until if mapping else None,
            profile_name=state.get("profile"),
            disabled=bool(state.get("disabled")),
            has_conflict=conflict,
            conflict_detail=detail,
            captured_at=now,
        )
        db.add(snapshot)

    db.commit()

    if conflict:
        log_operation(
            db,
            action="usage.conflict",
            level=LogLevel.WARNING,
            entity_type="bpms_user",
            entity_id=user.id,
            message=detail,
            payload={"device_state": state},
        )

    return {
        "user_id": user.id,
        "device_id": device.id,
        "username": username,
        "exists_on_device": bool(state.get("exists")),
        "disabled": state.get("disabled"),
        "profile": state.get("profile"),
        "package_id": expected_package.id if expected_package else None,
        "package_code": expected_package.code if expected_package else None,
        "limit_bytes": state.get("limit_bytes"),
        "consumed_bytes": state.get("consumed_bytes", 0),
        "remaining_bytes": state.get("remaining_bytes"),
        "active_sessions": state.get("active_sessions", 0),
        "valid_until": mapping.valid_until if mapping else None,
        "has_conflict": conflict,
        "conflict_detail": detail,
        "captured_at": now,
    }


def capture_device_snapshots(db: Session, *, device_id: int) -> list[dict[str, Any]]:
    """Refresh live status and capture snapshots for every user on one device.

    Operates identically to refresh_user_status, but executed across all users
    mapped to or discovered on this device. Returns a list of InternetStatusRead dicts.
    """
    device = device_service.get_device(db, device_id)
    client = device_service.get_client(device)
    try:
        device_users = client.list_users()
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )

    # 1. Fetch existing mappings for this device
    mappings = (
        db.query(MikrotikUserMapping)
        .filter(MikrotikUserMapping.device_id == device.id)
        .all()
    )
    mappings_by_username = {mapping.mikrotik_username: mapping for mapping in mappings}
    users_by_username = {
        user.username: user
        for user in db.query(BpmsUser).filter(BpmsUser.is_active.is_(True)).all()
    }

    # 2. Check if any untracked users on the device match active BPMS users
    for entry in device_users:
        name = entry.get("name")
        if not name:
            continue
        username = str(name)
        if username not in mappings_by_username:
            user = users_by_username.get(username)
            if user:
                mapping = user_service.get_or_create_mapping(
                    db, user=user, device=device, mikrotik_username=username, commit=False
                )
                mappings_by_username[username] = mapping

    db.commit()

    # 3. Re-fetch all mappings for this device and refresh live status for each user
    all_mappings = (
        db.query(MikrotikUserMapping)
        .filter(MikrotikUserMapping.device_id == device.id)
        .all()
    )

    results: list[dict[str, Any]] = []
    for mapping in all_mappings:
        user_status = refresh_user_status(
            db,
            user_id=mapping.user_id,
            device_id=device.id,
            store_snapshot=True,
        )
        results.append(user_status)

    return results


def get_device_users_status(
    db: Session, *, device_id: int, refresh: bool = False
) -> list[dict[str, Any]]:
    """Return current status of all users on a device.

    If refresh is True, triggers live refresh from the router.
    If refresh is False, returns the latest cached snapshot for each user.
    """
    if refresh:
        return capture_device_snapshots(db, device_id=device_id)

    device = device_service.get_device(db, device_id)
    mappings = (
        db.query(MikrotikUserMapping)
        .filter(MikrotikUserMapping.device_id == device.id)
        .all()
    )

    results: list[dict[str, Any]] = []
    for mapping in mappings:
        user = mapping.user
        if not user:
            continue
        snapshot = latest_snapshot(db, user_id=user.id, device_id=device.id)
        if snapshot:
            package = mapping.current_package
            results.append({
                "user_id": user.id,
                "device_id": device.id,
                "username": mapping.mikrotik_username or user.username,
                "exists_on_device": mapping.status != MappingStatus.MISSING_ON_DEVICE,
                "disabled": snapshot.disabled,
                "profile": snapshot.profile_name,
                "package_id": package.id if package else None,
                "package_code": package.code if package else None,
                "limit_bytes": snapshot.limit_bytes,
                "consumed_bytes": snapshot.consumed_bytes,
                "remaining_bytes": snapshot.remaining_bytes,
                "active_sessions": 0,
                "valid_until": snapshot.valid_until,
                "has_conflict": snapshot.has_conflict,
                "conflict_detail": snapshot.conflict_detail,
                "captured_at": snapshot.captured_at,
            })
        else:
            # If no cached snapshot exists yet, fetch live
            results.append(
                refresh_user_status(
                    db, user_id=user.id, device_id=device.id, store_snapshot=True
                )
            )

    return results


def _with_usage_offset(state: dict[str, Any], usage_offset_bytes: int) -> dict[str, Any]:
    """Add preserved historical usage after a User Manager account recreation."""
    offset = max(usage_offset_bytes, 0)
    if not offset:
        return state
    adjusted = dict(state)
    consumed = int(adjusted.get("consumed_bytes") or 0) + offset
    adjusted["consumed_bytes"] = consumed
    limit = adjusted.get("limit_bytes")
    adjusted["remaining_bytes"] = max(int(limit) - consumed, 0) if limit else None
    return adjusted


def _detect_conflict(
    state: dict[str, Any], expected_package: Optional[InternetPackage]
) -> tuple[bool, Optional[str]]:
    """Compare device state with what the database expects."""
    if expected_package is None:
        if state.get("exists") and state.get("profile"):
            return (
                True,
                f"Device profile '{state['profile']}' is not tracked in the database",
            )
        return False, None

    if not state.get("exists"):
        return True, "User is expected on the device but was not found"

    if state.get("profile") != expected_package.profile_name:
        return (
            True,
            (
                f"Expected profile '{expected_package.profile_name}' but device "
                f"reports '{state.get('profile')}'"
            ),
        )

    expected_limit = expected_package.data_limit_bytes
    device_limit = state.get("limit_bytes")
    if expected_limit and device_limit and expected_limit != device_limit:
        return (
            True,
            f"Expected quota {expected_limit} bytes but device reports {device_limit}",
        )

    return False, None


def latest_snapshot(
    db: Session, *, user_id: int, device_id: int
) -> Optional[UsageSnapshot]:
    return (
        db.query(UsageSnapshot)
        .filter(
            UsageSnapshot.user_id == user_id,
            UsageSnapshot.device_id == device_id,
        )
        .order_by(UsageSnapshot.captured_at.desc())
        .first()
    )


def list_snapshots(
    db: Session, *, user_id: int, device_id: Optional[int] = None, limit: int = 50
) -> list[UsageSnapshot]:
    query = db.query(UsageSnapshot).filter(UsageSnapshot.user_id == user_id)
    if device_id is not None:
        query = query.filter(UsageSnapshot.device_id == device_id)
    return (
        query.order_by(UsageSnapshot.captured_at.desc()).limit(min(limit, 500)).all()
    )
