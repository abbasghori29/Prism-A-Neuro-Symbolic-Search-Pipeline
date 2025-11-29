"""
Projects Router
Handles project management, schema builder, and document ingestion.
"""

from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, Request, Form, File, UploadFile, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import json

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.schema_definition import SchemaField, FieldType
from app.models.document import Document, ProcessingStatus
from app.services.file_processor import get_file_processor, FileProcessor
from app.services.vector_service import get_vector_service, VectorService
from app.services.dynamic_logic import get_schema_service, DynamicSchemaService


router = APIRouter(prefix="/projects", tags=["Projects"])
templates = Jinja2Templates(directory="app/templates")


# ============================================================================
# DASHBOARD & PROJECT LIST
# ============================================================================

@router.get("", response_class=HTMLResponse)
async def list_projects(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all projects for the current user."""
    result = await db.execute(
        select(Project)
        .where(Project.owner_id == user.id)
        .options(selectinload(Project.schema_fields))
        .order_by(Project.updated_at.desc())
    )
    projects = result.scalars().all()
    
    # Get vector stats for each project
    vector_service = get_vector_service()
    project_stats = {}
    for project in projects:
        if vector_service.is_available:
            stats = vector_service.get_namespace_stats(project.namespace)
            project_stats[project.id] = stats.get("vector_count", 0)
        else:
            project_stats[project.id] = 0
    
    return templates.TemplateResponse(
        "projects/list.html",
        {
            "request": request,
            "user": user,
            "projects": projects,
            "project_stats": project_stats
        }
    )


@router.get("/create", response_class=HTMLResponse)
async def create_project_page(
    request: Request,
    user: User = Depends(get_current_user)
):
    """Render create project form."""
    return templates.TemplateResponse(
        "projects/create.html",
        {
            "request": request, 
            "user": user, 
            "error": None,
            "step": "form",  # form, review
            "name": "",
            "description": "",
            "domain_description": ""
        }
    )


@router.post("/generate-domain", response_class=HTMLResponse)
async def generate_domain_context(
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    user: User = Depends(get_current_user)
):
    """Generate domain context using LLM and show review step."""
    try:
        schema_service = get_schema_service()
        domain_description = schema_service.generate_domain_context(name, description)
        
        return templates.TemplateResponse(
            "projects/create.html",
            {
                "request": request,
                "user": user,
                "error": None,
                "step": "review",  # Show review step
                "name": name,
                "description": description or "",
                "domain_description": domain_description
            }
        )
    except Exception as e:
        return templates.TemplateResponse(
            "projects/create.html",
            {
                "request": request,
                "user": user,
                "error": f"Failed to generate domain context: {str(e)}",
                "step": "form",
                "name": name,
                "description": description or "",
                "domain_description": ""
            },
            status_code=500
        )


@router.post("/create", response_class=HTMLResponse)
async def create_project(
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    domain_description: str = Form(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Create a new project with the provided domain context."""
    # Generate unique namespace
    namespace = Project.generate_namespace(user.id, name)
    
    # Create project
    project = Project(
        name=name,
        description=description,
        domain_description=domain_description,
        namespace=namespace,
        owner_id=user.id
    )
    
    db.add(project)
    await db.commit()
    await db.refresh(project)
    
    return RedirectResponse(
        url=f"/projects/{project.id}/schema",
        status_code=302
    )


# ============================================================================
# PROJECT DETAIL & SCHEMA BUILDER
# ============================================================================

@router.get("/{project_id}", response_class=HTMLResponse)
async def project_detail(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Project overview page."""
    project = await _get_user_project(project_id, user.id, db)
    
    # Get documents
    result = await db.execute(
        select(Document)
        .where(Document.project_id == project_id)
        .order_by(Document.created_at.desc())
    )
    documents = result.scalars().all()
    
    # Get vector stats
    vector_service = get_vector_service()
    vector_count = 0
    if vector_service.is_available:
        stats = vector_service.get_namespace_stats(project.namespace)
        vector_count = stats.get("vector_count", 0)
    
    return templates.TemplateResponse(
        "projects/detail.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "documents": documents,
            "vector_count": vector_count
        }
    )


@router.get("/{project_id}/schema", response_class=HTMLResponse)
async def schema_builder(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Schema configuration page."""
    project = await _get_user_project(project_id, user.id, db)
    
    return templates.TemplateResponse(
        "projects/schema.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "field_types": [ft.value for ft in FieldType],
            "error": None,
            "success": None
        }
    )


@router.post("/{project_id}/schema/add", response_class=HTMLResponse)
async def add_schema_field(
    request: Request,
    project_id: int,
    field_name: str = Form(...),
    field_type: str = Form(...),
    description: str = Form(...),
    is_required: bool = Form(False),
    is_filterable: bool = Form(True),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Add a new schema field."""
    project = await _get_user_project(project_id, user.id, db)
    
    # Validate field name (alphanumeric + underscore)
    import re
    if not re.match(r'^[a-z][a-z0-9_]*$', field_name):
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": "Field name must be lowercase, start with letter, and contain only letters, numbers, underscores",
                "success": None
            },
            status_code=400
        )
    
    # Check for duplicate field name
    result = await db.execute(
        select(SchemaField).where(
            SchemaField.project_id == project_id,
            SchemaField.field_name == field_name
        )
    )
    if result.scalar_one_or_none():
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": f"Field '{field_name}' already exists",
                "success": None
            },
            status_code=400
        )
    
    # Get next order number
    result = await db.execute(
        select(SchemaField)
        .where(SchemaField.project_id == project_id)
        .order_by(SchemaField.order.desc())
    )
    last_field = result.scalars().first()
    next_order = (last_field.order + 1) if last_field else 0
    
    # Create field
    field = SchemaField(
        project_id=project_id,
        field_name=field_name,
        field_type=field_type,
        description=description,
        is_required=is_required,
        is_filterable=is_filterable,
        order=next_order
    )
    
    db.add(field)
    await db.commit()
    
    # Refresh project to get updated schema
    await db.refresh(project)
    result = await db.execute(
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.schema_fields))
    )
    project = result.scalar_one()
    
    return templates.TemplateResponse(
        "projects/schema.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "field_types": [ft.value for ft in FieldType],
            "error": None,
            "success": f"Field '{field_name}' added successfully. You may want to re-index existing documents to extract this new field."
        }
    )


@router.post("/{project_id}/schema/delete/{field_id}")
async def delete_schema_field(
    project_id: int,
    field_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a schema field."""
    project = await _get_user_project(project_id, user.id, db)
    
    result = await db.execute(
        select(SchemaField).where(
            SchemaField.id == field_id,
            SchemaField.project_id == project_id
        )
    )
    field = result.scalar_one_or_none()
    
    if field:
        await db.delete(field)
        await db.commit()
    
    return RedirectResponse(
        url=f"/projects/{project_id}/schema",
        status_code=302
    )


@router.post("/{project_id}/schema/reindex", response_class=HTMLResponse)
async def reindex_documents(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Re-index all documents in a project with the current schema.
    Useful when schema fields are added/updated.
    """
    project = await _get_user_project(project_id, user.id, db)
    
    # Get all documents for this project
    result = await db.execute(
        select(Document)
        .where(Document.project_id == project_id)
        .order_by(Document.created_at)
    )
    documents = result.scalars().all()
    
    if not documents:
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": "No documents found to re-index",
                "success": None
            }
        )
    
    vector_service = get_vector_service()
    if not vector_service.is_available:
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": "Vector service not available",
                "success": None
            }
        )
    
    schema_service = get_schema_service()
    file_processor = get_file_processor()
    
    try:
        total_chunks = 0
        total_vectors = 0
        
        for document in documents:
            if not document.raw_text:
                continue
            
            # Re-chunk (in case chunking logic changed)
            chunks = file_processor.chunk_text(document.raw_text)
            document.chunk_count = len(chunks)
            
            # Re-process each chunk with updated schema
            vectors_to_upsert = []
            vector_ids = []
            
            for i, chunk in enumerate(chunks):
                # Extract metadata using current schema
                metadata = schema_service.extract_metadata(chunk, project)
                
                # Build vector ID
                vector_id = f"{project.namespace}_{document.id}_{i}"
                vector_ids.append(vector_id)
                
                # Prepare metadata for Pinecone
                pinecone_metadata = {
                    "text": chunk,
                    "document_id": str(document.id),
                    "chunk_index": i,
                    "filename": document.original_filename or document.filename
                }
                
                # Add extracted metadata
                if metadata:
                    for key, value in metadata.items():
                        if value is not None:
                            pinecone_metadata[key] = value
                
                # Generate embedding
                embedding = vector_service.embed_text(chunk)
                
                vectors_to_upsert.append({
                    "id": vector_id,
                    "values": embedding,
                    "metadata": pinecone_metadata
                })
            
            # Upsert to Pinecone
            if vectors_to_upsert:
                vector_service.upsert(
                    vectors=vectors_to_upsert,
                    namespace=project.namespace
                )
                total_vectors += len(vectors_to_upsert)
                total_chunks += len(chunks)
            
            # Update document status
            document.status = ProcessingStatus.COMPLETED.value
            document.error_message = None
        
        await db.commit()
        
        # Update project document count
        project.document_count = len([d for d in documents if d.status == ProcessingStatus.COMPLETED.value])
        await db.commit()
        
        # Refresh project with schema
        result = await db.execute(
            select(Project)
            .where(Project.id == project_id)
            .options(selectinload(Project.schema_fields))
        )
        project = result.scalar_one()
        
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": None,
                "success": f"Re-indexed {len(documents)} documents ({total_chunks} chunks, {total_vectors} vectors updated) with current schema."
            }
        )
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return templates.TemplateResponse(
            "projects/schema.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "field_types": [ft.value for ft in FieldType],
                "error": f"Re-indexing failed: {str(e)}",
                "success": None
            }
        )


@router.post("/{project_id}/domain")
async def update_domain(
    project_id: int,
    domain_description: str = Form(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update project domain description."""
    project = await _get_user_project(project_id, user.id, db)
    project.domain_description = domain_description
    await db.commit()
    
    return RedirectResponse(
        url=f"/projects/{project_id}/schema",
        status_code=302
    )


# ============================================================================
# DOCUMENT INGESTION
# ============================================================================

@router.get("/{project_id}/upload", response_class=HTMLResponse)
async def upload_page(
    request: Request,
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Document upload page."""
    project = await _get_user_project(project_id, user.id, db)
    
    return templates.TemplateResponse(
        "projects/upload.html",
        {
            "request": request,
            "user": user,
            "project": project,
            "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
            "error": None,
            "success": None
        }
    )


@router.post("/{project_id}/upload")
async def upload_document(
    request: Request,
    project_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Process document upload and ingest into vector store."""
    project = await _get_user_project(project_id, user.id, db)
    
    # Validate file
    file_processor = get_file_processor()
    if not file_processor.is_supported(file.filename):
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": f"Unsupported file type. Supported: {', '.join(FileProcessor.SUPPORTED_EXTENSIONS.keys())}",
                "success": None
            },
            status_code=400
        )
    
    # Read file content
    content = await file.read()
    content_hash = Document.generate_content_hash(content)
    file_type = file_processor.get_file_type(file.filename)
    
    # Check for duplicate
    result = await db.execute(
        select(Document).where(
            Document.project_id == project_id,
            Document.content_hash == content_hash
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": f"This file has already been uploaded ({existing.original_filename})",
                "success": None
            },
            status_code=400
        )
    
    try:
        # Save file
        saved_filename, file_path = await file_processor.save_upload(
            content, 
            file.filename, 
            project.namespace
        )
        
        # Create document record
        document = Document(
            project_id=project_id,
            filename=saved_filename,
            original_filename=file.filename,
            file_type=file_type,
            file_size=len(content),
            content_hash=content_hash,
            status=ProcessingStatus.PROCESSING.value
        )
        db.add(document)
        await db.commit()
        await db.refresh(document)
        
        # Extract text
        raw_text = await file_processor.extract_text(file_path, file_type)
        document.raw_text = raw_text
        
        # Chunk text
        chunks = file_processor.chunk_text(raw_text)
        document.chunk_count = len(chunks)
        
        # Get services
        schema_service = get_schema_service()
        vector_service = get_vector_service()
        
        if not vector_service.is_available:
            document.status = ProcessingStatus.FAILED.value
            document.error_message = "Vector service not available"
            await db.commit()
            raise HTTPException(500, "Vector service not configured")
        
        # Process each chunk
        vectors_to_upsert = []
        vector_ids = []
        extracted_metadata_all = {}
        
        for i, chunk in enumerate(chunks):
            # Extract metadata using project schema
            metadata = schema_service.extract_metadata(chunk, project)
            
            # Merge metadata
            for k, v in metadata.items():
                if k not in extracted_metadata_all:
                    extracted_metadata_all[k] = v
                elif isinstance(v, list) and isinstance(extracted_metadata_all[k], list):
                    extracted_metadata_all[k].extend(v)
            
            # Add chunk metadata
            metadata["text"] = chunk[:1000]  # Truncate for display
            metadata["chunk_index"] = i
            metadata["document_id"] = str(document.id)
            metadata["filename"] = file.filename
            
            # Generate embedding
            vector_values = vector_service.embed_text(chunk)
            vector_id = vector_service.generate_vector_id(chunk, project.namespace, i)
            
            vectors_to_upsert.append({
                "id": vector_id,
                "values": vector_values,
                "metadata": metadata
            })
            vector_ids.append(vector_id)
        
        # Upsert to Pinecone
        vector_service.upsert_vectors(vectors_to_upsert, project.namespace)
        
        # Update document
        document.status = ProcessingStatus.COMPLETED.value
        document.extracted_metadata = extracted_metadata_all
        document.vector_ids = vector_ids
        document.processed_at = datetime.now(timezone.utc)
        
        # Update project document count
        project.document_count += 1
        
        await db.commit()
        
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": None,
                "success": f"'{file.filename}' processed successfully! {len(chunks)} chunks indexed."
            }
        )
        
    except Exception as e:
        # Update document status on failure
        if 'document' in locals():
            document.status = ProcessingStatus.FAILED.value
            document.error_message = str(e)
            await db.commit()
        
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": f"Processing failed: {str(e)}",
                "success": None
            },
            status_code=500
        )


