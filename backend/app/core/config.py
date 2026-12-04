from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Threads Content Core API"
    app_version: str = "0.4.0"
    environment: str = "development"

    # Default to local SQLite for zero-config dev/testing; override with PostgreSQL 16 DSN in prod
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'threads_core.db').as_posix()}"
    redis_url: str = "redis://localhost:6379/0"

    # Default campaign context (PRD-v3 P0: 1 Brand x 1 Market)
    default_brand_id: str = "duet-us"
    default_market: str = "US"

    # Admission CL-1 URL reachability check
    admission_check_url_live: bool = False
    admission_url_timeout_seconds: float = 5.0

    # LLM Provider (DeepSeek / OpenAI-compatible)
    llm_provider: str = "mock"  # "mock" | "openai"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"

    rendered_assets_dir: str = str(BACKEND_ROOT / "rendered_assets")
    enable_playwright_renderer: bool = True

    # Threads Official API settings
    threads_test_handle: str = "hyperly_insta"
    threads_access_token: str = ""
    threads_publish_dry_run: bool = True

    # Background scheduler (due publish tasks, token refresh, daily followers, D1/D3/D7 insights)
    enable_background_scheduler: bool = True
    scheduler_interval_seconds: int = 30

    # Symmetric encryption secret for database credentials (accounts.oauth_access_token, meta_app_configs.threads_app_secret)
    app_encryption_key: str = "threads-core-local-dev-encryption-key-change-in-prod"

    # Case library lifecycle & retirement thresholds
    max_case_usage_count: int = 5
    active_case_capacity_limit: int = 100


settings = Settings()
