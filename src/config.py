"""Configuração 12-Factor validada na inicialização da aplicação.

Segredos e parâmetros que variam entre ambientes (dev/VPS) vivem aqui via
variáveis de ambiente ou `.env`. Regras de produto (personas, locales e ordem
de fallback) vivem versionadas em `config/*.yaml`.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Contrato tipado das variáveis de ambiente obrigatórias do serviço."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(..., alias="DATABASE_URL")
    internal_token: str = Field(..., alias="INTERNAL_TOKEN")
    monthly_budget_cap_micros: int = Field(
        default=15_000_000,  # 1 USD = 1_000_000 micros (teto padrão: USD 15,00)
        ge=0,
        alias="MONTHLY_BUDGET_CAP_MICROS",
    )

    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")
    api_base_url: str = Field(default="http://127.0.0.1:8000", alias="API_BASE_URL")
    telegram_bot_token: str | None = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_chat_id: str | None = Field(
        default=None,
        alias="TELEGRAM_ALLOWED_CHAT_ID",
    )

    # YouTube Data API v3 (2 projetos GCP isolados: BR e US = 20k unid/dia)
    youtube_br_client_id: str | None = Field(default=None, alias="YOUTUBE_BR_CLIENT_ID")
    youtube_br_client_secret: str | None = Field(default=None, alias="YOUTUBE_BR_CLIENT_SECRET")
    youtube_br_refresh_token: str | None = Field(default=None, alias="YOUTUBE_BR_REFRESH_TOKEN")
    youtube_us_client_id: str | None = Field(default=None, alias="YOUTUBE_US_CLIENT_ID")
    youtube_us_client_secret: str | None = Field(default=None, alias="YOUTUBE_US_CLIENT_SECRET")
    youtube_us_refresh_token: str | None = Field(default=None, alias="YOUTUBE_US_REFRESH_TOKEN")
    youtube_default_privacy: str = Field(default="private", alias="YOUTUBE_DEFAULT_PRIVACY")

    # Instagram Graph API (Meta) — exige URL HTTPS pública do `.mp4` (ex.: Cloudflare R2)
    instagram_br_account_id: str | None = Field(default=None, alias="INSTAGRAM_BR_ACCOUNT_ID")
    instagram_br_access_token: str | None = Field(default=None, alias="INSTAGRAM_BR_ACCESS_TOKEN")
    instagram_us_account_id: str | None = Field(default=None, alias="INSTAGRAM_US_ACCOUNT_ID")
    instagram_us_access_token: str | None = Field(default=None, alias="INSTAGRAM_US_ACCESS_TOKEN")
    public_media_base_url: str | None = Field(default=None, alias="PUBLIC_MEDIA_BASE_URL")
    r2_account_id: str | None = Field(default=None, alias="R2_ACCOUNT_ID")
    r2_access_key_id: str | None = Field(default=None, alias="R2_ACCESS_KEY_ID")
    r2_secret_access_key: str | None = Field(default=None, alias="R2_SECRET_ACCESS_KEY")
    r2_bucket_name: str | None = Field(default=None, alias="R2_BUCKET_NAME")
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_service_role_key: str | None = Field(
        default=None,
        alias="SUPABASE_SERVICE_ROLE_KEY",
    )
    supabase_storage_bucket: str = Field(
        default="ase-media",
        alias="SUPABASE_STORAGE_BUCKET",
    )

    # Facebook Reels (Meta Graph API — usa o mesmo System User Token com pages_manage_posts)
    facebook_br_page_id: str | None = Field(default=None, alias="FACEBOOK_BR_PAGE_ID")
    facebook_br_access_token: str | None = Field(default=None, alias="FACEBOOK_BR_ACCESS_TOKEN")
    facebook_us_page_id: str | None = Field(default=None, alias="FACEBOOK_US_PAGE_ID")
    facebook_us_access_token: str | None = Field(default=None, alias="FACEBOOK_US_ACCESS_TOKEN")

    # TikTok Content Posting API (Inbox/Draft ou Direct Post após aprovação do app)
    tiktok_client_key: str | None = Field(default=None, alias="TIKTOK_CLIENT_KEY")
    tiktok_client_secret: str | None = Field(default=None, alias="TIKTOK_CLIENT_SECRET")
    tiktok_br_access_token: str | None = Field(default=None, alias="TIKTOK_BR_ACCESS_TOKEN")
    tiktok_br_refresh_token: str | None = Field(default=None, alias="TIKTOK_BR_REFRESH_TOKEN")
    tiktok_us_access_token: str | None = Field(default=None, alias="TIKTOK_US_ACCESS_TOKEN")
    tiktok_us_refresh_token: str | None = Field(default=None, alias="TIKTOK_US_REFRESH_TOKEN")
    tiktok_publish_mode: str = Field(default="draft", alias="TIKTOK_PUBLISH_MODE")

@lru_cache
def get_settings() -> Settings:
    """Retorna a instância única de `Settings` carregada do ambiente.

    O cache via `lru_cache` evita reler o `.env` a cada requisição e permite
    sobrescrever configurações de forma isolada nos testes (`pytest`).
    """
    return Settings()