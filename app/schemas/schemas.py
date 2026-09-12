"""Pydantic schemas for the MikroTik <-> BPMS interface tool."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.models import (
    ChargeSource,
    ChargeStatus,
    LogLevel,
    MappingStatus,
    SyncJobStatus,
    SyncJobType,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- #
# MikroTik devices
# --------------------------------------------------------------------------- #
class MikrotikDeviceCreate(BaseModel):
    name: str
    host: str
    api_port: int = Field(default=8728, ge=1, le=65535)
    username: str
    password: str
    use_ssl: bool = False


class MikrotikDeviceUpdate(BaseModel):
    name: Optional[str] = None
    host: Optional[str] = None
    api_port: Optional[int] = Field(default=None, ge=1, le=65535)
    username: Optional[str] = None
    password: Optional[str] = None
    use_ssl: Optional[bool] = None
    is_active: Optional[bool] = None


class MikrotikDeviceRead(ORMModel):
    id: int
    name: str
    host: str
    api_port: int
    username: str
    use_ssl: bool
    is_active: bool
    last_status: Optional[str] = None
    last_identity: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    created_at: datetime


class DeviceHealth(BaseModel):
    status: str
    identity: Optional[str] = None
    uptime: Optional[str] = None
    version: Optional[str] = None
    user_manager: Optional[str] = None


# --------------------------------------------------------------------------- #
# Internet packages
# --------------------------------------------------------------------------- #
class InternetPackageCreate(BaseModel):
    code: str = Field(description="Business code of the package, e.g. BPMS package id")
    name: str
    description: Optional[str] = None
    profile_name: Optional[str] = Field(
        default=None,
        description="User Manager profile name. Defaults to 'pkg_<code>'.",
    )
    limitation_name: Optional[str] = Field(
        default=None,
        description="User Manager limitation name. Defaults to 'lim_<code>'.",
    )
    data_limit_gb: Optional[float] = Field(default=None, gt=0)
    validity_days: Optional[int] = Field(default=None, ge=1)
    rate_limit: Optional[str] = Field(
        default=None,
        description=(
            "Download/upload speed limit, e.g. '4M/1M'; mapped to User Manager RX/TX limits."
        ),
    )
    shared_users: Optional[int] = Field(default=None, ge=1)
    is_active: bool = True


class InternetPackageUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    data_limit_gb: Optional[float] = Field(default=None, gt=0)
    validity_days: Optional[int] = Field(default=None, ge=1)
    rate_limit: Optional[str] = None
    shared_users: Optional[int] = Field(default=None, ge=1)
    is_active: Optional[bool] = None


class InternetPackageRead(ORMModel):
    id: int
    code: str
    name: str
    description: Optional[str] = None
    profile_name: str
    limitation_name: Optional[str] = None
    data_limit_bytes: Optional[int] = None
    validity_days: Optional[int] = None
    rate_limit: Optional[str] = None
    shared_users: Optional[int] = None
    is_active: bool
    synced_at: Optional[datetime] = None
    created_at: datetime


# --------------------------------------------------------------------------- #
# Users and mappings
# --------------------------------------------------------------------------- #
class BpmsUserCreate(BaseModel):
    username: str
    bpms_user_id: Optional[str] = None
    full_name: Optional[str] = None
    password: Optional[str] = None
    is_active: bool = True


class BpmsUserUpdate(BaseModel):
    bpms_user_id: Optional[str] = None
    full_name: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None


class BpmsUserRead(ORMModel):
    id: int
    bpms_user_id: Optional[str] = None
    username: str
    full_name: Optional[str] = None
    is_active: bool
    synced_at: Optional[datetime] = None
    created_at: datetime


class MappingRead(ORMModel):
    id: int
    user_id: int
    device_id: int
    mikrotik_username: str
    um_user_id: Optional[str] = None
    status: MappingStatus
    current_package_id: Optional[int] = None
    valid_until: Optional[datetime] = None
    last_synced_at: Optional[datetime] = None


class UserSyncRequest(BaseModel):
    """Manual synchronization of users towards a device.

    In phase 3 the same service is fed by the BPMS client; for now users can be
    provided explicitly or taken from the local database.
    """

    device_id: int
    user_ids: Optional[list[int]] = Field(
        default=None, description="Limit the sync to these local user ids"
    )
    create_missing_on_device: bool = True


class UserSyncResult(BaseModel):
    device_id: int
    processed: int
    created_on_device: int
    already_present: int
    failed: int
    errors: list[str] = Field(default_factory=list)


class MikrotikDeviceSyncResult(BaseModel):
    job_id: int
    device_id: int
    status: SyncJobStatus
    users_processed: int
    users_created_on_device: int
    users_skipped_without_active_charge: int
    users_already_on_device: int
    packages_restored: int
    mappings_synced: int
    snapshots_created: int
    untracked_on_device: int
    errors: list[str] = Field(default_factory=list)
    started_at: datetime
    finished_at: Optional[datetime] = None


class DeviceSnapshotResult(BaseModel):
    device_id: int
    users_found_on_device: int
    snapshots_created: int
    untracked_on_device: int
    errors: list[str] = Field(default_factory=list)


class UsageSnapshotRead(ORMModel):
    id: int
    user_id: int
    device_id: int
    limit_bytes: Optional[int] = None
    consumed_bytes: int
    remaining_bytes: Optional[int] = None
    valid_until: Optional[datetime] = None
    profile_name: Optional[str] = None
    disabled: bool
    has_conflict: bool
    conflict_detail: Optional[str] = None
    captured_at: datetime


class InternetStatusRead(BaseModel):
    user_id: int
    device_id: int
    username: str
    exists_on_device: bool
    disabled: Optional[bool] = None
    profile: Optional[str] = None
    package_id: Optional[int] = None
    package_code: Optional[str] = None
    limit_bytes: Optional[int] = None
    consumed_bytes: int = 0
    remaining_bytes: Optional[int] = None
    active_sessions: int = 0
    valid_until: Optional[datetime] = None
    has_conflict: bool = False
    conflict_detail: Optional[str] = None
    captured_at: datetime


class PasswordUpdate(BaseModel):
    new_password: str


class SharedUsersUpdate(BaseModel):
    shared_users: Optional[int] = Field(
        default=None, ge=1, description="Max simultaneous sessions for the user"
    )


class SessionRead(BaseModel):
    id: Optional[str] = None
    user: Optional[str] = None
    address: Optional[str] = None
    nas: Optional[str] = None
    started: Optional[str] = None
    ended: Optional[str] = None
    active: bool = False
    uptime: Optional[str] = None
    bytes_in: Optional[str] = None
    bytes_out: Optional[str] = None
    download: Optional[str] = None
    upload: Optional[str] = None


# --------------------------------------------------------------------------- #
# Charge requests
# --------------------------------------------------------------------------- #
class ChargeCreate(BaseModel):
    """Apply an internet package to a user.

    ``request_id`` is the idempotency key: replaying the same request never
    charges the user twice.
    """

    request_id: str = Field(min_length=1, max_length=120)
    transaction_id: Optional[str] = Field(default=None, max_length=120)
    user_id: Optional[int] = None
    bpms_user_id: Optional[str] = None
    device_id: int
    package_id: Optional[int] = None
    package_code: Optional[str] = None
    source: ChargeSource = ChargeSource.MANUAL

    @model_validator(mode="after")
    def _check_identifiers(self) -> "ChargeCreate":
        if self.user_id is None and not self.bpms_user_id:
            raise ValueError("Either user_id or bpms_user_id must be provided")
        if self.package_id is None and not self.package_code:
            raise ValueError("Either package_id or package_code must be provided")
        return self


class ChargeRead(ORMModel):
    id: int
    request_id: str
    transaction_id: Optional[str] = None
    user_id: int
    device_id: int
    package_id: int
    source: ChargeSource
    status: ChargeStatus
    attempts: int
    last_error: Optional[str] = None
    result: Optional[dict[str, Any]] = None
    valid_until: Optional[datetime] = None
    applied_at: Optional[datetime] = None
    created_at: datetime


# --------------------------------------------------------------------------- #
# Sync jobs and logs
# --------------------------------------------------------------------------- #
class SyncJobRead(ORMModel):
    id: int
    job_type: SyncJobType
    status: SyncJobStatus
    device_id: Optional[int] = None
    items_processed: int
    items_failed: int
    detail: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None


class OperationLogRead(ORMModel):
    id: int
    level: LogLevel
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    request_id: Optional[str] = None
    message: Optional[str] = None
    payload: Optional[dict[str, Any]] = None
    created_at: datetime


class MikrotikSyncStatusRead(BaseModel):
    status: str
    current: Optional[SyncJobRead] = None
    latest: Optional[SyncJobRead] = None
    recent: list[SyncJobRead] = Field(default_factory=list)
