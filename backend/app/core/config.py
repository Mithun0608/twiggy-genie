from functools import lru_cache
from sqlalchemy.engine import make_url

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://localhost/twiggy_genie"
    jwt_secret_key: str | None = None
    jwt_access_token_minutes: int = Field(default=30, gt=0)
    environment: str = "development"
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    order_simulator_poll_seconds: float = Field(default=5, gt=0)
    order_simulator_stage_seconds: float = Field(default=30, ge=0)
    order_simulator_max_consecutive_failures: int = Field(default=5, ge=1, le=20)
    order_simulator_retry_base_seconds: float = Field(default=1.0, gt=0, le=30)
    order_simulator_retry_max_seconds: float = Field(default=30.0, gt=0, le=300)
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
    llm_request_timeout_seconds: float = Field(default=12.0, gt=0, le=120)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_retry_base_seconds: float = Field(default=0.25, ge=0, le=5)
    llm_retry_max_seconds: float = Field(default=1.5, ge=0, le=30)
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    database_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    search_intent_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    search_database_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    semantic_embeddings_enabled: bool = True
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    embedding_cache_path: str = "backend/data/huggingface-cache"
    semantic_candidate_limit: int = Field(default=80, ge=1, le=500)
    semantic_result_limit: int = Field(default=60, ge=1, le=100)
    semantic_rrf_constant: int = Field(default=60, ge=1, le=1000)
    recommendation_weight_order_history: float = Field(default=0.25, ge=0, le=1)
    recommendation_weight_favorites: float = Field(default=0.20, ge=0, le=1)
    recommendation_weight_feedback: float = Field(default=0.20, ge=0, le=1)
    recommendation_weight_cuisine: float = Field(default=0.15, ge=0, le=1)
    recommendation_weight_semantic: float = Field(default=0.10, ge=0, le=1)
    recommendation_weight_price: float = Field(default=0.10, ge=0, le=1)
    recommendation_weight_context: float = Field(default=0.10, ge=0, le=1)
    recommendation_meal_breakfast_start: str = "05:00"
    recommendation_meal_lunch_start: str = "11:00"
    recommendation_meal_evening_snacks_start: str = "15:00"
    recommendation_meal_dinner_start: str = "19:00"
    recommendation_meal_late_night_start: str = "23:00"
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
    rate_limit_login_per_minute: int = Field(default=10, ge=1, le=1000)
    rate_limit_signup_per_minute: int = Field(default=60, ge=1, le=1000)
    rate_limit_eval_token_per_minute: int = Field(default=120, ge=1, le=1000)
    rate_limit_search_per_minute: int = Field(default=60, ge=1, le=5000)
    rate_limit_order_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_mcp_per_minute: int = Field(default=120, ge=1, le=10000)
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024, le=16_777_216)

    @model_validator(mode="after")
    def require_production_secrets(self):
        if self.environment.casefold() in {"production", "prod"}:
            if (
                not self.jwt_secret_key
                or len(self.jwt_secret_key) < 32
                or len(set(self.jwt_secret_key)) < 12
                or any(
                    marker in self.jwt_secret_key.casefold()
                    for marker in ("replace", "change-me", "placeholder", "example")
                )
            ):
                raise ValueError("JWT_SECRET_KEY must be configured with at least 32 characters in production")
            try:
                database_url = make_url(self.database_url)
            except Exception:
                raise ValueError("DATABASE_URL must be a valid PostgreSQL URL in production") from None
            if (
                not database_url.drivername.startswith("postgresql")
                or not database_url.host
                or database_url.host.casefold() in {"localhost", "127.0.0.1", "::1"}
                or not database_url.username
                or not database_url.password
                or len(database_url.password) < 16
                or any(
                    marker in database_url.password.casefold()
                    for marker in ("replace", "change-me", "placeholder", "example")
                )
            ):
                raise ValueError("DATABASE_URL must target an authenticated PostgreSQL server in production")
            if "*" in self.cors_allowed_origins:
                raise ValueError("CORS_ALLOWED_ORIGINS cannot contain a wildcard in production")
            if "*" in self.mcp_allowed_origins:
                raise ValueError("MCP_ALLOWED_ORIGINS cannot contain a wildcard in production")
            if self.cors_allowed_origins == "http://localhost:3000,http://127.0.0.1:3000":
                raise ValueError("CORS_ALLOWED_ORIGINS must be set explicitly in production")
            if self.mcp_allowed_hosts == "localhost,localhost:*,127.0.0.1,127.0.0.1:*,testserver":
                raise ValueError("MCP_ALLOWED_HOSTS must be set explicitly in production")
            if self.mcp_allowed_origins == "http://localhost:6274,http://127.0.0.1:6274":
                raise ValueError("MCP_ALLOWED_ORIGINS must be set explicitly in production")
            if any(
                "example.com" in value.casefold()
                for value in (
                    self.cors_allowed_origins,
                    self.mcp_allowed_hosts,
                    self.mcp_allowed_origins,
                )
            ):
                raise ValueError("Replace example host and origin values in production")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
