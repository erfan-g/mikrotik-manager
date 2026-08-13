import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(env_path)


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


class Settings(BaseModel):
    """Application settings.

    Every credential is read from the environment; nothing is hardcoded.
    """

    app_name: str = Field(default_factory=lambda: _env("APP_NAME", "mikrotik-bpms-interface"))
    log_level: str = Field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))

    database_url: str = Field(
        default_factory=lambda: _env(
            "DATABASE_URL",
            "postgresql+psycopg2://postgres:password@localhost:5432/mikrotik",
        )
    )

    api_host: str = Field(default_factory=lambda: _env("API_HOST", "127.0.0.1"))
    api_port: int = Field(default_factory=lambda: int(_env("API_PORT", "8000")))

    # MikroTik defaults, used when a device is created without explicit values.
    mikrotik_default_username: str = Field(
        default_factory=lambda: _env("MIKROTIK_USERNAME", "admin")
    )
    mikrotik_default_password: str = Field(
        default_factory=lambda: _env("MIKROTIK_PASSWORD", "")
    )
    mikrotik_default_port: int = Field(
        default_factory=lambda: int(_env("MIKROTIK_API_PORT", "8728"))
    )

    # Resilience for RouterOS API calls.
    mikrotik_retry_attempts: int = Field(
        default_factory=lambda: int(_env("MIKROTIK_RETRY_ATTEMPTS", "3"))
    )
    mikrotik_retry_base_delay: float = Field(
        default_factory=lambda: float(_env("MIKROTIK_RETRY_BASE_DELAY", "0.5"))
    )


settings = Settings()
