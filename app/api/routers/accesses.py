from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import AccessCreate, AccessRead, AccessExtend, AccessUpdate
from app.services import access_service

router = APIRouter()


@router.post("/", response_model=AccessRead)
def create_access(payload: AccessCreate, db: Session = Depends(get_db)):
    """Create access and provision a User Manager user on the MikroTik router."""
    return access_service.create_access(
        db=db,
        user_id=payload.user_id,
        router_id=payload.router_id,
        data_limit_gb=payload.data_limit_gb,
        valid_days=payload.valid_days,
    )


@router.post("/extend/{assignment_id}", response_model=AccessRead)
def extend_access(assignment_id: int, payload: AccessExtend, db: Session = Depends(get_db)):
    """Extend the data cap and/or validity of an existing access assignment."""
    return access_service.extend_access(
        db=db,
        assignment_id=assignment_id,
        data_limit_gb=payload.data_limit_gb,
        valid_days=payload.valid_days,
    )


@router.delete("/{assignment_id}", status_code=204)
def delete_access(assignment_id: int, db: Session = Depends(get_db)):
    """Delete access and remove the User Manager user when no accesses remain."""
    access_service.delete_access(db=db, assignment_id=assignment_id)
    return None


@router.patch("/{assignment_id}", response_model=AccessRead)
def update_access(assignment_id: int, payload: AccessUpdate, db: Session = Depends(get_db)):
    """Update access data limit or validity."""
    updates = payload.model_dump(exclude_unset=True)
    return access_service.update_access(db=db, assignment_id=assignment_id, updates=updates)
