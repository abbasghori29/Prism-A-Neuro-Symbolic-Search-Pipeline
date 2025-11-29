"""
Routers Package
FastAPI route handlers organized by feature.
"""

from app.routers.auth import router as auth_router
from app.routers.projects import router as projects_router
from app.routers.search import router as search_router

__all__ = ["auth_router", "projects_router", "search_router"]

