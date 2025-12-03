import os
from pydantic import BaseModel, Field


class Settings(BaseModel):
    app_name: str = Field(default="mikrotik-manager")
    database_url: str = Field(default_factory=lambda: os.getenv("DATABASE_URL", "postgresql+psycopg2://postgres:2@localhost:5432/mikrotik"))
    # MikroTik connection defaults can be overridden per-router but used if not provided
    mikrotik_default_username: str = Field(default_factory=lambda: os.getenv("MIKROTIK_USERNAME", "admin"))
    mikrotik_default_password: str = Field(default_factory=lambda: os.getenv("MIKROTIK_PASSWORD", ""))
    mikrotik_default_port: int = Field(default_factory=lambda: int(os.getenv("MIKROTIK_API_PORT", "8728")))


settings = Settings()
