"""
Vector Service
Handles all Pinecone operations: embedding, upserting, and querying.
"""

import time
import random
import hashlib
from typing import Dict, Any, List, Optional
from pinecone import Pinecone, ServerlessSpec
from langchain_huggingface import HuggingFaceEmbeddings

from app.core.config import settings
from app.models.project import Project


class VectorService:
    """
    Service for vector database operations.
    Handles embeddings, Pinecone index management, and search.
    """
    
    _instance: Optional["VectorService"] = None
    _embeddings: Optional[HuggingFaceEmbeddings] = None
    _pinecone: Optional[Pinecone] = None
    _index = None
    
    def __new__(cls):
        """Singleton pattern for efficient resource usage."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        """Initialize Pinecone and HuggingFace embeddings (lazy initialization)."""
        # Embeddings and Pinecone are now initialized via initialize() method
        # This allows pre-loading on startup
        pass
    
    @classmethod
    def initialize(cls):
        """
        Initialize embeddings and Pinecone connection.
        Call this during application startup.
        """
        if cls._embeddings is None:
            print("⬇️ Loading HuggingFace Embeddings...")
            try:
                # Try to use cached model if available, otherwise download
                import os
                cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
                
                cls._embeddings = HuggingFaceEmbeddings(
                    model_name=settings.EMBEDDING_MODEL,
                    model_kwargs={'device': 'cpu'},
                    encode_kwargs={'normalize_embeddings': True}
                )
                print(f"✅ Embeddings loaded: {settings.EMBEDDING_MODEL}")
            except Exception as e:
                print(f"⚠️ Failed to load embeddings: {e}")
                print("   💡 Tip: Check your internet connection or use a cached model")
                raise
        
        if cls._pinecone is None and settings.PINECONE_API_KEY:
            print("🔌 Connecting to Pinecone...")
            try:
                cls._pinecone = Pinecone(api_key=settings.PINECONE_API_KEY)
                instance = cls()
                instance._ensure_index_exists()
                print("✅ Pinecone initialized")
            except Exception as e:
                error_msg = str(e)
                if "getaddrinfo failed" in error_msg or "NameResolutionError" in error_msg:
                    print(f"⚠️ Pinecone connection failed: DNS resolution error")
                    print("   💡 Check your internet connection and DNS settings")
                elif "Max retries" in error_msg:
                    print(f"⚠️ Pinecone connection failed: Network timeout")
                    print("   💡 Check your internet connection or firewall settings")
                else:
                    print(f"⚠️ Pinecone initialization error: {e}")
                # Don't raise - allow app to continue without Pinecone (will show errors on search)
                cls._pinecone = None
    
    def _ensure_index_exists(self):
        """Create Pinecone index if it doesn't exist."""
        if VectorService._pinecone is None:
            return
        
        try:
            existing_indexes = VectorService._pinecone.list_indexes().names()
            
            if settings.PINECONE_INDEX_NAME not in existing_indexes:
                print(f"🔨 Creating Pinecone Index: {settings.PINECONE_INDEX_NAME}...")
                VectorService._pinecone.create_index(
                    name=settings.PINECONE_INDEX_NAME,
                    dimension=settings.EMBEDDING_DIMENSION,
                    metric="cosine",
                    spec=ServerlessSpec(
                        cloud="aws", 
                        region=settings.PINECONE_ENVIRONMENT
                    ),
                )
                print(f"✅ Index '{settings.PINECONE_INDEX_NAME}' created!")
                time.sleep(5)  # Wait for index readiness
            else:
                print(f"✅ Using existing index: {settings.PINECONE_INDEX_NAME}")
            
            VectorService._index = VectorService._pinecone.Index(settings.PINECONE_INDEX_NAME)
            
        except Exception as e:
            error_msg = str(e)
            if "getaddrinfo failed" in error_msg or "NameResolutionError" in error_msg:
                print(f"⚠️ Pinecone connection failed: Cannot resolve DNS for api.pinecone.io")
                print("   💡 Check your internet connection, DNS settings, or firewall")
            elif "Max retries" in error_msg or "timeout" in error_msg.lower():
                print(f"⚠️ Pinecone connection failed: Network timeout")
                print("   💡 Check your internet connection or try again later")
            else:
                print(f"⚠️ Pinecone initialization error: {e}")
            VectorService._index = None
    
    @property
    def is_available(self) -> bool:
        """Check if vector service is properly initialized."""
        return VectorService._index is not None
    
    def embed_text(self, text: str, max_retries: int = 5) -> List[float]:
        """
        Generate embeddings with exponential backoff for rate limits.
        
        Args:
            text: Text to embed
            max_retries: Maximum retry attempts
            
        Returns:
            List of embedding values
        """
        # Lazy initialization fallback (should be pre-loaded on startup)
        if VectorService._embeddings is None:
            VectorService.initialize()
        
        for attempt in range(max_retries):
            try:
                return VectorService._embeddings.embed_query(text)
            except Exception as e:
                if attempt == max_retries - 1:
                    raise RuntimeError(f"Failed to generate embeddings: {e}")
                delay = (2 ** attempt) + random.random()
                print(f"⚠️ Embedding retry in {delay:.2f}s...")
                time.sleep(delay)
        
        raise RuntimeError("Embedding generation failed")
    
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embedding vectors
        """
        # Lazy initialization fallback (should be pre-loaded on startup)
        if VectorService._embeddings is None:
            VectorService.initialize()
        
        return VectorService._embeddings.embed_documents(texts)
    
    @staticmethod
    def generate_vector_id(text: str, namespace: str, index: int = 0) -> str:
        """
        Generate a deterministic vector ID.
        
        Args:
            text: Source text content
            namespace: Project namespace
            index: Chunk index for multi-chunk documents
            
        Returns:
            Deterministic hash ID
        """
        raw = f"{namespace}-{text[:100]}-{index}"
        return hashlib.md5(raw.encode()).hexdigest()
    
    def upsert_vectors(
        self,
        vectors: List[Dict[str, Any]],
        namespace: str,
        batch_size: int = 100
    ) -> int:
        """
        Upsert vectors to Pinecone in the specified namespace.
        
        Args:
            vectors: List of vector records with id, values, and metadata
            namespace: Project namespace for multi-tenancy
            batch_size: Batch size for upserting
            
        Returns:
            Number of vectors upserted
        """
        if not self.is_available:
            raise RuntimeError("Vector service not available")
        
        total_upserted = 0
        
        for i in range(0, len(vectors), batch_size):
            batch = vectors[i:i + batch_size]
            try:
                VectorService._index.upsert(
                    vectors=batch,
                    namespace=namespace
                )
                total_upserted += len(batch)
                print(f"   📤 Upserted {len(batch)} vectors to {namespace}")
                
                # Rate limiting
                if i + batch_size < len(vectors):
                    time.sleep(0.5)
                    
            except Exception as e:
                print(f"⚠️ Upsert error: {e}")
                raise
        
        return total_upserted
    
    def search(
        self,
        query_text: str,
        namespace: str,
        top_k: int = 10,
        filter: Optional[Dict[str, Any]] = None,
        include_metadata: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Search vectors in the specified namespace.
        
        Args:
            query_text: Search query to embed
            namespace: Project namespace
            top_k: Number of results to return
            filter: Optional Pinecone filter
            include_metadata: Whether to include metadata in results
            
        Returns:
            List of search results with id, score, and metadata
        """
        if not self.is_available:
            return []
        
        try:
            # Generate query embedding
            query_vector = self.embed_text(query_text)
            
            # DEBUG: Print filter for debugging
            if filter:
                print(f"🔍 Pinecone filter: {filter}")
            
            # Execute search
            results = VectorService._index.query(
                vector=query_vector,
                namespace=namespace,
                top_k=top_k,
                filter=filter if filter else None,
                include_metadata=include_metadata
            )
            
            # DEBUG: Print result count
            if filter:
                print(f"🔍 Filter returned {len(results.matches) if hasattr(results, 'matches') else 0} results")
            
            # Format results - ensure matches is iterable
            if not hasattr(results, 'matches'):
                print(f"⚠️ Search results missing 'matches' attribute: {type(results)}")
                return []
            
            matches = results.matches
            if not matches:
                return []
            
            # Ensure matches is iterable
            if not hasattr(matches, '__iter__') or isinstance(matches, (str, bytes)):
                print(f"⚠️ Search matches is not iterable: {type(matches)}")
                return []
            
            # Format results
            formatted = []
            for match in matches:
                try:
                    formatted.append({
                        "id": getattr(match, 'id', 'unknown'),
                        "score": getattr(match, 'score', 0.0),
                        "metadata": getattr(match, 'metadata', {}) or {}
                    })
                except Exception as e:
                    print(f"⚠️ Error formatting match: {e}")
                    continue
            
            return formatted
            
        except Exception as e:
            print(f"⚠️ Search error: {e}")
            import traceback
            traceback.print_exc()
            return []
    
    def delete_by_namespace(self, namespace: str) -> bool:
        """
        Delete all vectors in a namespace.
        
        Args:
            namespace: Namespace to clear
            
        Returns:
            Success status
        """
        if not self.is_available:
            return False
        
        try:
            VectorService._index.delete(
                delete_all=True,
                namespace=namespace
            )
            print(f"🗑️ Cleared namespace: {namespace}")
            return True
        except Exception as e:
            print(f"⚠️ Delete error: {e}")
            return False
    
    def delete_vectors(self, vector_ids: List[str], namespace: str) -> bool:
        """
        Delete specific vectors by ID.
        
        Args:
            vector_ids: List of vector IDs to delete
            namespace: Namespace containing the vectors
            
        Returns:
            Success status
        """
        if not self.is_available:
            return False
        
        try:
            VectorService._index.delete(
                ids=vector_ids,
                namespace=namespace
            )
            return True
        except Exception as e:
            print(f"⚠️ Delete error: {e}")
            return False
    
    def get_namespace_stats(self, namespace: str) -> Dict[str, Any]:
        """
        Get statistics for a namespace.
        
        Args:
            namespace: Namespace to query
            
        Returns:
            Statistics dictionary
        """
        if not self.is_available:
            return {"vector_count": 0}
        
        try:
            stats = VectorService._index.describe_index_stats()
            ns_stats = stats.namespaces.get(namespace, {})
            return {
                "vector_count": getattr(ns_stats, 'vector_count', 0),
                "total_vector_count": stats.total_vector_count
            }
        except Exception as e:
            print(f"⚠️ Stats error: {e}")
            return {"vector_count": 0}


# Singleton accessor
_vector_service: Optional[VectorService] = None


def get_vector_service() -> VectorService:
    """Get or create the vector service singleton."""
    global _vector_service
    if _vector_service is None:
        _vector_service = VectorService()
    return _vector_service

