"""Contrato abstrato (`Protocol`) para provedores de LLM do projeto.

Aplica Inversão de Dependência (Arquitetura Hexagonal): controllers, agentes e
o `ProviderChain` dependem apenas destas abstrações, permanecendo isolados de
SDKs e formatos proprietários de cada fornecedor de LLM.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMResponse:
    """Objeto de valor imutável normalizando a resposta de qualquer `LLMProvider`.

    Carrega contagem de tokens e custo em micro-dólares (`cost_micros`) para
    alimentar o `budget_ledger` de forma uniforme entre provedores distintos.
    """

    content: str
    provider_name: str
    model_id: str
    input_tokens: int
    output_tokens: int
    cost_micros: int

class LLMProvider(Protocol):
    """Interface que todo conector de LLM (Gemini, Groq, OpenRouter) deve cumprir."""

    provider_name: str
    model_id: str

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        """Executa geração solicitando saída JSON estruturada com timeout rígido."""
        ...