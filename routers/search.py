"""
Search Router
Handles neuro-symbolic search with dynamic routing.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Request, Form, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import json

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.project import Project
from app.services.vector_service import get_vector_service
from app.services.dynamic_logic import get_schema_service


router = APIRouter(prefix="/search", tags=["Search"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/{project_id}", response_class=HTMLResponse)
async def search_page(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Render search interface for a project."""
    project = await _get_user_project(project_id, user.id, db)
    
    return templates.TemplateResponse(
        "search/search.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "query": "",
            "results": None,
            "search_info": None,
            "error": None
        }
    )


@router.post("/{project_id}", response_class=HTMLResponse)
async def execute_search(
    request: Request,
    project_id: int,
    query: str = Form(...),
    search_mode: str = Form("neuro-symbolic"),
    top_k: int = Form(10),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Execute search and return results."""
    project = await _get_user_project(project_id, user.id, db)
    
    if not query.strip():
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": "",
                "results": None,
                "search_info": None,
                "error": "Please enter a search query"
            }
        )
    
    vector_service = get_vector_service()
    
    if not vector_service.is_available:
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "results": None,
                "search_info": None,
                "error": "Vector service not available. Please configure Pinecone API key."
            }
        )
    
    try:
        # Check if namespace has any vectors
        stats = vector_service.get_namespace_stats(project.namespace)
        vector_count = stats.get("vector_count", 0)
        
        if vector_count == 0:
            return templates.TemplateResponse(
                "search/search.html",
                {
                    "request": request,
                    "user": user,
                    "project": project,
                    "query": query,
                    "results": None,
                    "search_info": None,
                    "error": f"No documents indexed yet! Upload documents first. (Namespace '{project.namespace}' has 0 vectors)"
                }
            )
        
        search_info = {
            "mode": search_mode,
            "original_query": query,
            "filter": {},
            "semantic_query": query,
            "vector_count": vector_count
        }
        
        if search_mode == "neuro-symbolic" and project.schema_fields:
            # Generate filter using LLM
            schema_service = get_schema_service()
            routing_result = schema_service.generate_search_filter(query, project)
            
            search_info["filter"] = routing_result.get("filter", {})
            search_info["semantic_query"] = routing_result.get("search_query", query)
            
            # DEBUG: Try a pure filter query first (no semantic search) to test filter
            if search_info["filter"]:
                # Test filter-only query (using a dummy vector)
                try:
                    filter_only_results = vector_service.search(
                        query_text="test",  # Dummy query
                        namespace=project.namespace,
                        top_k=100,  # Get more results to see what's there
                        filter=search_info["filter"]
                    )
                    search_info["filter_only_count"] = len(filter_only_results)
                    search_info["filter_debug"] = {
                        "filter_applied": search_info["filter"],
                        "results_with_filter": len(filter_only_results),
                        "sample_metadata": filter_only_results[0].get("metadata", {}) if filter_only_results else None
                    }
                except Exception as e:
                    search_info["filter_debug"] = {"error": str(e)}
            
            # Execute filtered search
            results = vector_service.search(
                query_text=search_info["semantic_query"],
                namespace=project.namespace,
                top_k=top_k,
                filter=search_info["filter"] if search_info["filter"] else None
            )
        else:
            # Naive semantic search (no filter)
            results = vector_service.search(
                query_text=query,
                namespace=project.namespace,
                top_k=top_k
            )
        
        search_info["result_count"] = len(results)
        
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "results": results,
                "search_info": search_info,
                "error": None
            }
        )
        
    except Exception as e:
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "results": None,
                "search_info": None,
                "error": f"Search failed: {str(e)}"
            }
        )


@router.get("/{project_id}/debug", response_class=HTMLResponse)
async def debug_metadata(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Debug endpoint to see what metadata is actually stored in Pinecone.
    Shows sample vectors and their metadata.
    """
    project = await _get_user_project(project_id, user.id, db)
    
    vector_service = get_vector_service()
    if not vector_service.is_available:
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": "",
                "results": None,
                "search_info": None,
                "error": "Vector service not available"
            }
        )
    
    try:
        # Get some sample vectors without any filter
        sample_results = vector_service.search(
            query_text="poet",  # Generic query
            namespace=project.namespace,
            top_k=20,
            filter=None  # No filter to see all data
        )
        
        # Extract unique metadata samples
        metadata_samples = []
        seen_combos = set()
        
        for result in sample_results[:10]:  # First 10 results
            meta = result.get("metadata", {})
            # Create a signature to avoid duplicates
            sig = tuple(sorted(meta.items()))
            if sig not in seen_combos:
                seen_combos.add(sig)
                metadata_samples.append({
                    "id": result.get("id"),
                    "score": result.get("score"),
                    "metadata": meta
                })
        
        return templates.TemplateResponse(
            "search/debug.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "samples": metadata_samples,
                "total_checked": len(sample_results)
            }
        )
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return templates.TemplateResponse(
            "search/search.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": "",
                "results": None,
                "search_info": None,
                "error": f"Debug failed: {str(e)}"
            }
        )


