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


@lru_cache
def get_settings() -> Settings:
    """Retorna a instância única de `Settings` carregada do ambiente.

    O cache via `lru_cache` evita reler o `.env` a cada requisição e permite
    sobrescrever configurações de forma isolada nos testes (`pytest`).
    """
    return Settings()