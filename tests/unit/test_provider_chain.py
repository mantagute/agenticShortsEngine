"""Testes do `LLMProviderChain`: fallback, circuit breaker 429 e trava USD 0."""

from uuid import uuid4

import pytest

from src.controllers.provider_chain import LLMProviderChain
from src.database import Context, SessionLocal
from src.errors import BudgetCapExceeded, ExternalProviderUnavailable, ProviderCallError
from src.ports import LLMResponse
from src.repositories.provider_repository import ProviderRepository
from src.utils.config_loader import CircuitBreakerConfig, FinOpsConfig


class FakeLLMProvider:
    """Implementação fake de `LLMProvider` para testar a cadeia sem chamadas reais."""

    def __init__(
        self,
        provider_name: str,
        should_fail: bool = False,
        is_rate_limit: bool = False,
    ) -> None:
        self.provider_name = provider_name
        self.model_id = "fake-model-v1"
        self.should_fail = should_fail
        self.is_rate_limit = is_rate_limit
        self.call_count = 0

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        self.call_count += 1
        if self.should_fail:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Simulated failure",
                status_code=429 if self.is_rate_limit else 503,
                is_rate_limit=self.is_rate_limit,
            )
        return LLMResponse(
            content='{"ok": true}',
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=100,
            output_tokens=50,
            cost_micros=0,
        )


def test_rate_limit_opens_circuit_breaker_and_falls_back_to_secondary() -> None:
    """HTTP 429 no primário abre cooldown e faz a chamada seguinte pular direto."""
    suffix = uuid4().hex[:8]
    primary = FakeLLMProvider(f"gemini_{suffix}", should_fail=True, is_rate_limit=True)
    secondary = FakeLLMProvider(f"groq_{suffix}", should_fail=False)

    database_session = SessionLocal()
    try:
        repository = ProviderRepository(Context(request_id="test-cb", db_session=database_session))
        chain = LLMProviderChain(
            providers=[primary, secondary],
            provider_repository=repository,
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=15,
            ),
        )

        first_response = chain.generate_json("sys", "user")
        assert first_response.provider_name == secondary.provider_name
        assert primary.call_count == 1
        assert secondary.call_count == 1

        # Segunda chamada deve pular o primario em cooldown sem nem invoca-lo.
        second_response = chain.generate_json("sys", "user")
        assert second_response.provider_name == secondary.provider_name
        assert primary.call_count == 1
        assert secondary.call_count == 2
    finally:
        database_session.rollback()
        database_session.close()


def test_zero_budget_cap_blocks_paid_call_before_calling_provider() -> None:
    """Com teto USD 0, qualquer chamada com custo > 0 falha com `ASE003001`."""
    provider = FakeLLMProvider(f"paid_{uuid4().hex[:8]}")

    database_session = SessionLocal()
    try:
        repository = ProviderRepository(Context(request_id="test-cap", db_session=database_session))
        chain = LLMProviderChain(
            providers=[provider],
            provider_repository=repository,
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=15,
            ),
        )

        with pytest.raises(BudgetCapExceeded):
            chain.generate_json("sys", "user", estimated_cost_micros=10)
        assert provider.call_count == 0
    finally:
        database_session.rollback()
        database_session.close()


def test_all_providers_failing_raises_external_provider_unavailable() -> None:
    """Se todos os provedores falharem, levanta `ExternalProviderUnavailable` (502)."""
    suffix = uuid4().hex[:8]
    first = FakeLLMProvider(f"p1_{suffix}", should_fail=True)
    second = FakeLLMProvider(f"p2_{suffix}", should_fail=True)

    database_session = SessionLocal()
    try:
        repository = ProviderRepository(Context(request_id="test-502", db_session=database_session))
        chain = LLMProviderChain(
            providers=[first, second],
            provider_repository=repository,
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=15,
            ),
        )

        with pytest.raises(ExternalProviderUnavailable):
            chain.generate_json("sys", "user")
    finally:
        database_session.rollback()
        database_session.close()