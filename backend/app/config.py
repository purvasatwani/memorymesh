"""Environment-driven configuration. No secrets are hardcoded; set them via env vars / .env."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-insecure-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"          # development | production | test
    database_url: str = "sqlite:///./memorymesh.db"
    jwt_secret: str = _DEV_SECRET
    jwt_expire_minutes: int = 720
    cors_origins: str = "http://localhost:5173,http://localhost:8000"
    max_upload_mb: int = 5
    rate_limit_public: str = "30/minute"
    demo_enabled: bool = True
    serve_frontend: bool = True               # serve built SPA from backend (single-service deploy)
    auto_create_tables: bool = True           # dev/test convenience; production uses Alembic
    # Optional LLM provider. The engine works fully without it.
    llm_provider: str = "none"                # none | anthropic
    anthropic_api_key: str | None = None
    llm_model: str = "claude-sonnet-4-6"
    embedding_backend: str = "hashing"        # hashing | sentence-transformers (if installed)

    @property
    def db_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_production(self) -> None:
        if self.environment == "production" and self.jwt_secret == _DEV_SECRET:
            raise RuntimeError("JWT_SECRET must be set to a strong random value in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
