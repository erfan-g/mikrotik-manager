"""Database models.

Phase 1 data model, aligned with the project specification:

    MikrotikDevice      - connection info and health of a MikroTik router
    InternetPackage     - catalog of pre-defined internet packages
    BpmsUser            - base user information coming from BPMS
    MikrotikUserMapping - mapping of a BPMS user to a MikroTik (UM) user
    ChargeRequest       - charge requests, transaction id, status and result
    UsageSnapshot       - periodic snapshots of usage / remaining quota
    SyncJob             - status of synchronization runs
    OperationLog        - operation and error log
"""

from datetime import datetime
from enum import Enum as PyEnum
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    BigInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.utcnow()


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class ChargeStatus(str, PyEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"


class ChargeSource(str, PyEnum):
    BPMS = "bpms"
    MANUAL = "manual"


class MappingStatus(str, PyEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    MISSING_ON_DEVICE = "missing_on_device"


class SyncJobType(str, PyEnum):
    MIKROTIK_PULL = "mikrotik_pull"
    BPMS_PULL = "bpms_pull"
    BPMS_PUSH = "bpms_push"
    USAGE_SNAPSHOT = "usage_snapshot"


class SyncJobStatus(str, PyEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class LogLevel(str, PyEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


# --------------------------------------------------------------------------- #
# Devices
# --------------------------------------------------------------------------- #
class MikrotikDevice(Base):
    """Connection information and last known health of a MikroTik device."""

    __tablename__ = "mikrotik_devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    host: Mapped[str] = mapped_column(String(255), index=True)
    api_port: Mapped[int] = mapped_column(Integer, default=8728)
    username: Mapped[str] = mapped_column(String(100))
    password: Mapped[str] = mapped_column(String(255))
    use_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    last_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    last_identity: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    mappings: Mapped[list["MikrotikUserMapping"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
    packages: Mapped[list["InternetPackage"]] = relationship(back_populates="device")


# --------------------------------------------------------------------------- #
# Packages (service catalog)
# --------------------------------------------------------------------------- #
class InternetPackage(Base):
    """A pre-defined internet package mapped to a User Manager profile.

    Profiles/limitations are defined once (service catalog) instead of being
    created per purchase. A charge request only references ``package_id``.
    """

    __tablename__ = "internet_packages"
    __table_args__ = (
        UniqueConstraint("device_id", "code", name="uq_package_device_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    device_id: Mapped[int] = mapped_column(
        ForeignKey("mikrotik_devices.id", ondelete="CASCADE"), index=True
    )

    # Mapping to MikroTik User Manager objects.
    profile_name: Mapped[str] = mapped_column(String(120))
    limitation_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    data_limit_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    validity_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rate_limit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    shared_users: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    device: Mapped[MikrotikDevice] = relationship(back_populates="packages")


# --------------------------------------------------------------------------- #
# Users
# --------------------------------------------------------------------------- #
class BpmsUser(Base):
    """Base user information, owned by BPMS."""

    __tablename__ = "bpms_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bpms_user_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, index=True, nullable=True
    )
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    full_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    password: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    mappings: Mapped[list["MikrotikUserMapping"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class MikrotikUserMapping(Base):
    """Mapping between a BPMS user and its User Manager user on a device."""

    __tablename__ = "mikrotik_user_mappings"
    __table_args__ = (
        UniqueConstraint("user_id", "device_id", name="uq_mapping_user_device"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("bpms_users.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[int] = mapped_column(
        ForeignKey("mikrotik_devices.id", ondelete="CASCADE"), index=True
    )

    mikrotik_username: Mapped[str] = mapped_column(String(100), index=True)
    um_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[MappingStatus] = mapped_column(
        Enum(MappingStatus, name="mapping_status"), default=MappingStatus.ACTIVE
    )

    # Currently applied package / expiry, kept as a cache of device state.
    current_package_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("internet_packages.id", ondelete="SET NULL"), nullable=True
    )
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    user: Mapped[BpmsUser] = relationship(back_populates="mappings")
    device: Mapped[MikrotikDevice] = relationship(back_populates="mappings")
    current_package: Mapped[Optional[InternetPackage]] = relationship()


# --------------------------------------------------------------------------- #
# Charge requests
# --------------------------------------------------------------------------- #
class ChargeRequest(Base):
    """An internet charge request and the result of applying it."""

    __tablename__ = "charge_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # Idempotency key: a repeated request with the same id is never applied twice.
    request_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    transaction_id: Mapped[Optional[str]] = mapped_column(
        String(120), unique=True, index=True, nullable=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("bpms_users.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[int] = mapped_column(
        ForeignKey("mikrotik_devices.id", ondelete="CASCADE"), index=True
    )
    package_id: Mapped[int] = mapped_column(
        ForeignKey("internet_packages.id", ondelete="RESTRICT"), index=True
    )

    source: Mapped[ChargeSource] = mapped_column(
        Enum(ChargeSource, name="charge_source"), default=ChargeSource.MANUAL
    )
    status: Mapped[ChargeStatus] = mapped_column(
        Enum(ChargeStatus, name="charge_status"),
        default=ChargeStatus.PENDING,
        index=True,
    )

    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reported_to_bpms_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    user: Mapped[BpmsUser] = relationship()
    device: Mapped[MikrotikDevice] = relationship()
    package: Mapped[InternetPackage] = relationship()


# --------------------------------------------------------------------------- #
# Usage snapshots
# --------------------------------------------------------------------------- #
class UsageSnapshot(Base):
    """Point-in-time snapshot of a user's consumption and remaining quota."""

    __tablename__ = "usage_snapshots"
    __table_args__ = (
        Index("ix_usage_snapshot_user_time", "user_id", "captured_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("bpms_users.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[int] = mapped_column(
        ForeignKey("mikrotik_devices.id", ondelete="CASCADE"), index=True
    )

    limit_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    consumed_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    remaining_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    profile_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)

    # True when device state does not match what the database expects
    # (e.g. the profile was changed manually on the MikroTik).
    has_conflict: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    captured_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    user: Mapped[BpmsUser] = relationship()
    device: Mapped[MikrotikDevice] = relationship()


# --------------------------------------------------------------------------- #
# Sync jobs / logs
# --------------------------------------------------------------------------- #
class SyncJob(Base):
    """Execution record of a synchronization run."""

    __tablename__ = "sync_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_type: Mapped[SyncJobType] = mapped_column(
        Enum(SyncJobType, name="sync_job_type"), index=True
    )
    status: Mapped[SyncJobStatus] = mapped_column(
        Enum(SyncJobStatus, name="sync_job_status"), default=SyncJobStatus.RUNNING
    )

    device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("mikrotik_devices.id", ondelete="SET NULL"), nullable=True
    )

    items_processed: Mapped[int] = mapped_column(Integer, default=0)
    items_failed: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class OperationLog(Base):
    """Structured log of operations, retries and errors."""

    __tablename__ = "operation_logs"
    __table_args__ = (Index("ix_operation_log_action_time", "action", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    level: Mapped[LogLevel] = mapped_column(
        Enum(LogLevel, name="log_level"), default=LogLevel.INFO, index=True
    )
    action: Mapped[str] = mapped_column(String(120), index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(120), index=True, nullable=True)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
