from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import RouterCreate, RouterRead
from app.services import router_service

router = APIRouter()


@router.post("/", response_model=RouterRead)
def create_router(payload: RouterCreate, db: Session = Depends(get_db)):
    """Create a new MikroTik router configuration."""
    return router_service.create_router(
        db=db,
        name=payload.name,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        password=payload.password,
    )


@router.get("/", response_model=list[RouterRead])
def list_routers(db: Session = Depends(get_db)):
    """List all configured routers."""
    return router_service.list_routers(db=db)


@router.delete("/{router_id}", status_code=204)
def delete_router(router_id: int, db: Session = Depends(get_db)):
    """Delete a router configuration."""
    router_service.delete_router(db=db, router_id=router_id)
    return None


@router.get("/{router_id}/health")
def router_health(router_id: int, db: Session = Depends(get_db)):
    """Check health of a configured router."""
    return router_service.get_router_health(db=db, router_id=router_id)
