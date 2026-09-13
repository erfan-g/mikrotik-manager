"""Reconcile local active charges with MikroTik User Manager state."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.models import (
    BpmsUser,
    ChargeRequest,
    ChargeStatus,
    InternetPackage,
    LogLevel,
    MappingStatus,
    MikrotikDevice,
    MikrotikUserMapping,
    SyncJob,
    SyncJobStatus,
    SyncJobType,
    UsageSnapshot,
)
from app.services import device_service, user_service
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError


def sync_mikrotik_device(db: Session, *, device_id: int) -> dict[str, Any]:
    """Restore active charged users and catalog packages on one device.

    A missing User Manager user is created only when a successful charge for the
    user/device is still active. Its stored ``valid_until`` is restored as an
    absolute RouterOS disable schedule, preventing the restore from extending a
    finite subscription. RouterOS-only users are never deleted.
    """
    device = device_service.get_device(db, device_id)
    job = SyncJob(
        job_type=SyncJobType.MIKROTIK_PULL,
        status=SyncJobStatus.RUNNING,
        device_id=device.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    counters: dict[str, Any] = {
        "users_processed": 0,
        "users_created_on_device": 0,
        "users_skipped_without_active_charge": 0,
        "users_already_on_device": 0,
        "packages_restored": 0,
        "mappings_synced": 0,
        "snapshots_created": 0,
        "untracked_on_device": 0,
        "errors": [],
    }

    try:
        client = device_service.get_client(device)
        device_users = client.list_users()
    except MikrotikError as exc:
        err_msg = f"Cannot connect to MikroTik device '{device.name}': {exc}"
        counters["errors"].append(err_msg)
        _finish_job(db, job, device, counters)
        raise HTTPException(status_code=502, detail=err_msg)

    device_users_by_username: dict[str, dict[str, Any]] = {
        str(entry["name"]): entry
        for entry in device_users
        if entry.get("name") is not None
    }
    mappings = (
        db.query(MikrotikUserMapping)
        .filter(MikrotikUserMapping.device_id == device.id)
        .all()
    )
    mappings_by_user_id = {mapping.user_id: mapping for mapping in mappings}
    known_usernames = {mapping.mikrotik_username for mapping in mappings}

    packages = db.query(InternetPackage).order_by(InternetPackage.id).all()
    packages_by_profile = {package.profile_name: package for package in packages}
    verified_package_ids: set[int] = set()
    try:
        _restore_missing_packages(client, packages, counters, verified_package_ids)
    except MikrotikError as exc:
        counters["errors"].append(f"Unable to restore package catalog: {exc}")

    active_users = (
        db.query(BpmsUser)
        .filter(BpmsUser.is_active.is_(True))
        .order_by(BpmsUser.id)
        .all()
    )
    now = datetime.utcnow()

    for user in active_users:
        mapping = mappings_by_user_id.get(user.id)
        username = mapping.mikrotik_username if mapping else user.username
        device_entry = device_users_by_username.get(username)
        active_charge = _get_active_charge(db, user.id, device.id, now)

        if device_entry is None and active_charge is None:
            # Do not create a User Manager account merely because a local user
            # exists. A current successful charge is required for restoration.
            if mapping:
                mapping.status = MappingStatus.MISSING_ON_DEVICE
                mapping.last_synced_at = now
                db.add(mapping)
            counters["users_skipped_without_active_charge"] += 1
            continue

        if mapping is None:
            mapping = user_service.get_or_create_mapping(
                db, user=user, device=device, mikrotik_username=username, commit=False
            )
            mappings_by_user_id[user.id] = mapping
        known_usernames.add(mapping.mikrotik_username)
        counters["users_processed"] += 1

        try:
            if device_entry is None:
                # This branch is reachable only after the no-active-charge
                # guard above; keep the invariant explicit for type safety.
                assert active_charge is not None
                _restore_missing_user(
                    db,
                    client,
                    user=user,
                    mapping=mapping,
                    package=active_charge.package,
                    valid_until=active_charge.valid_until,
                    verified_package_ids=verified_package_ids,
                )
                counters["users_created_on_device"] += 1
            else:
                counters["users_already_on_device"] += 1
                um_user_id = device_entry.get(".id") or device_entry.get("id")
                if um_user_id is not None:
                    mapping.um_user_id = str(um_user_id)

            state = client.get_user_state(mapping.mikrotik_username)
            if active_charge is not None:
                expected_package = active_charge.package
                if state.get("profile") != expected_package.profile_name:
                    _ensure_package_on_device(
                        client, expected_package, verified_package_ids
                    )
                    result = client.assign_package(
                        username=mapping.mikrotik_username,
                        password=user.password or "",
                        profile_name=expected_package.profile_name,
                        shared_users=expected_package.shared_users,
                    )
                    mapping.um_user_id = result.get("um_user_id") or mapping.um_user_id
                    state = client.get_user_state(mapping.mikrotik_username)
                mapping.current_package_id = expected_package.id
                mapping.valid_until = active_charge.valid_until
                client.schedule_user_disable(
                    mapping.mikrotik_username, active_charge.valid_until
                )
        except MikrotikError as exc:
            mapping.status = MappingStatus.MISSING_ON_DEVICE
            mapping.last_synced_at = now
            db.add(mapping)
            counters["errors"].append(f"{mapping.mikrotik_username}: {exc}")
            continue

        _update_mapping_and_snapshot(
            db,
            user=user,
            device=device,
            mapping=mapping,
            state=state,
            packages_by_profile=packages_by_profile,
            preserve_current_package=active_charge is not None,
        )
        counters["mappings_synced"] += 1
        counters["snapshots_created"] += 1

    counters["untracked_on_device"] = len(
        set(device_users_by_username) - known_usernames
    )
    db.commit()
    return _finish_job(db, job, device, counters)


def _get_active_charge(
    db: Session, user_id: int, device_id: int, now: datetime
) -> Optional[ChargeRequest]:
    """Return the latest successful charge that has not expired."""
    return (
        db.query(ChargeRequest)
        .filter(
            ChargeRequest.user_id == user_id,
            ChargeRequest.device_id == device_id,
            ChargeRequest.status == ChargeStatus.SUCCESS,
            or_(
                ChargeRequest.valid_until.is_(None),
                ChargeRequest.valid_until > now,
            ),
        )
        .order_by(ChargeRequest.applied_at.desc(), ChargeRequest.id.desc())
        .first()
    )


def _restore_missing_user(
    db: Session,
    client,
    *,
    user: BpmsUser,
    mapping: MikrotikUserMapping,
    package: InternetPackage,
    valid_until: datetime | None,
    verified_package_ids: set[int],
) -> None:
    """Restore a charged user, package assignment, and absolute expiry."""
    _ensure_package_on_device(client, package, verified_package_ids)
    result = client.assign_package(
        username=mapping.mikrotik_username,
        password=user.password or "",
        profile_name=package.profile_name,
        shared_users=package.shared_users,
    )
    mapping.um_user_id = result.get("um_user_id") or mapping.um_user_id
    latest_snapshot = (
        db.query(UsageSnapshot)
        .filter(
            UsageSnapshot.user_id == user.id,
            UsageSnapshot.device_id == mapping.device_id,
        )
        .order_by(UsageSnapshot.captured_at.desc())
        .first()
    )
    mapping.usage_offset_bytes = latest_snapshot.consumed_bytes if latest_snapshot else 0
    mapping.current_package_id = package.id
    mapping.valid_until = valid_until
    mapping.status = MappingStatus.ACTIVE
    mapping.last_synced_at = datetime.utcnow()
    user.synced_at = mapping.last_synced_at
    client.schedule_user_disable(mapping.mikrotik_username, valid_until)


def _restore_missing_packages(
    client,
    packages: list[InternetPackage],
    counters: dict[str, Any],
    verified_package_ids: set[int],
) -> None:
    """Restore catalog packages whose profile or required limitation is absent."""
    profile_names = {
        str(entry["name"])
        for entry in client.list_profiles()
        if entry.get("name") is not None
    }
    limitation_names = {
        str(entry["name"])
        for entry in client.list_limitations()
        if entry.get("name") is not None
    }

    for package in packages:
        needs_limitation = bool(
            package.limitation_name
            and (package.data_limit_bytes is not None or package.rate_limit)
        )
        profile_missing = package.profile_name not in profile_names
        limitation_missing = bool(
            needs_limitation and package.limitation_name not in limitation_names
        )
        if profile_missing or limitation_missing:
            client.ensure_package(
                profile_name=package.profile_name,
                limitation_name=package.limitation_name,
                data_limit_bytes=package.data_limit_bytes,
                validity_days=package.validity_days,
                rate_limit=package.rate_limit,
            )
            counters["packages_restored"] += 1
        verified_package_ids.add(package.id)


def _ensure_package_on_device(
    client, package: InternetPackage, verified_package_ids: set[int]
) -> None:
    """Ensure a locally defined package exists once on the target device."""
    if package.id in verified_package_ids:
        return
    client.ensure_package(
        profile_name=package.profile_name,
        limitation_name=package.limitation_name,
        data_limit_bytes=package.data_limit_bytes,
        validity_days=package.validity_days,
        rate_limit=package.rate_limit,
    )
    verified_package_ids.add(package.id)


def _update_mapping_and_snapshot(
    db: Session,
    *,
    user: BpmsUser,
    device: MikrotikDevice,
    mapping: MikrotikUserMapping,
    state: dict[str, Any],
    packages_by_profile: dict[str, InternetPackage],
    preserve_current_package: bool,
) -> None:
    """Store live state from a User Manager user in local mapping/snapshots."""
    profile_name = state.get("profile")
    package = (
        packages_by_profile.get(profile_name) if isinstance(profile_name, str) else None
    )
    now = datetime.utcnow()
    consumed_bytes = int(state.get("consumed_bytes") or 0) + mapping.usage_offset_bytes
    limit_bytes = state.get("limit_bytes")
    remaining_bytes = (
        max(int(limit_bytes) - consumed_bytes, 0) if limit_bytes is not None else None
    )

    if not preserve_current_package:
        mapping.current_package_id = package.id if package else None
    mapping.status = (
        MappingStatus.MISSING_ON_DEVICE
        if not state.get("exists")
        else MappingStatus.DISABLED
        if state.get("disabled")
        else MappingStatus.ACTIVE
    )
    mapping.last_synced_at = now
    user.synced_at = now
    db.add(mapping)
    db.add(user)

    db.add(
        UsageSnapshot(
            user_id=user.id,
            device_id=device.id,
            limit_bytes=limit_bytes,
            consumed_bytes=consumed_bytes,
            remaining_bytes=remaining_bytes,
            valid_until=mapping.valid_until,
            profile_name=profile_name if isinstance(profile_name, str) else None,
            disabled=bool(state.get("disabled")),
            has_conflict=package is None and bool(profile_name),
            conflict_detail=(
                f"Device profile '{profile_name}' is not tracked in the database"
                if package is None and profile_name
                else None
            ),
            captured_at=now,
        )
    )


def _finish_job(
    db: Session,
    job: SyncJob,
    device: MikrotikDevice,
    counters: dict[str, Any],
) -> dict[str, Any]:
    job.items_processed = counters["users_processed"]
    job.items_failed = len(counters["errors"])
    job.detail = {key: value for key, value in counters.items() if key != "errors"}
    job.error = "; ".join(counters["errors"]) or None
    job.status = SyncJobStatus.FAILED if counters["errors"] else SyncJobStatus.SUCCESS
    job.finished_at = datetime.utcnow()
    db.add(job)
    db.commit()
    db.refresh(job)

    log_operation(
        db,
        action="sync.mikrotik",
        level=LogLevel.ERROR if counters["errors"] else LogLevel.INFO,
        entity_type="sync_job",
        entity_id=job.id,
        message=f"MikroTik sync completed for {device.name}",
        payload={"status": job.status.value, **job.detail, "errors": counters["errors"]},
    )
    return {
        "job_id": job.id,
        "device_id": device.id,
        "status": job.status,
        **counters,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }


def get_sync_status(
    db: Session, *, device_id: Optional[int] = None, limit: int = 20
) -> dict[str, Any]:
    """Return the active/latest per-device MikroTik synchronization jobs."""
    query = db.query(SyncJob).filter(SyncJob.job_type == SyncJobType.MIKROTIK_PULL)
    if device_id is not None:
        query = query.filter(SyncJob.device_id == device_id)

    jobs = query.order_by(SyncJob.started_at.desc()).limit(min(limit, 100)).all()
    current = next((job for job in jobs if job.status == SyncJobStatus.RUNNING), None)
    latest = next((job for job in jobs if job.status != SyncJobStatus.RUNNING), None)
    return {
        "status": "running" if current else "idle",
        "current": current,
        "latest": latest,
        "recent": jobs,
    }
