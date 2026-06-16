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


class AccessCreate(BaseModel):
    user_id: int
    router_id: int
    data_limit_gb: Optional[float] = Field(default=None, ge=1)
    valid_days: Optional[int] = Field(default=None, ge=1)

class AccessExtend(BaseModel):
    user_id: int
    router_id: int
    data_limit_gb: Optional[float] = Field(default=None, ge=1)
    valid_days: Optional[int] = Field(default=None, ge=1)

class AccessUpdate(BaseModel):
    data_limit_gb: Optional[float] = Field(default=None, ge=1)
    valid_days: Optional[int] = Field(default=None, ge=1)

class AccessRead(BaseModel):
    id: int
    user_id: int
    router_id: int
    data_limit_gb: Optional[float]
    created_at: datetime
    valid_until: Optional[datetime]

    class Config:
        from_attributes = True
