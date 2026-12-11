"""Resource HTTP da entidade `Topic` (`/topic`, `/topic/{topic_key}`, `/topics`)."""

from typing import Annotated

from fastapi import Query, status
from fastapi.responses import JSONResponse

from src.controllers.topic_controller import TopicController
from src.schemas.topic_schema import PostTopicSchema


class TopicResource:
    """Porta de entrada HTTP para criação, consulta e listagem de pautas."""

    def on_post(self, payload: PostTopicSchema) -> JSONResponse:
        """Processa `POST /topic` e retorna HTTP 201 com `topic_key`."""
        controller = TopicController()
        topic_response = controller.create(payload)
        return JSONResponse(
            content=topic_response,
            status_code=status.HTTP_201_CREATED,
        )

    def on_get_by_key(self, topic_key: str) -> JSONResponse:
        """Processa `GET /topic/{topic_key}` e retorna HTTP 200 com o DTO completo."""
        controller = TopicController()
        topic_response = controller.get_by_key(topic_key)
        return JSONResponse(
            content=topic_response,
            status_code=status.HTTP_200_OK,
        )

    def on_get_list(
        self,
        status_filter: Annotated[str | None, Query(alias="status")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        page: Annotated[int, Query(ge=1)] = 1,
    ) -> JSONResponse:
        """Processa `GET /topics` com filtro opcional de status e paginação."""
        controller = TopicController()
        topics_response = controller.list_paginated(
            status_enumerator=status_filter,
            limit=limit,
            page=page,
        )
        return JSONResponse(
            content=topics_response,
            status_code=status.HTTP_200_OK,
        )