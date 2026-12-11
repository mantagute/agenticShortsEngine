"""Data Transfer Objects (DTOs) responsáveis por formatar respostas de `Topic`."""

from copy import deepcopy
from typing import Any

from src.models.topic import Topic


class TopicDTO:
    """Traduz instâncias SQLAlchemy de `Topic` em dicionários prontos para JSON.

    Nunca expõe a chave primária interna (`id`) nem retorna o model diretamente;
    qualquer novo campo na resposta pública da API nasce exclusivamente aqui.
    """

    @staticmethod
    def only_obj_key(topic: Topic) -> dict[str, str]:
        """Retorna apenas a chave externa UUID (usado em respostas HTTP 201)."""
        return {"topic_key": topic.topic_key}

    @staticmethod
    def obj_to_dict(topic: Topic) -> dict[str, Any]:
        """Converte um `Topic` completo em dicionário plano serializável."""
        return {
            "topic_key": topic.topic_key,
            "title": topic.title,
            "summary": topic.summary,
            "source_urls": deepcopy(topic.source_urls),
            "verified_facts": deepcopy(topic.verified_facts),
            "published_at": topic.published_at.isoformat(),
            "max_age_hours": topic.max_age_hours,
            "brand_safety_score": float(topic.brand_safety_score),
            "friction_score": float(topic.friction_score),
            "global_appeal": topic.global_appeal,
            "dedup_fingerprint": topic.dedup_fingerprint,
            "status": topic.status.enumerator,
            "created_at": topic.created_at.isoformat(),
            "updated_at": topic.updated_at.isoformat(),
        }

    @staticmethod
    def list_obj_to_list_dict(topics: list[Topic]) -> list[dict[str, Any]]:
        """Converte uma lista paginada de `Topic` em lista de dicionários planos."""
        return [TopicDTO.obj_to_dict(topic) for topic in topics]