import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field


env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(env_path)


class Settings(BaseModel):
    app_name: str = Field(default_factory=lambda: os.getenv("APP_NAME", "mikrotik-manager"))
    database_url: str = Field(default_factory=lambda: os.getenv("DATABASE_URL", "postgresql+psycopg2://username:password@localhost:5432/mikrotik"))
    api_host: str = Field(default_factory=lambda: os.getenv("API_HOST", "127.0.0.1"))
    api_port: int = Field(default_factory=lambda: int(os.getenv("API_PORT", "8000")))
    # MikroTik connection defaults can be overridden per-router but used if not provided
    mikrotik_default_username: str = Field(default_factory=lambda: os.getenv("MIKROTIK_USERNAME", "admin"))
    mikrotik_default_password: str = Field(default_factory=lambda: os.getenv("MIKROTIK_PASSWORD", ""))
    mikrotik_default_port: int = Field(default_factory=lambda: int(os.getenv("MIKROTIK_API_PORT", "8728")))
    # User Manager (ROS7) defaults
    um_shared_secret_default: str | None = Field(
        default_factory=lambda: os.getenv("UM_SHARED_SECRET_DEFAULT") or None
    )


settings = Settings()
