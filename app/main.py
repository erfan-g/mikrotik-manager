import logging

from fastapi import FastAPI

from app.api.routers import main_router
from app.core.settings import settings
from app.db.database import engine
from app.models import models


def configure_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )


def create_app() -> FastAPI:
    configure_logging()

    app = FastAPI(
        title="MikroTik / BPMS Internet Charge Interface",
        version="0.2.0",
        description=(
            "Interface service between BPMS and MikroTik User Manager. "
            "Packages are defined once as a service catalog; charge requests "
            "only reference a package and are idempotent on request_id."
        ),
    )

    @app.on_event("startup")
    def on_startup() -> None:
        # The project is still in development, so the schema is created
        # directly. Introduce migrations before the first real deployment.
        models.Base.metadata.create_all(bind=engine)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name}

    app.include_router(main_router, prefix="/api")
    return app


app = create_app()
