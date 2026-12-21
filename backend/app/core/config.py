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
    openai_api_key: str | None = None
    genie_model: str = "gpt-4.1-mini"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
