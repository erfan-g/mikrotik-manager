from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models.models import User as UserModel, Router as RouterModel, UserRouterAssignment as AssignmentModel
from app.services.mikrotik_client import MikroTikClient


def get_user(db: Session, user_id: int) -> UserModel:
    """Get user by ID. Raises 404 if not found."""
    user = db.get(UserModel, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def create_user(db: Session, username: str, password: str | None) -> UserModel:
    """Create a new user. Also ensures hotspot user exists on all configured routers.

    Raises 400 if username already exists.
    """
    exists = db.query(UserModel).filter(UserModel.username == username).first()
    if exists:
        raise HTTPException(status_code=400, detail="Username already exists")

    user = UserModel(username=username, password=password)
    db.add(user)
    db.commit()
    db.refresh(user)

    # Create or update hotspot user on all routers with provided password (if any)
    routers: list[RouterModel] = db.query(RouterModel).all()
    for router in routers:
        client = MikroTikClient(host=router.host, username=router.username, password=router.password, port=router.port)
        try:
            client.ensure_hotspot_user(name=user.username, password=password)
        except Exception:
            # Best-effort; caller can reconcile per-router later
            pass

    return user


def list_users(db: Session) -> list[UserModel]:
    """List all users."""
    return db.query(UserModel).all()


def delete_user(db: Session, user_id: int) -> None:
    """Delete user by ID. Raises 404 if not found."""
    user = get_user(db, user_id)
    db.delete(user)
    db.commit()
    return None


def update_password(db: Session, user_id: int, new_password: str) -> UserModel:
    """Update user's hotspot password and propagate to assigned routers."""
    user = get_user(db, user_id)
    user.password = new_password
    db.add(user)
    db.commit()
    db.refresh(user)

    # Update on all routers where the user has an assignment
    assignments = (
        db.query(AssignmentModel)
        .filter(AssignmentModel.user_id == user.id)
        .all()
    )
    if assignments:
        # Fetch distinct routers
        router_ids = {a.router_id for a in assignments}
        routers: list[RouterModel] = (
            db.query(RouterModel).filter(RouterModel.id.in_(router_ids)).all()
        )
        for router in routers:
            client = MikroTikClient(host=router.host, username=router.username, password=router.password, port=router.port)
            try:
                client.ensure_hotspot_user(name=user.username, password=new_password)
            except Exception:
                # Ignore per-router failure; surface via observability in real deployments
                pass

    return user
