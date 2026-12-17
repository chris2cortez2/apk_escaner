"""Configuración por variables de entorno (ver .env.example en la raíz)."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field("development", description="development | test | production")
    database_url: str = "postgresql://postgres@localhost:54322/postgres"
    db_pool_max: int = 5

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""            # clave pública (publishable/anon); solo para el login proxy
    supabase_service_key: str = ""         # clave de servicio: SOLO en el servidor
    supabase_jwt_secret: str = ""          # proyectos con secreto HS256 heredado
    supabase_jwt_audience: str = "authenticated"
    storage_bucket: str = "documents"
    signed_url_ttl_s: int = 600

    # Seguridad
    token_encryption_keys: str = ""        # claves Fernet separadas por coma; la primera cifra
    cors_origins: str = "http://localhost:5173"
    max_upload_bytes: int = 15 * 1024 * 1024

    # Worker
    worker_id: str = "worker-local"
    worker_poll_interval_s: float = 2.0
    worker_job_types: str = "process_document"

    @property
    def jwks_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
