from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://localhost/twiggy_genie"
    jwt_secret_key: str | None = None
    jwt_access_token_minutes: int = Field(default=30, gt=0)
    environment: str = "development"
    order_simulator_poll_seconds: float = Field(default=5, gt=0)
    order_simulator_stage_seconds: float = Field(default=30, ge=0)
    mcp_allowed_hosts: str = (
        "localhost,localhost:*,127.0.0.1,127.0.0.1:*,testserver"
    )
    mcp_allowed_origins: str = (
        "http://localhost:6274,http://127.0.0.1:6274"
    )
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    genie_api_url: str = "http://127.0.0.1:8000"
    llm_mode: str = "auto"
    llm_provider: str = "groq"
    llm_fallback_order: str = "gemini,openrouter,ollama"
    search_intent_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    search_database_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    groq_api_key: str | None = None
    groq_model: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    openrouter_api_key: str | None = None
    openrouter_model: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str | None = None
    location_reverse_geocode_url: str = "https://nominatim.openstreetmap.org/reverse"
    location_reverse_geocode_api_key: str | None = None
    location_reverse_geocode_key_param: str = "key"
    location_forward_geocode_url: str = "https://nominatim.openstreetmap.org/search"
    image_storage_backend: str = "local"
    image_storage_path: str = "backend/static/food-images"
    image_public_base_url: str = ""
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
