"""Factory que monta o `LLMProviderChain` a partir de `.env` e `settings.yaml`."""

from src.config import Settings, get_settings
from src.connectors.llm_connectors import (
    GeminiLLMConnector,
    OpenAICompatibleLLMConnector,
)
from src.controllers.provider_chain import LLMProviderChain
from src.database import Context
from src.errors import ExternalProviderUnavailable
from src.ports import LLMProvider
from src.repositories.provider_repository import ProviderRepository
from src.utils.config_loader import EngineSettingsConfig, load_engine_settings

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

def build_llm_provider_chain(
    request_context: Context,
    settings: Settings | None = None,
    engine_config: EngineSettingsConfig | None = None,
) -> LLMProviderChain:
    """Instancia os connectors gratuitos disponíveis na ordem do `settings.yaml`."""
    env_settings = settings or get_settings()
    cfg = engine_config or load_engine_settings()
    providers: list[LLMProvider] = []

    for entry in cfg.llm_chain:
        if entry.provider == "gemini" and env_settings.gemini_api_key:
            providers.append(
                GeminiLLMConnector(
                    api_key=env_settings.gemini_api_key,
                    model_id=entry.model_id,
                )
            )
        elif entry.provider == "groq" and env_settings.groq_api_key:
            providers.append(
                OpenAICompatibleLLMConnector(
                    provider_name="groq",
                    base_url=GROQ_BASE_URL,
                    api_key=env_settings.groq_api_key,
                    model_id=entry.model_id,
                )
            )
        elif entry.provider == "openrouter" and env_settings.openrouter_api_key:
            providers.append(
                OpenAICompatibleLLMConnector(
                    provider_name="openrouter",
                    base_url=OPENROUTER_BASE_URL,
                    api_key=env_settings.openrouter_api_key,
                    model_id=entry.model_id,
                )
            )

    if not providers:
        raise ExternalProviderUnavailable(
            description=(
                "No LLM API key configured. Set GEMINI_API_KEY, GROQ_API_KEY "
                "or OPENROUTER_API_KEY in .env."
            ),
            translation=(
                "Nenhuma chave de LLM configurada. Defina GEMINI_API_KEY, "
                "GROQ_API_KEY ou OPENROUTER_API_KEY no .env."
            ),
        )

    return LLMProviderChain(
        providers=providers,
        provider_repository=ProviderRepository(request_context),
        finops_config=cfg.finops,
        circuit_breaker_config=cfg.circuit_breaker,
    )