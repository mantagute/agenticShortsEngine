"""Controller com as regras de negócio da entidade `Topic`."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from src.controllers.base_controller import BaseController
from src.dtos.topic_dto import TopicDTO
from src.errors import (
    DuplicatedTopic,
    InvalidRequestSchema,
    TopicExpiredOrUnsafe,
    TopicNotFound,
)
from src.models.topic_status import TopicStatus
from src.repositories.topic_repository import TopicRepository
from src.schemas.topic_schema import PostTopicSchema

MINIMUM_BRAND_SAFETY_SCORE = Decimal("0.70")
VALID_TOPIC_STATUSES = {
    TopicStatus.FETCHED,
    TopicStatus.QUALIFIED,
    TopicStatus.DISCARDED,
    TopicStatus.EXPIRED,
}

class TopicController(BaseController):
    """Decide o que pode e o que não pode na gestão de pautas (`Topic`).

    Todas as validações de domínio acontecem antes de qualquer escrita no banco,
    e o `commit()` ocorre exclusivamente na última linha de cada fluxo de escrita.
    """

    def __init__(self) -> None:
        """Inicializa contexto, sessão, logger e `TopicRepository`."""
        super().__init__(__name__)
        self.topic_repository = TopicRepository(self.context)

    def create(self, topic_payload: PostTopicSchema) -> dict[str, str]:
        """Valida frescor, brand safety e unicidade antes de criar um `Topic`."""
        self.logger.info("Creating topic with fingerprint %s", topic_payload.dedup_fingerprint[:12])

        self._ensure_topic_is_fresh(topic_payload)
        self._ensure_topic_is_brand_safe(topic_payload)
        self._ensure_fingerprint_is_unique(topic_payload.dedup_fingerprint)

        topic = self.topic_repository.create(
            topic_data=topic_payload.model_dump(),
            status_enumerator=TopicStatus.QUALIFIED,
        )
        topic_response = TopicDTO.only_obj_key(topic)
        self.session.commit()
        return topic_response

    def get_by_key(self, topic_key: str) -> dict[str, Any]:
        """Retorna os detalhes de uma pauta ou levanta `TopicNotFound` (404)."""
        topic = self.topic_repository.get_by_key(topic_key)
        if topic is None:
            raise TopicNotFound(
                description=f"Topic '{topic_key}' was not found.",
                translation=f"A pauta '{topic_key}' não foi encontrada.",
            )
        return TopicDTO.obj_to_dict(topic)

    def list_paginated(
        self,
        status_enumerator: str | None,
        limit: int,
        page: int,
    ) -> list[dict[str, Any]]:
        """Lista pautas paginadas validando o filtro opcional de status."""
        if status_enumerator is not None and status_enumerator not in VALID_TOPIC_STATUSES:
            raise InvalidRequestSchema(
                description=f"Invalid topic status filter: '{status_enumerator}'.",
                translation=f"Filtro de status de pauta inválido: '{status_enumerator}'.",
            )

        topics = self.topic_repository.list_paginated(
            status_enumerator=status_enumerator,
            limit=limit,
            page=page,
        )
        return TopicDTO.list_obj_to_list_dict(topics)

    def _ensure_topic_is_fresh(self, topic_payload: PostTopicSchema) -> None:
        """Recusa pautas cuja publicação excedeu `max_age_hours` (HTTP 422)."""
        age_in_hours = (datetime.now(UTC) - topic_payload.published_at).total_seconds() / 3600
        if age_in_hours > topic_payload.max_age_hours:
            raise TopicExpiredOrUnsafe(
                description=(
                    f"Topic age ({age_in_hours:.1f}h) exceeds "
                    f"max_age_hours ({topic_payload.max_age_hours}h)."
                ),
                translation=(
                    f"A pauta tem {age_in_hours:.1f}h e excedeu o limite de "
                    f"{topic_payload.max_age_hours}h."
                ),
            )
    
    def _ensure_topic_is_brand_safe(self, topic_payload: PostTopicSchema) -> None:
        """Recusa pautas abaixo do limiar mínimo de brand safety (HTTP 422)."""
        if topic_payload.brand_safety_score < MINIMUM_BRAND_SAFETY_SCORE:
            raise TopicExpiredOrUnsafe(
                description=(
                    f"brand_safety_score ({topic_payload.brand_safety_score}) is below "
                    f"minimum threshold ({MINIMUM_BRAND_SAFETY_SCORE})."
                ),
                translation=(
                    f"O score de brand safety ({topic_payload.brand_safety_score}) está abaixo "
                    f"do mínimo exigido ({MINIMUM_BRAND_SAFETY_SCORE})."
                ),
            )

    def _ensure_fingerprint_is_unique(self, dedup_fingerprint: str) -> None:
        """Recusa pautas cujo hash de deduplicação já existe no banco (HTTP 409)."""
        existing_topic = self.topic_repository.get_by_fingerprint(dedup_fingerprint)
        if existing_topic is not None:
            raise DuplicatedTopic(
                description=f"Topic with fingerprint '{dedup_fingerprint}' already exists.",
                translation="Já existe uma pauta cadastrada com este mesmo fingerprint.",
            )