"""Contrato abstrato (`Protocol`) para geração de embeddings semânticos."""

from typing import Protocol


class EmbeddingProvider(Protocol):
    """Interface para provedores de embedding usados na deduplicação de pautas."""

    provider_name: str

    def embed(self, text: str) -> list[float]:
        """Converte um texto em vetor numérico para cálculo de similaridade cosseno."""
        ...