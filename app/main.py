from fastapi import FastAPI

from app.api.routers import main_router
from app.db.database import engine
from app.models import models


def create_app() -> FastAPI:
    app = FastAPI(title="MikroTik Manager API")

    @app.on_event("startup")
    def on_startup():
        # models.Base.metadata.drop_all(bind=engine)
        models.Base.metadata.create_all(bind=engine)

    app.include_router(main_router, prefix="/api")
    return app


app = create_app()