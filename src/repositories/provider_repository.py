"""Repositório de persistência do circuit breaker (`provider_health`) e FinOps."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select

from src.database import Context
from src.models.provider import BudgetLedger, ProviderCapability, ProviderHealth


class ProviderRepository:
    """Executa consultas e gravações de saúde de provedores e livro-razão FinOps."""

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def get_capability_by_enumerator(self, capability_enumerator: str) -> ProviderCapability:
        """Busca uma linha da tabela enumeradora `provider_capability`."""
        statement = select(ProviderCapability).where(
            ProviderCapability.enumerator == capability_enumerator
        )
        return self.session.execute(statement).scalar_one()

    def get_or_create_health(
        self,
        provider_name: str,
        capability_enumerator: str,
    ) -> ProviderHealth:
        """Recupera ou cria o registro de saúde para `(provider_name, capability)`."""
        capability = self.get_capability_by_enumerator(capability_enumerator)
        statement = select(ProviderHealth).where(
            ProviderHealth.provider_name == provider_name,
            ProviderHealth.capability_id == capability.id,
        )
        health = self.session.execute(statement).scalar_one_or_none()
        if health is None:
            health = ProviderHealth(
                provider_name=provider_name,
                capability=capability,
                consecutive_failures=0,
                daily_calls=0,
            )
            self.session.add(health)
            self.session.flush()
        return health

    def record_success(
        self,
        provider_name: str,
        capability_enumerator: str,
    ) -> ProviderHealth:
        """Zera falhas consecutivas, limpa cooldown e incrementa chamadas do dia."""
        health = self.get_or_create_health(provider_name, capability_enumerator)
        health.consecutive_failures = 0
        health.cooldown_until = None
        health.last_error = None
        health.daily_calls += 1
        self.session.flush()
        return health

    def record_failure(
        self,
        provider_name: str,
        capability_enumerator: str,
        error_message: str,
        max_consecutive_failures: int,
        cooldown_minutes: int,
        force_cooldown: bool = False,
    ) -> ProviderHealth:
        """Registra erro de provedor e abre o circuit breaker se atingir o limite.

        Quando `force_cooldown=True` (ex.: HTTP 429 / cota esgotada), o disjuntor
        abre imediatamente sem esperar acumular `max_consecutive_failures`.
        """
        health = self.get_or_create_health(provider_name, capability_enumerator)
        health.consecutive_failures += 1
        health.last_error = error_message

        should_open_breaker = (
            force_cooldown or health.consecutive_failures >= max_consecutive_failures
        )
        if should_open_breaker:
            health.cooldown_until = datetime.now(UTC) + timedelta(minutes=cooldown_minutes)

        self.session.flush()
        return health

    def get_daily_spend_micros(self) -> int:
        """Retorna a soma de `cost_micros` acumulada no dia UTC atual."""
        day_start_utc = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        statement = select(func.coalesce(func.sum(BudgetLedger.cost_micros), 0)).where(
            BudgetLedger.created_at >= day_start_utc
        )
        return int(self.session.execute(statement).scalar_one())

    def get_monthly_spend_micros(self) -> int:
        """Retorna a soma de `cost_micros` acumulada no mês UTC atual."""
        month_start_utc = datetime.now(UTC).replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        statement = select(func.coalesce(func.sum(BudgetLedger.cost_micros), 0)).where(
            BudgetLedger.created_at >= month_start_utc
        )
        return int(self.session.execute(statement).scalar_one())

    def record_budget_usage(
        self,
        provider_name: str,
        capability_enumerator: str,
        units_consumed: int,
        unit_type: str,
        cost_micros: int,
        episode_id: int | None = None,
    ) -> BudgetLedger:
        """Insere um lançamento contábil de uso e custo no `budget_ledger`."""
        capability = self.get_capability_by_enumerator(capability_enumerator)
        entry = BudgetLedger(
            ledger_key=str(uuid4()),
            episode_id=episode_id,
            provider_name=provider_name,
            capability=capability,
            units_consumed=units_consumed,
            unit_type=unit_type,
            cost_micros=cost_micros,
        )
        self.session.add(entry)
        self.session.flush()
        return entry

    