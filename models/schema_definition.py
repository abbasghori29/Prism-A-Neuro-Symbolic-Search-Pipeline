"""
Schema Definition Model
Stores dynamic schema field definitions for each project.
"""

from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer, Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import TYPE_CHECKING
import enum

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.project import Project


class FieldType(str, enum.Enum):
    """Supported field types for schema definitions."""
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    LIST_STRING = "list[string]"
    DATE = "date"


class SchemaField(Base):
    """
    Schema field definition for a project.
    Defines metadata fields that will be extracted from documents.
    """
    
    __tablename__ = "schema_fields"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, ForeignKey("projects.id"), nullable=False)
    
    # Field definition
    field_name: Mapped[str] = mapped_column(String(100), nullable=False)
    field_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=FieldType.STRING.value
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    
    # Optional constraints
    is_required: Mapped[bool] = mapped_column(default=False)
    is_filterable: Mapped[bool] = mapped_column(default=True)
    default_value: Mapped[str] = mapped_column(String(255), nullable=True)
    
    # Ordering for UI display
    order: Mapped[int] = mapped_column(Integer, default=0)
    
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
    project: Mapped["Project"] = relationship("Project", back_populates="schema_fields")
    
    def to_llm_format(self) -> dict:
        """Convert to format expected by LLM prompts."""
        return {
            "name": self.field_name,
            "type": self.field_type,
            "desc": self.description
        }
    
    @staticmethod
    def get_pinecone_type_mapping() -> dict:
        """
        Map field types to Pinecone-compatible types.
        Pinecone supports: str, int, float, bool, list[str]
        """
        return {
            FieldType.STRING.value: str,
            FieldType.INTEGER.value: int,
            FieldType.FLOAT.value: float,
            FieldType.BOOLEAN.value: bool,
            FieldType.LIST_STRING.value: list,
            FieldType.DATE.value: str,  # Store dates as ISO strings
        }
    
    def __repr__(self) -> str:
        return f"<SchemaField {self.field_name}: {self.field_type}>"

