"""
Multi-Tenant Neuro-Symbolic Search Platform
Main FastAPI Application Entry Point
"""

import sys
from pathlib import Path

# Add parent directory to path to allow running from app/ directory
parent_dir = Path(__file__).parent.parent
if str(parent_dir) not in sys.path:
    sys.path.insert(0, str(parent_dir))

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.config import settings
from app.core.database import init_db, close_db
from app.core.security import get_optional_user
from app.routers import auth_router, projects_router, search_router
from app.services.vector_service import VectorService


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    print("🚀 Starting Neuro-Symbolic Search Platform...")
    
    # Check API keys
    if not settings.GROQ_API_KEY:
        print("⚠️ WARNING: GROQ_API_KEY not set in .env file")
    else:
        print("✅ GROQ_API_KEY loaded")
    
    if not settings.PINECONE_API_KEY:
        print("⚠️ WARNING: PINECONE_API_KEY not set in .env file")
    else:
        print("✅ PINECONE_API_KEY loaded")
    
    # Initialize database
    await init_db()
    
    # Ensure upload directory exists
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    
    # Pre-load HuggingFace embeddings and initialize Pinecone
    print("📦 Initializing AI services...")
    try:
        VectorService.initialize()
    except Exception as e:
        print(f"⚠️ Warning: Some AI services failed to initialize: {e}")
        print("   The application will start, but some features may not work.")
        print("   Check your internet connection and API keys.")
    
    # Check service availability
    vector_service = VectorService()
    if vector_service.is_available:
        print(f"✅ Application ready on port {settings.APP_PORT}! Debug mode: {settings.DEBUG}")
    else:
        print(f"⚠️ Application ready on port {settings.APP_PORT}, but vector search is unavailable")
        print("   Upload and search features will not work until Pinecone is connected.")
    
    yield
    
    # Shutdown
    print("🛑 Shutting down...")
    await close_db()


# Create FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="A universal, multi-tenant platform for neuro-symbolic search across any domain.",
    lifespan=lifespan
)

# Mount static files
static_path = Path(__file__).parent / "static"
static_path.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")

# Templates
templates = Jinja2Templates(directory="app/templates")

# Include routers
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(search_router)


# ============================================================================
# ROOT ROUTES
# ============================================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, user=Depends(get_optional_user)):
    """Landing page."""
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    
    return templates.TemplateResponse(
        "home.html",
        {"request": request, "user": None}
    )


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, user=Depends(get_optional_user)):
    """Dashboard redirect to projects list."""
    if not user:
        return RedirectResponse(url="/auth/login", status_code=302)
    
    return RedirectResponse(url="/projects", status_code=302)


# ============================================================================
# ERROR HANDLERS
# ============================================================================

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    """Custom 404 page."""
    return templates.TemplateResponse(
        "errors/404.html",
        {"request": request},
        status_code=404
    )


@app.exception_handler(500)
async def server_error_handler(request: Request, exc):
    """Custom 500 page."""
    return templates.TemplateResponse(
        "errors/500.html",
        {"request": request},
        status_code=500
    )


# ============================================================================
# HEALTH CHECK
# ============================================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.APP_HOST,
        port=settings.APP_PORT,
        reload=settings.DEBUG
    )

