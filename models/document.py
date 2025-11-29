"""
Document Model
Tracks uploaded documents and their processing status.
"""

from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer, JSON, Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import TYPE_CHECKING, Optional, Dict, Any
import enum
import hashlib

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.project import Project


class ProcessingStatus(str, enum.Enum):
    """Document processing status."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Document(Base):
    """
    Document model representing an uploaded file.
    Tracks processing status and extracted metadata.
    """
    
    __tablename__ = "documents"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, ForeignKey("projects.id"), nullable=False)
    
    # File info
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    
    # Content
    raw_text: Mapped[str] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    
    # Processing
    status: Mapped[str] = mapped_column(
        String(20),
        default=ProcessingStatus.PENDING.value
    )
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    
    # Extracted metadata (stored as JSON for reference)
    extracted_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    
    # Vector IDs in Pinecone (for deletion/updates)
    vector_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    
    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="documents")
    
    @staticmethod
    def generate_content_hash(content: bytes) -> str:
        """Generate SHA-256 hash of file content."""
        return hashlib.sha256(content).hexdigest()
    
    @staticmethod
    def generate_vector_id(doc_id: int, chunk_index: int) -> str:
        """Generate deterministic vector ID for a document chunk."""
        raw = f"doc-{doc_id}-chunk-{chunk_index}"
        return hashlib.md5(raw.encode()).hexdigest()
    
    def __repr__(self) -> str:
        return f"<Document {self.original_filename} ({self.status})>"

