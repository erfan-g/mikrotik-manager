from fastapi import APIRouter

from app.api.routers import assignments, routers, users

main_router = APIRouter()

main_router.include_router(routers.router, prefix="/routers", tags=["routers"])
main_router.include_router(users.router, prefix="/users", tags=["users"])
main_router.include_router(assignments.router, prefix="/assignments", tags=["assignments"])
