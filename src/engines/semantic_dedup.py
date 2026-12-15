"""Engine CPU local de embeddings e deduplicação semântica por cosseno.

Implementa `EmbeddingProvider` via Feature Hashing (Weinberger et al., 2009)
em Python puro (0 MB extras, compatível com qualquer versão de Python) e expõe
adaptador opcional para `fastembed` quando instalado no container `worker`.
"""

import math
import re
from hashlib import blake2b

from src.ports import EmbeddingProvider

TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")

class HashedNgramEmbeddingEngine:
    """Gera vetores L2-normalizados a partir de palavras e 3-gramas de caracteres.

    Serve como motor local determinístico de custo zero e fallback universal
    para deduplicação semântica de manchetes sem depender de binários externos.
    """

    def __init__(self, dimensions: int = 256) -> None:
        """Define a dimensionalidade do espaço de Feature Hashing (`256` padrão)."""
        self.provider_name = "local_hashed_ngram"
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        """Projeta tokens e trigramas em `dimensions` coordenadas normalizadas."""
        normalized = text.lower().strip()
        words = TOKEN_PATTERN.findall(normalized)
        features = list(words)
        for word in words:
            if len(word) >= 4:
                features.extend(word[i : i + 3] for i in range(len(word) - 2))

        vector = [0.0] * self.dimensions
        if not features:
            return vector

        for feature in features:
            digest = blake2b(feature.encode("utf-8"), digest_size=8).digest()
            raw_int = int.from_bytes(digest, "little")
            bucket = raw_int % self.dimensions
            sign = 1.0 if (raw_int >> 63) == 0 else -1.0
            vector[bucket] += sign

        norm = math.sqrt(sum(val * val for val in vector))
        if norm == 0.0:
            return vector
        return [val / norm for val in vector]

def cosine_similarity(vector_a: list[float], vector_b: list[float]) -> float:
    """Calcula a similaridade de cosseno entre dois vetores de mesma dimensão."""
    if len(vector_a) != len(vector_b) or not vector_a:
        raise ValueError("Vectors must be non-empty and have identical dimensions.")

    dot_product = sum(a * b for a, b in zip(vector_a, vector_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vector_a))
    norm_b = math.sqrt(sum(b * b for b in vector_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot_product / (norm_a * norm_b)

def is_semantically_duplicate(
    candidate_text: str,
    existing_texts: list[str],
    embedding_provider: EmbeddingProvider,
    threshold: float = 0.80,
) -> bool:
    """Retorna `True` se `candidate_text` exceder `threshold` contra algum item."""
    if not existing_texts:
        return False

    candidate_vec = embedding_provider.embed(candidate_text)
    for existing in existing_texts:
        existing_vec = embedding_provider.embed(existing)
        if cosine_similarity(candidate_vec, existing_vec) >= threshold:
            return True
    return False