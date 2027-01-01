"""Resource HTTP da entidade `Episode` e revisões HITL."""

from typing import Annotated

from fastapi import Query, status
from fastapi.responses import JSONResponse

from src.controllers.episode_controller import EpisodeController
from src.controllers.llm_factory import build_llm_provider_chain
from src.controllers.writers_room import WritersRoomController
from src.database import request_context_var
from src.schemas.episode_schema import (
    PatchEpisodeSchema,
    PatchEpisodeTurnSchema,
    PostEpisodePart2Schema,
    PostEpisodeReviewSchema,
    PostEpisodeSchema,
)


class EpisodeResource:
    """Porta de entrada HTTP para gestão de episódios e aprovações HITL."""

    def on_post(self, payload: PostEpisodeSchema) -> JSONResponse:
        """Processa `POST /episode` e retorna HTTP 201 com `episode_key`."""
        controller = EpisodeController()
        episode_response = controller.create(payload)
        return JSONResponse(
            content=episode_response,
            status_code=status.HTTP_201_CREATED,
        )

    def on_get_by_key(self, episode_key: str) -> JSONResponse:
        """Processa `GET /episode/{episode_key}` e retorna HTTP 200 completo."""
        controller = EpisodeController()
        episode_response = controller.get_by_key(episode_key)
        return JSONResponse(
            content=episode_response,
            status_code=status.HTTP_200_OK,
        )

    def on_get_list(
        self,
        locale: Annotated[str | None, Query()] = None,
        status_filter: Annotated[str | None, Query(alias="status")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        page: Annotated[int, Query(ge=1)] = 1,
    ) -> JSONResponse:
        """Processa `GET /episodes` com filtros opcionais de idioma e status."""
        controller = EpisodeController()
        episodes_response = controller.list_paginated(
            locale=locale,
            status_enumerator=status_filter,
            limit=limit,
            page=page,
        )
        return JSONResponse(
            content=episodes_response,
            status_code=status.HTTP_200_OK,
        )

    def on_post_review(
        self,
        episode_key: str,
        payload: PostEpisodeReviewSchema,
    ) -> JSONResponse:
        """Processa `POST /episode/{episode_key}/review` e retorna HTTP 201."""
        controller = EpisodeController()
        review_response = controller.register_review(episode_key, payload)
        return JSONResponse(
            content=review_response,
            status_code=status.HTTP_201_CREATED,
        )

    def on_patch(
        self,
        episode_key: str,
        payload: PatchEpisodeSchema,
    ) -> JSONResponse:
        """Processa `PATCH /episode/{episode_key}` (`REQUEUE` ou `SET_TRACK`)."""
        controller = EpisodeController()
        episode_response = controller.update_episode(episode_key, payload)
        return JSONResponse(
            content=episode_response,
            status_code=status.HTTP_200_OK,
        )

    def on_patch_turn(
        self,
        episode_key: str,
        turn_index: int,
        payload: PatchEpisodeTurnSchema,
    ) -> JSONResponse:
        """Processa `PATCH /episode/{episode_key}/turn/{turn_index}`."""
        controller = EpisodeController()
        turn_response = controller.update_turn(episode_key, turn_index, payload)
        return JSONResponse(
            content=turn_response,
            status_code=status.HTTP_200_OK,
        )

    def on_post_veo_shots(self, episode_key: str) -> JSONResponse:
        """Processa `POST /episode/{episode_key}/veo-shots` e compila prompts Veo 3."""
        context = request_context_var.get()
        llm_chain = build_llm_provider_chain(context)
        controller = WritersRoomController(llm_chain=llm_chain)
        episode_response = controller.generate_veo_shots_for_episode(episode_key)
        return JSONResponse(
            content=episode_response,
            status_code=status.HTTP_200_OK,
        )

    def on_post_part2(
        self,
        episode_key: str,
        payload: PostEpisodePart2Schema,
    ) -> JSONResponse:
        """Processa `POST /episode/{episode_key}/part2` criando e roteirizando Parte 2."""
        episode_controller = EpisodeController()
        created = episode_controller.create_part2(episode_key, payload)
        context = request_context_var.get()
        llm_chain = build_llm_provider_chain(context)
        writers_room = WritersRoomController(llm_chain=llm_chain)
        episode_response = writers_room.generate_for_episode(
            created["episode_key"],
            location_mode=payload.location_mode,
        )
        return JSONResponse(
            content=episode_response,
            status_code=status.HTTP_201_CREATED,
        )