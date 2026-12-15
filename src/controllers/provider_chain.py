"""Orquestrador de Model Cascading, Circuit Breaker e disjuntor FinOps para LLMs."""

from datetime import UTC, datetime

from src.errors import BudgetCapExceeded, ExternalProviderUnavailable, ProviderCallError
from src.models.provider import ProviderCapability
from src.ports import LLMProvider, LLMResponse
from src.repositories.provider_repository import ProviderRepository
from src.utils.config_loader import CircuitBreakerConfig, FinOpsConfig
from src.utils.logger import get_logger

logger = get_logger(__name__)

class LLMProviderChain:
    """Executa chamadas LLM em cascata protegidas por circuit breaker e teto FinOps.

    Depende apenas do protocolo `LLMProvider` (`src/ports/`), nunca de conectores
    concretos, permitindo fallback transparente e testes unitários determinísticos.
    """

    def __init__(
        self,
        providers: list[LLMProvider],
        provider_repository: ProviderRepository,
        finops_config: FinOpsConfig,
        circuit_breaker_config: CircuitBreakerConfig,
    ) -> None:
        """Injeta provedores ordenados, repositório de saúde, FinOps e disjuntor."""
        self.providers = providers
        self.provider_repository = provider_repository
        self.finops_config = finops_config
        self.circuit_breaker_config = circuit_breaker_config

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        estimated_cost_micros: int = 0,
        episode_id: int | None = None,
    ) -> LLMResponse:
        """Tenta os provedores em ordem, pulando os que estiverem em cooldown."""
        self._ensure_within_budget(estimated_cost_micros)

        now_utc = datetime.now(UTC)
        errors_collected: list[str] = []

        for provider in self.providers:
            health = self.provider_repository.get_or_create_health(
                provider_name=provider.provider_name,
                capability_enumerator=ProviderCapability.LLM,
            )
            if health.cooldown_until is not None and health.cooldown_until > now_utc:
                logger.warning(
                    "Skipping LLM provider '%s' (cooldown until %s)",
                    provider.provider_name,
                    health.cooldown_until.isoformat(),
                )
                errors_collected.append(f"{provider.provider_name}: in cooldown")
                continue

            try:
                response = provider.generate_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                )
            except ProviderCallError as call_error:
                logger.warning("LLM provider '%s' failed: %s", provider.provider_name, call_error)
                self.provider_repository.record_failure(
                    provider_name=provider.provider_name,
                    capability_enumerator=ProviderCapability.LLM,
                    error_message=str(call_error),
                    max_consecutive_failures=self.circuit_breaker_config.max_consecutive_failures,
                    cooldown_minutes=self.circuit_breaker_config.cooldown_minutes,
                    force_cooldown=call_error.is_rate_limit,
                )
                errors_collected.append(str(call_error))
                continue

            self._ensure_within_budget(response.cost_micros)
            self.provider_repository.record_success(
                provider_name=provider.provider_name,
                capability_enumerator=ProviderCapability.LLM,
            )
            self.provider_repository.record_budget_usage(
                provider_name=response.provider_name,
                capability_enumerator=ProviderCapability.LLM,
                units_consumed=response.input_tokens + response.output_tokens,
                unit_type="tokens",
                cost_micros=response.cost_micros,
                episode_id=episode_id,
            )
            return response

        raise ExternalProviderUnavailable(
            description=f"All LLM providers failed: {'; '.join(errors_collected)}",
            translation="Todos os provedores de LLM falharam ou estão em cooldown.",
        )

    def _ensure_within_budget(self, additional_cost_micros: int) -> None:
        """Bloqueia a chamada se o gasto projetado ultrapassar o teto diário/mensal."""
        daily_spend = self.provider_repository.get_daily_spend_micros()
        monthly_spend = self.provider_repository.get_monthly_spend_micros()

        if daily_spend + additional_cost_micros > self.finops_config.daily_budget_cap_micros:
            raise BudgetCapExceeded(
                description="Daily FinOps budget cap would be exceeded.",
                translation="O teto diário de orçamento FinOps seria ultrapassado.",
            )
        if monthly_spend + additional_cost_micros > self.finops_config.monthly_budget_cap_micros:
            raise BudgetCapExceeded(
                description="Monthly FinOps budget cap would be exceeded.",
                translation="O teto mensal de orçamento FinOps seria ultrapassado.",
            )