@router.get("/{project_id}/api", response_class=JSONResponse)
async def api_search(
    project_id: int,
    q: str = Query(..., description="Search query"),
    mode: str = Query("neuro-symbolic", description="Search mode: naive or neuro-symbolic"),
    top_k: int = Query(10, description="Number of results"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    API endpoint for search (returns JSON).
    Useful for programmatic access or AJAX calls.
    """
    project = await _get_user_project(project_id, user.id, db)
    
    vector_service = get_vector_service()
    
    if not vector_service.is_available:
        return JSONResponse(
            {"error": "Vector service not available"},
            status_code=503
        )
    
    try:
        if mode == "neuro-symbolic" and project.schema_fields:
            schema_service = get_schema_service()
            routing_result = schema_service.generate_search_filter(q, project)
            
            results = vector_service.search(
                query_text=routing_result.get("search_query", q),
                namespace=project.namespace,
                top_k=top_k,
                filter=routing_result.get("filter") or None
            )
            
            return JSONResponse({
                "query": q,
                "mode": mode,
                "filter": routing_result.get("filter", {}),
                "semantic_query": routing_result.get("search_query", q),
                "results": results
            })
        else:
            results = vector_service.search(
                query_text=q,
                namespace=project.namespace,
                top_k=top_k
            )
            
            return JSONResponse({
                "query": q,
                "mode": "naive",
                "filter": {},
                "semantic_query": q,
                "results": results
            })
            
    except Exception as e:
        return JSONResponse(
            {"error": str(e)},
            status_code=500
        )


def _ensure_results_list(results) -> list:
    """Ensure results is always a list of dicts."""
    if results is None:
        return []
    if isinstance(results, list):
        # Validate each item is a dict
        validated = []
        for item in results:
            if isinstance(item, dict):
                validated.append(item)
            elif hasattr(item, '__dict__') or hasattr(item, 'id'):
                # Convert object to dict
                validated.append({
                    'id': getattr(item, 'id', 'unknown'),
                    'score': getattr(item, 'score', 0.0),
                    'metadata': getattr(item, 'metadata', {}) or {}
                })
            else:
                print(f"⚠️ Skipping invalid result item: {type(item)} = {item}")
        return validated
    # If it's not a list, return empty
    print(f"⚠️ Results is not a list: {type(results)} = {results}")
    return []


@router.get("/{project_id}/compare", response_class=HTMLResponse)
async def compare_search_modes_get(
    request: Request,
    project_id: int,
    q: str = Query("", description="Search query"),
    top_k: int = Query(5, description="Number of results"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Compare page - shows form with pre-filled query."""
    project = await _get_user_project(project_id, user.id, db)
    
    return templates.TemplateResponse(
        "search/compare.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "query": q,
            "naive_results": None,
            "neuro_results": None,
            "filter_info": None,
            "error": None
        }
    )


@router.post("/{project_id}/compare", response_class=HTMLResponse)
async def compare_search_modes(
    request: Request,
    project_id: int,
    query: str = Form(...),
    top_k: str = Form("5"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Compare naive vs neuro-symbolic search side by side."""
    project = await _get_user_project(project_id, user.id, db)
    
    # Convert top_k to int
    try:
        top_k_int = int(top_k) if isinstance(top_k, str) else top_k
    except (ValueError, TypeError):
        top_k_int = 5
    
    vector_service = get_vector_service()
    
    if not vector_service.is_available:
        return templates.TemplateResponse(
            "search/compare.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "naive_results": None,
                "neuro_results": None,
                "filter_info": None,
                "error": "Vector service not available"
            }
        )
    
    try:
        # Naive search
        naive_results_raw = vector_service.search(
            query_text=query,
            namespace=project.namespace,
            top_k=top_k_int
        )
        
        # Ensure results is a proper list of dicts
        naive_results = _ensure_results_list(naive_results_raw)
        
        # Neuro-symbolic search
        filter_info = {"filter": {}, "semantic_query": query}
        neuro_results = list(naive_results)  # Make a copy
        
        if project.schema_fields:
            schema_service = get_schema_service()
            routing_result = schema_service.generate_search_filter(query, project)
            filter_info = routing_result
            
            neuro_results_raw = vector_service.search(
                query_text=routing_result.get("search_query", query),
                namespace=project.namespace,
                top_k=top_k_int,
                filter=routing_result.get("filter") or None
            )
            
            # Ensure results is a proper list of dicts
            neuro_results = _ensure_results_list(neuro_results_raw)
        
        return templates.TemplateResponse(
            "search/compare.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "naive_results": naive_results,
                "neuro_results": neuro_results,
                "filter_info": filter_info,
                "error": None
            }
        )
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return templates.TemplateResponse(
            "search/compare.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "query": query,
                "naive_results": [],
                "neuro_results": [],
                "filter_info": None,
                "error": f"Error: {str(e)}"
            }
        )


async def _get_user_project(
    project_id: int,
    user_id: int,
    db: AsyncSession
) -> Project:
    """Get project with ownership verification."""
    from fastapi import HTTPException, status
    
    result = await db.execute(
        select(Project)
        .where(Project.id == project_id, Project.owner_id == user_id)
        .options(selectinload(Project.schema_fields))
    )
    project = result.scalar_one_or_none()
    
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    
    return project

