from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import UserCreate, UserRead
from app.services import user_service
from pydantic import BaseModel

router = APIRouter()


@router.post("/", response_model=UserRead)
def create_user(payload: UserCreate, db: Session = Depends(get_db)):
    """Create a new user and ensure hotspot user exists on MikroTik routers."""
    return user_service.create_user(
        db=db,
        username=payload.username,
        password=payload.password,
    )


@router.get("/", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db)):
    """List all users."""
    return user_service.list_users(db=db)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, db: Session = Depends(get_db)):
    """Delete a user."""
    user_service.delete_user(db=db, user_id=user_id)
    return None


class UserPasswordUpdate(BaseModel):
    new_password: str


@router.put("/{user_id}/password", response_model=UserRead)
def change_password(user_id: int, payload: UserPasswordUpdate, db: Session = Depends(get_db)):
    """Change user's hotspot password and propagate to assigned routers."""
    return user_service.update_password(db=db, user_id=user_id, new_password=payload.new_password)
