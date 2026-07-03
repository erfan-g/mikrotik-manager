from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.models import Router as RouterModel
from app.models.models import User as UserModel
from app.models.models import UserRouterAccess as AccessModel
from app.services import router_service, user_service
from app.services.mikrotik_client import UserManagerClient


def get_router_client(router: RouterModel) -> UserManagerClient:
    """Factory function to create a UserManagerClient from a Router model."""
    return UserManagerClient(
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
    valid_days: int | None = None,
) -> AccessModel:
    """
    Create access and provision a User Manager user on the MikroTik router.

    If the User Manager user does not exist on the router, it is created first.
    A data cap and/or profile validity are configured when provided.
    """
    user = user_service.get_user(db, user_id)
    router = router_service.get_router(db, router_id)

    client = get_router_client(router)
    expires_at: datetime | None = None

    try:
        # Ensure the UM user exists.
        if not client.user_exists(user.username):
            client.create_user(
                username=user.username,
                password=user.password or "",
            )

        # Validity via User Manager profile.
        if valid_days:
            expires_at = datetime.utcnow() + timedelta(days=valid_days)
            client.set_user_validity(user.username, valid_days)

        # Data cap (UM limitation transfer cap).
        if data_limit_gb:
            client.set_user_data_limit(user.username, data_limit_gb)

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to configure user on router: {str(e)}"
        )

    # Persist the access record.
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


def extend_access(
    db: Session,
    assignment_id: int,
    data_limit_gb: float | None = None,
    valid_days: int | None = None,
) -> AccessModel:
    """Extend the data cap and/or validity for an existing access assignment.

    - data_limit_gb: added on top of the current cap (accumulate=True).
    - valid_days: the expiry is updated relative to now and applied via profile validity.
    """
    if data_limit_gb is None and valid_days is None:
        raise HTTPException(status_code=400, detail="No changes provided")

    assignment = db.get(AccessModel, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    user = user_service.get_user(db, assignment.user_id)
    router = router_service.get_router(db, assignment.router_id)

    if assignment.data_limit_gb is None and assignment.valid_until is None:
        raise HTTPException(status_code=400, detail="No limits found to extend")

    client = get_router_client(router)
    expires_at = assignment.valid_until

    try:
        # Ensure the UM user exists (it may have been removed out-of-band).
        if not client.user_exists(user.username):
            client.create_user(username=user.username, password=user.password or "")

        if valid_days:
            expires_at = datetime.utcnow() + timedelta(days=valid_days)
            client.set_user_validity(user.username, valid_days)

        if data_limit_gb:
            new_limit = client.update_user_data_limit(
                username=user.username,
                data_limit_gb=data_limit_gb,
                accumulate=True,
            )
            # Track the new accumulated cap in GB (rounded up to the nearest GB).
            assignment.data_limit_gb = max(
                assignment.data_limit_gb or 0,
                -(-new_limit // (1024**3)),
            )

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to configure user on router: {str(e)}"
        )

    assignment.valid_until = expires_at
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return assignment


def delete_access(db: Session, assignment_id: int) -> None:
    """
    Delete an access assignment.

    The User Manager user is fully removed (along with its profile, limitation
    and expiry scheduler) only when the user has no other active accesses on
    this router; otherwise the user is left in place for the remaining accesses.
    """
    assignment = db.get(AccessModel, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    user = user_service.get_user(db, assignment.user_id)
    router = router_service.get_router(db, assignment.router_id)
    client = get_router_client(router)

    # Check whether the user has other active accesses on this router.
    active_accesses = (
        db.query(AccessModel)
        .filter(
            AccessModel.user_id == user.id,
            AccessModel.id != assignment_id,
            or_(
                AccessModel.valid_until.is_(None),
                AccessModel.valid_until > datetime.utcnow(),
            ),
        )
        .count()
    )

    try:
        if active_accesses == 0:
            # No remaining accesses: tear the user down completely.
            client.remove_user(user.username)
        else:
            # Other accesses remain; leave router-side user config in place.
            pass
    except Exception as e:
        # Log but continue so the DB record is still cleaned up.
        print(f"Warning: Failed to clean up user on router: {str(e)}")

    db.delete(assignment)
    db.commit()


def update_access(
    db: Session, assignment_id: int, updates: dict[str, Any]
) -> AccessModel:
    """Update the data cap and/or validity for an existing access assignment."""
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
                client.set_user_data_limit(user.username, data_limit_gb)
                assignment.data_limit_gb = int(data_limit_gb)

        if "valid_days" in updates:
            valid_days = updates["valid_days"]
            if valid_days is None:
                client.set_user_validity(user.username, None)
                expires_at = None
            else:
                expires_at = datetime.utcnow() + timedelta(days=valid_days)
                client.set_user_validity(user.username, valid_days)

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to update user on router: {str(e)}"
        )

    assignment.valid_until = expires_at

    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return assignment
