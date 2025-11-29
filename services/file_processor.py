"""
File Processor Service
Handles file uploads, text extraction, and document chunking.
"""

import os
import uuid
import aiofiles
from typing import List, Tuple, Optional
from pathlib import Path

from app.core.config import settings


class FileProcessor:
    """
    Service for processing uploaded files.
    Handles text extraction from various file formats.
    """
    
    SUPPORTED_EXTENSIONS = {
        ".txt": "text/plain",
        ".pdf": "application/pdf",
        ".csv": "text/csv",
        ".md": "text/markdown",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    
    def __init__(self):
        """Initialize file processor and ensure upload directory exists."""
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
    
    @classmethod
    def is_supported(cls, filename: str) -> bool:
        """Check if file type is supported."""
        ext = Path(filename).suffix.lower()
        return ext in cls.SUPPORTED_EXTENSIONS
    
    @classmethod
    def get_file_type(cls, filename: str) -> str:
        """Get MIME type for a file."""
        ext = Path(filename).suffix.lower()
        return cls.SUPPORTED_EXTENSIONS.get(ext, "application/octet-stream")
    
    async def save_upload(
        self, 
        content: bytes, 
        original_filename: str,
        project_namespace: str
    ) -> Tuple[str, str]:
        """
        Save uploaded file to disk.
        
        Args:
            content: File content bytes
            original_filename: Original file name
            project_namespace: Project namespace for organization
            
        Returns:
            Tuple of (saved_filename, full_path)
        """
        # Create project-specific directory
        project_dir = self.upload_dir / project_namespace
        project_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate unique filename
        ext = Path(original_filename).suffix
        unique_name = f"{uuid.uuid4().hex}{ext}"
        file_path = project_dir / unique_name
        
        # Save file
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
        
        return unique_name, str(file_path)
    
    async def extract_text(self, file_path: str, file_type: str) -> str:
        """
        Extract text content from a file.
        
        Args:
            file_path: Path to the file
            file_type: MIME type of the file
            
        Returns:
            Extracted text content
        """
        if file_type == "text/plain" or file_type == "text/markdown":
            return await self._extract_text_file(file_path)
        elif file_type == "application/pdf":
            return await self._extract_pdf(file_path)
        elif file_type == "text/csv":
            return await self._extract_csv(file_path)
        elif file_type.endswith("wordprocessingml.document"):
            return await self._extract_docx(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")
    
    async def _extract_text_file(self, file_path: str) -> str:
        """Extract text from plain text file."""
        async with aiofiles.open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return await f.read()
    
    async def _extract_pdf(self, file_path: str) -> str:
        """Extract text from PDF file."""
        try:
            from pypdf import PdfReader
            
            reader = PdfReader(file_path)
            text_parts = []
            
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text)
            
            return "\n\n".join(text_parts)
        except Exception as e:
            raise ValueError(f"PDF extraction failed: {e}")
    
    async def _extract_csv(self, file_path: str) -> str:
        """Extract text from CSV file (converts to readable format)."""
        import csv
        
        async with aiofiles.open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = await f.read()
        
        # Parse CSV and convert to text
        lines = content.strip().split("\n")
        if not lines:
            return ""
        
        reader = csv.reader(lines)
        headers = next(reader, [])
        
        # If CSV has only one column or first column looks like sentences, treat as simple list
        if len(headers) == 1 or (len(headers) > 0 and any(len(h) > 50 for h in headers)):
            # Simple sentence list - just extract all non-empty cells
            text_parts = []
            for row in reader:
                for cell in row:
                    if cell and cell.strip():
                        text_parts.append(cell.strip())
            return "\n\n".join(text_parts)
        
        # Structured CSV - convert to readable format
        text_parts = []
        for row in reader:
            if row:
                # If row has only one meaningful value, use it directly
                non_empty = [v for v in row if v and v.strip()]
                if len(non_empty) == 1:
                    text_parts.append(non_empty[0].strip())
                else:
                    # Multiple columns - format as key-value pairs
                    row_text = ". ".join(
                        f"{h}: {v}" for h, v in zip(headers, row) if v and v.strip()
                    )
                    if row_text:
                        text_parts.append(row_text)
        
        return "\n\n".join(text_parts)
    
    async def _extract_docx(self, file_path: str) -> str:
        """Extract text from DOCX file."""
        try:
            from docx import Document
            
            doc = Document(file_path)
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(paragraphs)
        except Exception as e:
            raise ValueError(f"DOCX extraction failed: {e}")
    
    @staticmethod
    def chunk_text(
        text: str,
        chunk_size: int = 1000,
        chunk_overlap: int = 200
    ) -> List[str]:
        """
        Split text into chunks for embedding.
        For CSV-style data (separated by \n\n), each row becomes its own chunk.
        For longer text, splits at paragraph or sentence boundaries.
        
        Args:
            text: Text to split
            chunk_size: Maximum characters per chunk
            chunk_overlap: Overlap between chunks (for long text)
            
        Returns:
            List of text chunks
        """
        if not text:
            return []
        
        # Split by double newlines (paragraphs/CSV rows)
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        
        # If we have multiple paragraphs (CSV rows), each becomes a chunk
        if len(paragraphs) > 1:
            chunks = []
            for para in paragraphs:
                # If paragraph fits in one chunk, use it as-is
                if len(para) <= chunk_size:
                    chunks.append(para)
                else:
                    # Large paragraph - split by sentences or character count
                    import re
                    # Split by sentence endings
                    sentences = re.split(r'([.!?]\s+)', para)
                    current_chunk = ""
                    
                    for i in range(0, len(sentences), 2):
                        sentence = sentences[i] + (sentences[i+1] if i+1 < len(sentences) else "")
                        
                        if len(current_chunk) + len(sentence) <= chunk_size:
                            current_chunk += sentence
                        else:
                            if current_chunk:
                                chunks.append(current_chunk.strip())
                            # If single sentence is too large, split by character
                            if len(sentence) > chunk_size:
                                start = 0
                                while start < len(sentence):
                                    end = start + chunk_size
                                    chunks.append(sentence[start:end].strip())
                                    start = end - chunk_overlap
                            else:
                                current_chunk = sentence
                    
                    if current_chunk:
                        chunks.append(current_chunk.strip())
            
            return chunks if chunks else [text]
        
        # Single paragraph or no clear breaks
        # If it's small, return as single chunk
        if len(text) <= chunk_size:
            return [text]
        
        # Large single paragraph - split with overlap
        chunks = []
        start = 0
        text_length = len(text)
        
        while start < text_length:
            end = start + chunk_size
            
            # Try to break at sentence boundary
            if end < text_length:
                for delimiter in [". ", "! ", "? ", ".\n", "!\n", "?\n"]:
                    sent_break = text.rfind(delimiter, start, end)
                    if sent_break > start + chunk_size // 2:
                        end = sent_break + len(delimiter)
                        break
            
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            start = end - min(chunk_overlap, chunk_size // 4)
            if start >= text_length:
                break
        
        return chunks
    
    async def delete_file(self, file_path: str) -> bool:
        """Delete a file from disk."""
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                return True
            return False
        except Exception:
            return False


# Singleton accessor
_file_processor: Optional[FileProcessor] = None


def get_file_processor() -> FileProcessor:
    """Get or create the file processor singleton."""
    global _file_processor
    if _file_processor is None:
        _file_processor = FileProcessor()
    return _file_processor

