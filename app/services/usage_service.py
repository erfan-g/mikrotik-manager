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
    InternetPackage,
    LogLevel,
    MappingStatus,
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
        raise HTTPException(status_code=502, detail=f"Failed to read device: {exc}")

    expected_package: Optional[InternetPackage] = None
    if mapping and mapping.current_package_id:
        expected_package = db.get(InternetPackage, mapping.current_package_id)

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
