"""MikroTik device management (formerly ``router_service``)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import LogLevel, MikrotikDevice
from app.services.log_service import log_operation
from app.services.mikrotik_client import MikrotikError, UserManagerClient


def get_client(device: MikrotikDevice) -> UserManagerClient:
    """Build a User Manager client for a device."""
    return UserManagerClient(
        host=device.host,
        username=device.username,
        password=device.password,
        port=device.api_port,
        use_ssl=device.use_ssl,
    )


def get_device(db: Session, device_id: int) -> MikrotikDevice:
    device = db.get(MikrotikDevice, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="MikroTik device not found")
    return device


def list_devices(db: Session) -> list[MikrotikDevice]:
    return db.query(MikrotikDevice).order_by(MikrotikDevice.id).all()


def create_device(
    db: Session,
    *,
    name: str,
    host: str,
    api_port: int,
    username: str,
    password: str,
    use_ssl: bool = False,
) -> MikrotikDevice:
    if db.query(MikrotikDevice).filter(MikrotikDevice.name == name).first():
        raise HTTPException(status_code=400, detail="Device name already exists")

    health = check_connectivity(
        host=host, port=api_port, username=username, password=password, use_ssl=use_ssl
    )

    device = MikrotikDevice(
        name=name,
        host=host,
        api_port=api_port,
        username=username,
        password=password,
        use_ssl=use_ssl,
        last_status=health.get("status"),
        last_identity=health.get("identity"),
        last_checked_at=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)

    log_operation(
        db,
        action="device.create",
        entity_type="mikrotik_device",
        entity_id=device.id,
        message=f"Device {device.name} registered",
        payload={"host": device.host, "identity": health.get("identity")},
    )
    return device


def update_device(db: Session, device_id: int, updates: dict[str, Any]) -> MikrotikDevice:
    device = get_device(db, device_id)
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    conn_keys = {"host", "api_port", "username", "password", "use_ssl"}
    if conn_keys.intersection(updates.keys()):
        health = check_connectivity(
            host=updates.get("host", device.host),
            port=updates.get("api_port", device.api_port),
            username=updates.get("username", device.username),
            password=updates.get("password", device.password),
            use_ssl=updates.get("use_ssl", device.use_ssl),
        )
        device.last_status = health.get("status")
        device.last_identity = health.get("identity")
        device.last_checked_at = datetime.utcnow()

    for field, value in updates.items():
        setattr(device, field, value)

    db.add(device)
    db.commit()
    db.refresh(device)

    log_operation(
        db,
        action="device.update",
        entity_type="mikrotik_device",
        entity_id=device.id,
        message=f"Device {device.name} updated",
        payload={"fields": sorted(updates.keys())},
    )
    return device


def delete_device(db: Session, device_id: int) -> None:
    device = get_device(db, device_id)
    db.delete(device)
    db.commit()
    log_operation(
        db,
        action="device.delete",
        entity_type="mikrotik_device",
        entity_id=device_id,
        message="Device removed",
    )


def check_connectivity(
    *, host: str, port: int, username: str, password: str, use_ssl: bool = False
) -> dict[str, Any]:
    client = UserManagerClient(
        host=host, username=username, password=password, port=port, use_ssl=use_ssl
    )
    try:
        return client.check_health()
    except MikrotikError as exc:
        raise HTTPException(status_code=502, detail=f"Cannot connect to MikroTik: {exc}")


def get_device_health(db: Session, device_id: int) -> dict[str, Any]:
    device = get_device(db, device_id)
    try:
        health = check_connectivity(
            host=device.host,
            port=device.api_port,
            username=device.username,
            password=device.password,
            use_ssl=device.use_ssl,
        )
    except HTTPException as exc:
        device.last_status = "unreachable"
        device.last_checked_at = datetime.utcnow()
        db.add(device)
        db.commit()
        log_operation(
            db,
            action="device.health",
            level=LogLevel.ERROR,
            entity_type="mikrotik_device",
            entity_id=device.id,
            message=str(exc.detail),
        )
        raise

    device.last_status = health.get("status")
    device.last_identity = health.get("identity")
    device.last_checked_at = datetime.utcnow()
    db.add(device)
    db.commit()
    return health
