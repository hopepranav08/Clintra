"""All runtime configuration, read from environment variables (and `.env` in dev).

Every limit the app enforces lives here so it can be tuned per deployment without a
code change.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://clintra:clintra@localhost:5433/clintra"

    # --- AI provider -------------------------------------------------------------
    llm_provider: Literal["gemini", "fake"] = "fake"
    gemini_api_key: str = ""
    llm_model: str = "gemini-flash-latest"
    llm_fast_model: str = "gemini-flash-lite-latest"
    embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    # "", "minimal", "low", "medium" or "high"; empty sends no thinking config (older models).
    llm_thinking_level: str = ""

    # --- External data sources ---------------------------------------------------
    ncbi_api_key: str = ""
    ncbi_email: str = ""
    connectors_offline: bool = False  # serve recorded fixtures (tests/demo only)
    http_timeout_s: float = 8.0

    # --- Auth & web --------------------------------------------------------------
    jwt_secret: str = Field(default="", repr=False)
    app_origin: str = "http://localhost:5173"
    cookie_secure: bool = True
    trusted_proxy_hops: int = 0
    static_dir: str = str(__import__("pathlib").Path(__file__).parent / "static")
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    # --- Limits ------------------------------------------------------------------
    max_question_chars: int = 2000
    max_comment_chars: int = 2000
    max_name_chars: int = 100
    max_upload_mb: int = 10
    max_pdf_pages: int = 50
    max_import_mb: int = 2
    password_min: int = 10
    password_max: int = 128

    ip_requests_per_minute: int = 120
    signups_per_ip_per_day: int = 3
    logins_per_ip_per_15min: int = 10
    login_failures_per_account_per_15min: int = 5

    ai_per_user_daily: int = 20
    global_daily_ai_limit: int = 300
    admin_reserved_ai: int = 40
    trends_per_user_hourly: int = 30
    library_per_user_hourly: int = 60

    # --- Retrieval ---------------------------------------------------------------
    pubmed_retmax: int = 25
    trials_page_size: int = 10
    top_papers: int = 8
    top_trials: int = 4
    top_chunks: int = 4
    search_cache_hours: int = 24
    trends_years: int = 15

    @field_validator("jwt_secret")
    @classmethod
    def _secret_long_enough(cls, v: str) -> str:
        if v and len(v) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v

    def check_production_ready(self) -> None:
        """Refuse to boot a production instance with unsafe settings."""
        if self.app_env != "production":
            return
        problems = []
        if not self.jwt_secret:
            problems.append("JWT_SECRET is not set")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        if self.connectors_offline:
            problems.append("CONNECTORS_OFFLINE must be false")
        if self.llm_provider != "gemini" or not self.gemini_api_key:
            problems.append("LLM_PROVIDER=gemini with GEMINI_API_KEY is required")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
