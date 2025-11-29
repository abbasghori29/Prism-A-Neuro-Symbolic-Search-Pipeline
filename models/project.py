"""
Project Model
Represents a tenant's project with its own namespace and schema.
"""

from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List, TYPE_CHECKING
import hashlib

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.schema_definition import SchemaField
    from app.models.document import Document


class Project(Base):
    """
    Project model representing a tenant's isolated workspace.
    Each project has its own schema definition and Pinecone namespace.
    """
    
    __tablename__ = "projects"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    namespace: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    owner_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    
    # Project metadata
    domain_description: Mapped[str] = mapped_column(
        Text, 
        nullable=True,
        default="General purpose document collection"
    )
    document_count: Mapped[int] = mapped_column(Integer, default=0)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    
    # Relationships
    owner: Mapped["User"] = relationship("User", back_populates="projects")
    schema_fields: Mapped[List["SchemaField"]] = relationship(
        "SchemaField",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="SchemaField.order"
    )
    documents: Mapped[List["Document"]] = relationship(
        "Document",
        back_populates="project",
        cascade="all, delete-orphan"
    )
    
    @staticmethod
    def generate_namespace(user_id: int, project_name: str) -> str:
        """
        Generate a unique namespace for Pinecone.
        Format: ns-{user_id}-{hash}
        """
        raw = f"{user_id}-{project_name}-{datetime.now(timezone.utc).isoformat()}"
        hash_suffix = hashlib.md5(raw.encode()).hexdigest()[:12]
        return f"ns-{user_id}-{hash_suffix}"
    
    def get_schema_config(self) -> dict:
        """
        Convert schema fields to the format expected by the LLM.
        Returns a dictionary compatible with the ingestion/search logic.
        """
        return {
            "domain": self.domain_description or self.name,
            "fields": [
                {
                    "name": field.field_name,
                    "type": field.field_type,
                    "desc": field.description
                }
                for field in self.schema_fields
            ]
        }
    
    def __repr__(self) -> str:
        return f"<Project {self.name} (ns: {self.namespace})>"

