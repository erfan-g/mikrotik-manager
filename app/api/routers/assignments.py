from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import AssignmentCreate, AssignmentRead
from app.services import assignment_service

router = APIRouter()


@router.post("/", response_model=AssignmentRead)
def create_assignment(payload: AssignmentCreate, db: Session = Depends(get_db)):
    """Create assignment and corresponding hotspot user on MikroTik router."""
    return assignment_service.create_assignment(
        db=db,
        user_id=payload.user_id,
        router_id=payload.router_id,
        data_limit_gb=payload.data_limit_gb,
    )


@router.delete("/{assignment_id}", status_code=204)
def delete_assignment(assignment_id: int, db: Session = Depends(get_db)):
    """Delete assignment and optionally remove hotspot user from MikroTik router."""
    assignment_service.delete_assignment(db=db, assignment_id=assignment_id)
    return None
