"""User endpoints (`/api/users`).

Users are owned by BPMS; this service keeps a local copy plus the mapping to the
MikroTik User Manager user, and exposes the live internet status.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    BpmsUserCreate,
    BpmsUserRead,
    BpmsUserUpdate,
    InternetStatusRead,
    MappingRead,
    UsageSnapshotRead,
    PasswordUpdate,
    SessionRead,
    SharedUsersUpdate,
    UserSyncRequest,
    UserSyncResult,
)
from app.services import device_service, usage_service, user_service
from app.services.mikrotik_client import MikrotikError

router = APIRouter()


@router.post("", response_model=BpmsUserRead, status_code=201)
def create_user(payload: BpmsUserCreate, db: Session = Depends(get_db)):
    """Create a user locally (normally mirrored from BPMS)."""
    return user_service.create_user(
        db,
        username=payload.username,
        bpms_user_id=payload.bpms_user_id,
        full_name=payload.full_name,
        password=payload.password,
        is_active=payload.is_active,
    )


@router.get("", response_model=list[BpmsUserRead])
def list_users(
    only_active: bool = Query(default=False), db: Session = Depends(get_db)
):
    """List known users."""
    return user_service.list_users(db, only_active=only_active)


@router.post("/sync", response_model=UserSyncResult)
def sync_users(payload: UserSyncRequest, db: Session = Depends(get_db)):
    """Synchronize users towards a MikroTik device and refresh mappings."""
    return user_service.sync_users_to_device(
        db,
        device_id=payload.device_id,
        user_ids=payload.user_ids,
        create_missing_on_device=payload.create_missing_on_device,
    )


@router.get("/{user_id}", response_model=BpmsUserRead)
def get_user(user_id: int, db: Session = Depends(get_db)):
    """Get a single user."""
    return user_service.get_user(db, user_id)


@router.put("/{user_id}", response_model=BpmsUserRead)
def update_user(user_id: int, payload: BpmsUserUpdate, db: Session = Depends(get_db)):
    """Update user information."""
    return user_service.update_user(db, user_id, payload.model_dump(exclude_unset=True))


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    remove_on_devices: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    """Delete a user and optionally remove it from every mapped device."""
    user_service.delete_user(db, user_id, remove_on_devices=remove_on_devices)
    return None


@router.put("/{user_id}/password", response_model=BpmsUserRead)
def change_password(
    user_id: int, payload: PasswordUpdate, db: Session = Depends(get_db)
):
    """Change the user's password and propagate it to mapped devices."""
    return user_service.update_password(db, user_id, payload.new_password)


@router.get("/{user_id}/mappings", response_model=list[MappingRead])
def list_mappings(user_id: int, db: Session = Depends(get_db)):
    """List the MikroTik mappings of a user."""
    user_service.get_user(db, user_id)
    return user_service.list_mappings(db, user_id)


@router.get("/{user_id}/internet-status", response_model=InternetStatusRead)
def internet_status(
    user_id: int,
    device_id: int = Query(..., description="MikroTik device to read from"),
    refresh: bool = Query(
        default=False, description="Force reading from the device instead of cache"
    ),
    db: Session = Depends(get_db),
):
    """Return quota, consumption and remaining bytes for a user."""
    if not refresh:
        snapshot = usage_service.latest_snapshot(
            db, user_id=user_id, device_id=device_id
        )
        if snapshot:
            mapping = user_service.get_mapping(db, user_id, device_id)
            package = mapping.current_package if mapping else None
            return InternetStatusRead(
                user_id=user_id,
                device_id=device_id,
                username=mapping.mikrotik_username
                if mapping
                else user_service.get_user(db, user_id).username,
                exists_on_device=True,
                disabled=snapshot.disabled,
                profile=snapshot.profile_name,
                package_id=package.id if package else None,
                package_code=package.code if package else None,
                limit_bytes=snapshot.limit_bytes,
                consumed_bytes=snapshot.consumed_bytes,
                remaining_bytes=snapshot.remaining_bytes,
                valid_until=snapshot.valid_until,
                has_conflict=snapshot.has_conflict,
                conflict_detail=snapshot.conflict_detail,
                captured_at=snapshot.captured_at,
            )

    return usage_service.refresh_user_status(db, user_id=user_id, device_id=device_id)


@router.get("/{user_id}/snapshots", response_model=list[UsageSnapshotRead])
def list_snapshots(
    user_id: int,
    device_id: Optional[int] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Return stored usage snapshots, newest first."""
    user_service.get_user(db, user_id)
    return usage_service.list_snapshots(
        db, user_id=user_id, device_id=device_id, limit=limit
    )


@router.post("/{user_id}/refresh", response_model=InternetStatusRead)
def refresh_status(
    user_id: int,
    device_id: int = Query(..., description="MikroTik device to read from"),
    db: Session = Depends(get_db),
):
    """Read the live state from the device, store a snapshot and detect conflicts."""
    return usage_service.refresh_user_status(db, user_id=user_id, device_id=device_id)


# --------------------------------------------------------------------------- #
# Device-side user operations
# --------------------------------------------------------------------------- #
def _client_and_username(db: Session, user_id: int, device_id: int):
    user = user_service.get_user(db, user_id)
    device = device_service.get_device(db, device_id)
    mapping = user_service.get_mapping(db, user.id, device.id)
    username = mapping.mikrotik_username if mapping else user.username
    return device_service.get_client(device), username


@router.get("/{user_id}/sessions", response_model=list[SessionRead])
def list_sessions(
    user_id: int,
    device_id: int = Query(...),
    active: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    """List User Manager sessions of a user."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        return client.list_sessions(username, active_only=active)
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.delete("/{user_id}/sessions")
def terminate_sessions(
    user_id: int, device_id: int = Query(...), db: Session = Depends(get_db)
):
    """Terminate all active sessions of a user."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        return {"username": username, "terminated": client.terminate_sessions(username)}
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/{user_id}/enable")
def enable_user(
    user_id: int, device_id: int = Query(...), db: Session = Depends(get_db)
):
    """Enable the user on the device."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        client.enable_user(username)
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"username": username, "enabled": True}


@router.post("/{user_id}/disable")
def disable_user(
    user_id: int, device_id: int = Query(...), db: Session = Depends(get_db)
):
    """Disable the user on the device and drop active sessions."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        client.disable_user(username)
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"username": username, "enabled": False}


@router.post("/{user_id}/reset-usage")
def reset_usage(
    user_id: int, device_id: int = Query(...), db: Session = Depends(get_db)
):
    """Reset accounting counters of the user."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        client.reset_usage(username)
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"username": username, "reset": True}


@router.patch("/{user_id}/shared-users")
def update_shared_users(
    user_id: int,
    payload: SharedUsersUpdate,
    device_id: int = Query(...),
    db: Session = Depends(get_db),
):
    """Set the maximum number of simultaneous sessions for the user."""
    client, username = _client_and_username(db, user_id, device_id)
    try:
        client.set_shared_users(username, payload.shared_users)
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"username": username, "shared_users": payload.shared_users}


_ = Optional  # keep the import meaningful for future filters
