from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class RouterCreate(BaseModel):
    name: str
    host: str
    port: int = Field(default=8728)
    username: str
    password: str


class RouterRead(BaseModel):
    id: int
    name: str
    host: str
    port: int
    username: str
    created_at: datetime

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    username: str
    password: str


class UserRead(BaseModel):
    id: int
    username: str
    created_at: datetime

    class Config:
        from_attributes = True


class AssignmentCreate(BaseModel):
    user_id: int
    router_id: int
    data_limit_gb: Optional[int] = Field(default=None, ge=1)

class AssignmentRead(BaseModel):
    id: int
    user_id: int
    router_id: int
    data_limit_gb: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True
