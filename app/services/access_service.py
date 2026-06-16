from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models.models import Router as RouterModel, User as UserModel, UserRouterAccess as AccessModel
from app.services.mikrotik_client import MikroTikClient
from app.services import router_service, user_service


def get_router_client(router: RouterModel) -> MikroTikClient:
    """Factory function to create MikroTikClient from Router model."""
    return MikroTikClient(
        host=router.host,
        username=router.username,
        password=router.password,
        port=router.port,
    )


def create_access(
    db: Session,
    user_id: int,
    router_id: int,
    data_limit_gb: float | None = None,
    valid_days: int | None = None
) -> AccessModel:
    """
    Create access and corresponding hotspot user on MikroTik router.
    If the hotspot user doesn't exist on the router, it will be created first.
    """
    user = user_service.get_user(db, user_id)
    router = router_service.get_router(db, router_id)

    client = get_router_client(router)
    expires_at: datetime | None = None

    try:
        if not client.user_exists(user.username):
            client.create_hotspot_user(
                username=user.username,
                password=user.password
            )

        if valid_days:
            expiration_time = datetime.utcnow() + timedelta(days=valid_days)
            client.schedule_user_disable(user.username, expiration_time)
            
        if data_limit_gb:
            new_limit=client.update_user_quota(username=user.username, data_limit_gb=data_limit_gb, accumulate=False)

        return {
            "user": user.username,
            "new_limit_bytes": new_limit,
            "expires_at": expiration_time,
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to configure user on router: {str(e)}"
        )

    # Create the access record
    assignment = AccessModel(
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=int(data_limit_gb) if data_limit_gb is not None else None,
        valid_until=expires_at,
    )

    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return assignment

def extend_access(db: Session, assignment_id: int, data_limit_gb: float | None = None, valid_days: int | None = None) -> AccessModel:
    """Extend data limit or validity for an existing access assignment."""
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    assignment = db.get(AccessModel, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    user = user_service.get_user(db, assignment.user_id)
    router = router_service.get_router(db, assignment.router_id)
    data_limit = assignment.data_limit_gb
    expires_at = assignment.valid_until
    
    if data_limit is None and expires_at is None:
        raise HTTPException(status_code=400, detail="No Limits Found To Extend")
    
    client = get_router_client(router)
    user = user_service.get_user(db, user_id)
    router = router_service.get_router(db, router_id)

    try:
        if not client.user_exists:
            client.create_hotspot_user(
                username=user.username,
                password=user.password
            )

        if valid_days:
            expiration_time = datetime.utcnow() + timedelta(days=valid_days)
            client.schedule_user_disable(username, expiration_time)
            
        if data_limit_gb:
            new_limit=client.update_user_quota(username=username, data_limit_gb=data_limit_gb, accumulate=True)

        return {
            "user": username,
            "new_limit_bytes": new_limit,
            "expires_at": expiration_time,
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to configure user on router: {str(e)}"
        )

    # Create the access record
    assignment = AccessModel(
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=int(data_limit_gb) if data_limit_gb is not None else None,
        valid_until=expires_at,
    )

    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return assignment

def delete_access(db: Session, assignment_id: int) -> None:
    """
    Delete access and optionally disable the hotspot user on the MikroTik router.
    
    Args:
        db: Database session
        assignment_id: ID of the access record to delete
        disable_user: If True, disable the user on the router instead of removing them
    """
    assignment = db.get(AccessModel, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    
    user = user_service.get_user(db, assignment.user_id)
    router = router_service.get_router(db, assignment.router_id)
    
    client = get_router_client(router)
    
    try:
        if disable_user:
            # Disable the user instead of removing them
            client.disable_user(username=user.username)
    except Exception as e:
        # Log error but continue with deletion
        print(f"Warning: Failed to disable user on router: {str(e)}")
    
    # Check if user has other active accesses
    active_accesses = (
        db.query(AccessModel)
        .filter(
            AccessModel.user_id == user.id,
            AccessModel.id != assignment_id,
            or_(
                AccessModel.valid_until.is_(None),
                AccessModel.valid_until > datetime.utcnow()
            )
        )
        .count()
    )
    
    # If no active accesses remain, we can fully remove the user
    if active_accesses == 0:
        try:
            client.remove_hotspot_user(name=user.username)
        except Exception as e:
            print(f"Warning: Failed to remove user from router: {str(e)}")
    
    db.delete(assignment)
    db.commit()


def update_access(db: Session, assignment_id: int, updates: dict[str, Any]) -> AccessModel:
    """Update data limit or validity for an existing access assignment."""
    if not updates:
        raise HTTPException(status_code=400, detail="No changes provided")

    assignment = db.get(AccessModel, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    user = user_service.get_user(db, assignment.user_id)
    router = router_service.get_router(db, assignment.router_id)
    client = get_router_client(router)

    expires_at = assignment.valid_until

    try:
        if "data_limit_gb" in updates:
            data_limit_gb = updates["data_limit_gb"]
            if data_limit_gb is None:
                client.clear_user_quota(user.username)
                assignment.data_limit_gb = None
            else:
                client.set_user_limit(user.username, data_limit_gb)
                assignment.data_limit_gb = int(data_limit_gb)

        if "valid_days" in updates:
            valid_days = updates["valid_days"]
            if valid_days is None:
                client.schedule_user_disable(user.username, None)
                expires_at = None
            else:
                expires_at = datetime.utcnow() + timedelta(days=valid_days)
                client.schedule_user_disable(user.username, expires_at)

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to update user on router: {str(e)}"
        )

    assignment.valid_until = expires_at

    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return assignment
