from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models.models import Router as RouterModel
from app.services.mikrotik_client import MikroTikClient


def get_router(db: Session, router_id: int) -> RouterModel:
    """Get router by ID. Raises 404 if not found."""
    router = db.get(RouterModel, router_id)
    if not router:
        raise HTTPException(status_code=404, detail="Router not found")
    return router


def create_router(db: Session, name: str, host: str, port: int, username: str, password: str) -> RouterModel:
    """Create a new router. Raises 400 if name already exists."""
    exists = db.query(RouterModel).filter(RouterModel.name == name).first()
    if exists:
        raise HTTPException(status_code=400, detail="Router name already exists")

    try:
        check_router_health(host=host, port=port, username=username, password=password)
    except HTTPException as exc:
        raise HTTPException(status_code=400, detail=exc.detail)

    router = RouterModel(
        name=name,
        host=host,
        port=port,
        username=username,
        password=password,
    )
    db.add(router)
    db.commit()
    db.refresh(router)
    return router


def list_routers(db: Session) -> list[RouterModel]:
    """List all routers."""
    return db.query(RouterModel).all()


def delete_router(db: Session, router_id: int) -> None:
    """Delete router by ID. Raises 404 if not found."""
    router = get_router(db, router_id)
    db.delete(router)
    db.commit()
    return None


def check_router_health(host: str, port: int, username: str, password: str) -> dict[str, str | None]:
    """Validate connectivity to a MikroTik router."""
    client = MikroTikClient(host=host, username=username, password=password, port=port)
    try:
        return client.check_health()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Unable to connect to router: {exc}")


def get_router_health(db: Session, router_id: int) -> dict[str, str | None]:
    """Check health of an existing router configuration."""
    router = get_router(db, router_id)
    return check_router_health(
        host=router.host,
        port=router.port,
        username=router.username,
        password=router.password,
    )
