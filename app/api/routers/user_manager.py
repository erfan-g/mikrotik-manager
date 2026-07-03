from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    SessionRead,
    UsageRead,
    SharedSecretUpdate,
)
from app.services import router_service, user_service
from app.services.access_service import get_router_client

router = APIRouter()


def _client_for_router(db: Session, router_id: int):
    """Resolve a router and return a UserManagerClient for it."""
    router = router_service.get_router(db, router_id)
    return router, get_router_client(router)


@router.get(
    "/routers/{router_id}/users/{username}/sessions",
    response_model=list[SessionRead],
    tags=["user-manager"],
)
def list_sessions(router_id: int, username: str, active: bool = False, db: Session = Depends(get_db)):
    """List User Manager sessions (active and/or history) for a user."""
    _, client = _client_for_router(db, router_id)
    try:
        return client.list_sessions(username, active_only=active)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list sessions: {e}")


@router.delete(
    "/routers/{router_id}/users/{username}/sessions",
    tags=["user-manager"],
)
def terminate_sessions(router_id: int, username: str, db: Session = Depends(get_db)):
    """Terminate all active User Manager sessions for a user."""
    _, client = _client_for_router(db, router_id)
    try:
        removed = client.terminate_sessions(username)
        return {"username": username, "terminated": removed}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to terminate sessions: {e}")


@router.get(
    "/routers/{router_id}/users/{username}/usage",
    response_model=UsageRead,
    tags=["user-manager"],
)
def get_usage(router_id: int, username: str, db: Session = Depends(get_db)):
    """Return data cap, consumed and remaining bytes for a user."""
    _, client = _client_for_router(db, router_id)
    try:
        return client.get_user_usage(username)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read usage: {e}")


@router.post(
    "/routers/{router_id}/users/{username}/enable",
    tags=["user-manager"],
)
def enable_user(router_id: int, username: str, db: Session = Depends(get_db)):
    """Enable a User Manager user."""
    _, client = _client_for_router(db, router_id)
    try:
        client.enable_user(username)
        return {"username": username, "enabled": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to enable user: {e}")


@router.post(
    "/routers/{router_id}/users/{username}/disable",
    tags=["user-manager"],
)
def disable_user(router_id: int, username: str, db: Session = Depends(get_db)):
    """Disable a User Manager user and drop active sessions."""
    _, client = _client_for_router(db, router_id)
    try:
        client.disable_user(username)
        return {"username": username, "enabled": False}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to disable user: {e}")


@router.post(
    "/routers/{router_id}/users/{username}/reset-usage",
    tags=["user-manager"],
)
def reset_usage(router_id: int, username: str, db: Session = Depends(get_db)):
    """Reset a User Manager user's accounting counters and re-enable it."""
    _, client = _client_for_router(db, router_id)
    try:
        client.reset_usage(username)
        return {"username": username, "reset": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to reset usage: {e}")


@router.patch(
    "/routers/{router_id}/users/{username}/shared-users",
    tags=["user-manager"],
)
def update_shared_users(
    router_id: int,
    username: str,
    payload: SharedSecretUpdate,
    db: Session = Depends(get_db),
):
    """Set the maximum number of simultaneous sessions for a User Manager user."""
    _, client = _client_for_router(db, router_id)
    try:
        client.set_shared_users(username, payload.shared_secret)
        return {"username": username, "shared_users": payload.shared_secret}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update shared users: {e}")
