"""Repositório responsável pela persistência e consultas da entidade `Topic`."""

from typing import Any
from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.topic import Topic
from src.models.topic_status import TopicStatus


class TopicRepository:
    """Porta única de acesso ao banco para pautas (`topic`) e seus status.

    Não decide regras de frescor, duplicidade ou brand safety; apenas busca,
    gera o UUID externo (`topic_key`) e adiciona registros à sessão ativa.
    """

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto da requisição."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def get_status_by_enumerator(self, status_enumerator: str) -> TopicStatus:
        """Busca uma linha da tabela enumeradora `topic_status` pelo nome."""
        statement = select(TopicStatus).where(TopicStatus.enumerator == status_enumerator)
        topic_status = self.session.execute(statement).scalar_one()
        return topic_status

    def create(self, topic_data: dict[str, Any], status_enumerator: str) -> Topic:
        """Instancia um novo `Topic` com `topic_key` UUIDv4 e o registra na sessão.

        Executa `flush()` para materializar `id` e timestamps dentro da transação
        sem efetuar `commit()`, preservando o controle transacional no controller.
        """
        topic_status = self.get_status_by_enumerator(status_enumerator)
        topic = Topic(
            topic_key=str(uuid4()),
            title=topic_data["title"],
            summary=topic_data["summary"],
            source_urls=topic_data["source_urls"],
            verified_facts=topic_data["verified_facts"],
            published_at=topic_data["published_at"],
            max_age_hours=topic_data["max_age_hours"],
            brand_safety_score=topic_data["brand_safety_score"],
            friction_score=topic_data["friction_score"],
            global_appeal=topic_data["global_appeal"],
            dedup_fingerprint=topic_data["dedup_fingerprint"],
            status=topic_status,
        )
        self.session.add(topic)
        self.session.flush()
        return topic

    def get_by_key(self, topic_key: str) -> Topic | None:
        """Busca uma pauta pela chave externa UUID (`topic_key`)."""
        statement = select(Topic).where(Topic.topic_key == topic_key)
        return self.session.execute(statement).scalar_one_or_none()

    def get_by_fingerprint(self, dedup_fingerprint: str) -> Topic | None:
        """Busca uma pauta pelo hash SHA-256 de deduplicação."""
        statement = select(Topic).where(Topic.dedup_fingerprint == dedup_fingerprint)
        return self.session.execute(statement).scalar_one_or_none()
    
    def list_paginated(
        self,
        status_enumerator: str | None,
        limit: int,
        page: int,
    ) -> list[Topic]:
        """Lista pautas ordenadas da mais recente para a mais antiga com paginação."""
        statement = select(Topic)
        if status_enumerator is not None:
            statement = statement.join(Topic.status).where(
                TopicStatus.enumerator == status_enumerator
            )

        offset = (page - 1) * limit
        statement = statement.order_by(Topic.created_at.desc()).offset(offset).limit(limit)
        return list(self.session.execute(statement).scalars().all())