@router.post("/{project_id}/upload/text")
async def upload_raw_text(
    request: Request,
    project_id: int,
    raw_text: str = Form(...),
    title: str = Form("Untitled"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Process raw text input directly."""
    project = await _get_user_project(project_id, user.id, db)
    
    if not raw_text.strip():
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": "Text content is required",
                "success": None
            },
            status_code=400
        )
    
    try:
        # Create document record
        content_hash = Document.generate_content_hash(raw_text.encode())
        
        document = Document(
            project_id=project_id,
            filename=f"text-{content_hash[:8]}.txt",
            original_filename=title,
            file_type="text/plain",
            file_size=len(raw_text.encode()),
            content_hash=content_hash,
            raw_text=raw_text,
            status=ProcessingStatus.PROCESSING.value
        )
        db.add(document)
        await db.commit()
        await db.refresh(document)
        
        # Process
        file_processor = get_file_processor()
        chunks = file_processor.chunk_text(raw_text)
        document.chunk_count = len(chunks)
        
        schema_service = get_schema_service()
        vector_service = get_vector_service()
        
        if not vector_service.is_available:
            document.status = ProcessingStatus.FAILED.value
            document.error_message = "Vector service not available"
            await db.commit()
            raise HTTPException(500, "Vector service not configured")
        
        # Process chunks
        vectors_to_upsert = []
        vector_ids = []
        extracted_metadata_all = {}
        
        for i, chunk in enumerate(chunks):
            metadata = schema_service.extract_metadata(chunk, project)
            
            for k, v in metadata.items():
                if k not in extracted_metadata_all:
                    extracted_metadata_all[k] = v
            
            metadata["text"] = chunk[:1000]
            metadata["chunk_index"] = i
            metadata["document_id"] = str(document.id)
            metadata["filename"] = title
            
            vector_values = vector_service.embed_text(chunk)
            vector_id = vector_service.generate_vector_id(chunk, project.namespace, i)
            
            vectors_to_upsert.append({
                "id": vector_id,
                "values": vector_values,
                "metadata": metadata
            })
            vector_ids.append(vector_id)
        
        vector_service.upsert_vectors(vectors_to_upsert, project.namespace)
        
        document.status = ProcessingStatus.COMPLETED.value
        document.extracted_metadata = extracted_metadata_all
        document.vector_ids = vector_ids
        document.processed_at = datetime.now(timezone.utc)
        project.document_count += 1
        
        await db.commit()
        
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": None,
                "success": f"Text ingested successfully! {len(chunks)} chunks indexed."
            }
        )
        
    except Exception as e:
        if 'document' in locals():
            document.status = ProcessingStatus.FAILED.value
            document.error_message = str(e)
            await db.commit()
        
        return templates.TemplateResponse(
            "projects/upload.html",
            {
                "request": request,
                "user": user,
                "project": project,
                "supported_types": list(FileProcessor.SUPPORTED_EXTENSIONS.keys()),
                "error": f"Processing failed: {str(e)}",
                "success": None
            },
            status_code=500
        )


@router.post("/{project_id}/documents/{document_id}/delete")
async def delete_document(
    project_id: int,
    document_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a document and its vectors."""
    project = await _get_user_project(project_id, user.id, db)
    
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id
        )
    )
    document = result.scalar_one_or_none()
    
    if document:
        # Delete vectors
        if document.vector_ids:
            vector_service = get_vector_service()
            vector_service.delete_vectors(document.vector_ids, project.namespace)
        
        # Delete file
        file_processor = get_file_processor()
        file_path = f"uploads/{project.namespace}/{document.filename}"
        await file_processor.delete_file(file_path)
        
        # Delete record
        await db.delete(document)
        project.document_count = max(0, project.document_count - 1)
        await db.commit()
    
    return RedirectResponse(
        url=f"/projects/{project_id}",
        status_code=302
    )


@router.post("/{project_id}/delete")
async def delete_project(
    project_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a project and all its data."""
    project = await _get_user_project(project_id, user.id, db)
    
    # Delete all vectors in namespace
    vector_service = get_vector_service()
    vector_service.delete_by_namespace(project.namespace)
    
    # Delete project (cascades to schema_fields and documents)
    await db.delete(project)
    await db.commit()
    
    return RedirectResponse(url="/projects", status_code=302)


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

async def _get_user_project(
    project_id: int, 
    user_id: int, 
    db: AsyncSession
) -> Project:
    """Get project with ownership verification."""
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

