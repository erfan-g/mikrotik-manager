from fastapi import APIRouter

from app.api.routers import internet, logs, mikrotiks, packages, sync, users

main_router = APIRouter()

main_router.include_router(mikrotiks.router, prefix="/mikrotiks", tags=["mikrotiks"])
main_router.include_router(packages.router, prefix="/packages", tags=["packages"])
main_router.include_router(users.router, prefix="/users", tags=["users"])
main_router.include_router(internet.router, prefix="/internet", tags=["internet"])
main_router.include_router(sync.router, prefix="/sync", tags=["sync"])
main_router.include_router(logs.router, prefix="/logs", tags=["logs"])
