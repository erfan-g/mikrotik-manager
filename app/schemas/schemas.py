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
    shared_secret: Optional[int] = Field(default=None, ge=1, description="Max simultaneous sessions for the UM user")

class AccessExtend(BaseModel):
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
    profile_name: Optional[str] = None
    limitation_name: Optional[str] = None

    class Config:
        from_attributes = True


# ------------------------------------------------------------------ #
# User Manager specific schemas
# ------------------------------------------------------------------ #
class SharedSecretUpdate(BaseModel):
    shared_secret: Optional[int] = Field(default=None, ge=1, description="Max simultaneous sessions for the UM user")


class SessionRead(BaseModel):
    id: Optional[str] = None
    user: Optional[str] = None
    address: Optional[str] = None
    nas: Optional[str] = None
    started: Optional[str] = None
    ended: Optional[str] = None
    active: bool = False
    uptime: Optional[str] = None
    bytes_in: Optional[str] = None
    bytes_out: Optional[str] = None
    download: Optional[str] = None
    upload: Optional[str] = None


class UsageRead(BaseModel):
    username: str
    limit_bytes: Optional[int] = None
    consumed_bytes: int = 0
    remaining_bytes: Optional[int] = None

