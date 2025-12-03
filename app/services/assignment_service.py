from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import or_
from fastapi import HTTPException

from app.models.models import Router as RouterModel, User as UserModel, UserRouterAssignment as AssignmentModel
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


def create_assignment(db: Session, user_id: int, router_id: int, data_limit_gb: int | None = None, valid_days: int | None = None) -> AssignmentModel:
    """
    Create assignment and corresponding hotspot user on MikroTik router.
    
    Args:
        db: Database session
        user_id: ID of the user to assign
        router_id: ID of the router to assign to
        data_limit_gb: Data limit in MB (optional)
        valid_days: Number of days the assignment is valid (optional)
        
    Returns:
        The created assignment
    """
    user = user_service.get_user(db, user_id)
    router = router_service.get_router(db, router_id)
    
    client = get_router_client(router)
    
    try:
        if valid_days and data_limit_gb:
            client.set_user_with_expiry(
                username=user.username,
                add_gb=data_limit_gb,
                valid_days=valid_days
            )
        elif data_limit_gb:
            # Set just the data limit if no expiration
            client.set_user_limit(user.username, data_limit_gb)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to configure user on router: {str(e)}"
        )
    
    # Create the assignment record
    assignment = AssignmentModel(
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=data_limit_gb,
        valid_until=(datetime.utcnow() + timedelta(days=valid_days)) if valid_days else None
    )
    
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    
    return assignment


def delete_assignment(db: Session, assignment_id: int, disable_user: bool = True) -> None:
    """
    Delete assignment and optionally disable the hotspot user on the MikroTik router.
    
    Args:
        db: Database session
        assignment_id: ID of the assignment to delete
        disable_user: If True, disable the user on the router instead of removing them
    """
    assignment = db.get(AssignmentModel, assignment_id)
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
    
    # Check if user has other active assignments
    active_assignments = (
        db.query(AssignmentModel)
        .filter(
            AssignmentModel.user_id == user.id,
            AssignmentModel.id != assignment_id,
            or_(
                AssignmentModel.valid_until.is_(None),
                AssignmentModel.valid_until > datetime.utcnow()
            )
        )
        .count()
    )
    
    # If no active assignments remain, we can fully remove the user
    if active_assignments == 0 and not disable_user:
        try:
            client.remove_hotspot_user(name=user.username)
        except Exception as e:
            print(f"Warning: Failed to remove user from router: {str(e)}")
    
    db.delete(assignment)
    db.commit()
