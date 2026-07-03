from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class Router(Base):
    __tablename__ = "routers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    host: Mapped[str] = mapped_column(String(255), index=True)
    port: Mapped[int] = mapped_column(Integer, default=8728)
    username: Mapped[str] = mapped_column(String(100))
    password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    accesses: Mapped[list["UserRouterAccess"]] = relationship(
        back_populates="router", cascade="all, delete-orphan"
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    accesses: Mapped[list["UserRouterAccess"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserRouterAccess(Base):
    __tablename__ = "user_router_access"
    __table_args__ = (
        UniqueConstraint("user_id", "router_id", name="uq_user_router"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    router_id: Mapped[int] = mapped_column(ForeignKey("routers.id", ondelete="CASCADE"))

    data_limit_gb: Mapped[int] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Cached User Manager object names for faster lookups / cleanup.
    # Naming convention: pf_<username> / lim_<username>. Nullable for
    # backward compatibility with pre-migration rows.
    profile_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    limitation_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    user: Mapped[User] = relationship(back_populates="accesses")
    router: Mapped[Router] = relationship(back_populates="accesses")
