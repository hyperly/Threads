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
    # Asset object storage & signed public URLs (local | s3)
    asset_storage_backend: str = "local"  # "local" | "s3"
    public_api_base_url: str = ""  # e.g. "https://api.example.com" for Threads IMAGE fetchable URLs
    s3_endpoint_url: str = ""  # Cloudflare R2 / S3 / MinIO endpoint
    s3_bucket_name: str = ""
    s3_region: str = "auto"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_public_base_url: str = ""  # Optional custom CDN domain for presigned/public asset URLs
    asset_signed_url_ttl_seconds: int = 900
    # Optional Redis distributed coordination (rate limits, circuit breakers, leader lock)
    redis_enabled: bool = False

    # Threads Official API settings
    threads_test_handle: str = "hyperly_insta"
    threads_access_token: str = ""
    threads_publish_dry_run: bool = True

    # Background scheduler (due publish tasks, token refresh, daily followers, D1/D3/D7 insights)
    enable_background_scheduler: bool = True
    scheduler_interval_seconds: int = 30

    # Symmetric encryption secret for database credentials (accounts.oauth_access_token, meta_app_configs.threads_app_secret)
    app_encryption_key: str = "threads-core-local-dev-encryption-key-change-in-prod"

    # Security & deployment settings
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    frontend_base_url: str = "http://localhost:3000"
    api_auth_enabled: bool = False
    api_admin_username: str = "admin"
    api_admin_password: str = ""
    api_session_secret: str = ""
    api_session_ttl_seconds: int = 86400 * 7
    rate_limit_enabled: bool = True
    csrf_protection_enabled: bool = False

    # Case library lifecycle & retirement thresholds
    max_case_usage_count: int = 5
    active_case_capacity_limit: int = 100
    seed_case_library_sheet_url: str = ""  # Optional external sheet URL (never hardcoded in code)

    # Commercial Stripe billing settings
    stripe_api_base: str = "https://api.stripe.com/v1"
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_checkout_success_url: str = "http://localhost:3000/settings/billing?checkout=success"
    stripe_checkout_cancel_url: str = "http://localhost:3000/settings/billing?checkout=canceled"
    stripe_portal_return_url: str = "http://localhost:3000/settings/billing"
    stripe_price_pro_monthly: str = ""
    stripe_price_pro_yearly: str = ""
    stripe_price_business_monthly: str = ""
    stripe_price_business_yearly: str = ""
    stripe_price_enterprise_monthly: str = ""
    stripe_price_enterprise_yearly: str = ""

    # Transactional email delivery (none | smtp | resend)
    email_provider: str = "none"
    email_from_address: str = "noreply@threads-core.local"
    email_from_name: str = "Threads Content Core"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    resend_api_key: str = ""
    resend_api_base: str = "https://api.resend.com"

    # Platform Operations Console & Observability (§2.12, §2.13)
    platform_admin_secret: str = ""  # X-Platform-Admin-Key for /api/v1/platform/*
    platform_admin_allowed_ips: str = ""  # Optional comma-separated IP allowlist
    structured_json_logs: bool = False

    def get_cors_origins(self) -> list[str]:
        origins = [o.strip() for o in (self.cors_allowed_origins or "").split(",") if o.strip()]
        return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


DEFAULT_DEV_ENCRYPTION_KEY = "threads-core-local-dev-encryption-key-change-in-prod"


def validate_production_security(cfg: Settings | None = None) -> None:
    """Fail fast in non-dev/test environments if weak/default encryption or auth secrets are configured."""
    target = cfg or settings
    env = (target.environment or "").strip().lower()
    if env in {"development", "dev", "test", "testing", "local"}:
        return

    key = (target.app_encryption_key or "").strip()
    if not key or key == DEFAULT_DEV_ENCRYPTION_KEY or len(key) < 32:
        raise RuntimeError(
            "Security startup guard: APP_ENCRYPTION_KEY must be set to a strong secret (>= 32 chars) in non-development environments."
        )

    if target.api_auth_enabled:
        if len((target.api_admin_password or "").strip()) < 12:
            raise RuntimeError(
                "Security startup guard: API_ADMIN_PASSWORD must be at least 12 characters when API_AUTH_ENABLED=true in production."
            )


settings = Settings()
