"""
Application Configuration
Central configuration hub for all environment variables and settings.
"""

import os
from pathlib import Path
from pydantic_settings import BaseSettings
from functools import lru_cache

# Try to load .env explicitly using python-dotenv as fallback
try:
    from dotenv import load_dotenv
    # Get the app directory (where this config file is located)
    APP_DIR = Path(__file__).parent.parent
    ENV_FILE = APP_DIR / ".env"
    # Load .env file if it exists
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
        print(f"✅ Loaded .env from: {ENV_FILE}")
    else:
        # Try current directory
        load_dotenv(override=False)
        print(f"⚠️ .env file not found at {ENV_FILE}, trying current directory")
except ImportError:
    # python-dotenv not installed, rely on pydantic-settings
    APP_DIR = Path(__file__).parent.parent
    ENV_FILE = APP_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment or defaults."""
    
    # Application
    APP_NAME: str = "Neuro-Symbolic Search Platform"
    APP_VERSION: str = "1.0.0"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8080
    DEBUG: bool = True
    SECRET_KEY: str = "your-super-secret-key-change-in-production-min-32-chars"
    
    # PostgreSQL Database
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "NSS"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "abbas"
    
    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    @property
    def DATABASE_URL_SYNC(self) -> str:
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    # Pinecone
    PINECONE_API_KEY: str = ""
    PINECONE_ENVIRONMENT: str = "us-east-1"
    PINECONE_INDEX_NAME: str = "nss-universal-index"
    
    # Groq LLM
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "groq/compound"
    
    # HuggingFace Embeddings
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIMENSION: int = 384
    
    # JWT Auth
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    
    # File Upload
    MAX_UPLOAD_SIZE_MB: int = 50
    UPLOAD_DIR: str = "uploads"
    
    class Config:
        env_file = str(ENV_FILE) if ENV_FILE.exists() else ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()


settings = get_settings()

