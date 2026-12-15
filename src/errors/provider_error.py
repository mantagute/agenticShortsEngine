"""Exceções de orçamento FinOps (`ASE003xxx`) e falhas de provedores (`ASE004xxx`)."""

from fastapi import status

from src.errors.base_error import ASEError


class BudgetCapExceeded(ASEError):
    """Disparado quando uma chamada ultrapassaria o teto diário ou mensal FinOps."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    title = "Budget Cap Exceeded"
    description = "Operation blocked because daily or monthly FinOps budget cap was reached."
    translation = "Operação bloqueada porque o teto diário ou mensal de orçamento foi atingido."
    code = "ASE003001"

class ExternalProviderUnavailable(ASEError):
    """Disparado quando todos os provedores do `ProviderChain` falharam ou estão em cooldown."""

    status_code = status.HTTP_502_BAD_GATEWAY
    title = "External Provider Unavailable"
    description = "All configured external providers failed or are currently in cooldown."
    translation = "Todos os provedores externos configurados falharam ou estão em cooldown."
    code = "ASE004001"

class ProviderCallError(Exception):
    """Erro interno levantado por um connector externo para o `ProviderChain` tratar.

    Carrega `status_code` e `is_rate_limit` para que o disjuntor decida se abre
    cooldown imediatamente (HTTP 429) ou após falhas consecutivas.
    """
    def __init__(
        self,
        provider_name: str,
        message: str,
        status_code: int | None = None,
        is_rate_limit: bool = False,
    ) -> None:
        """Armazena provedor de origem, HTTP status e flag de rate-limit."""
        self.provider_name = provider_name
        self.status_code = status_code
        self.is_rate_limit = is_rate_limit
        super().__init__(f"[{provider_name}] {message}")