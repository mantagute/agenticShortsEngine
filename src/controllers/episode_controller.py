"""Controller com a máquina de estados e regras de negócio de `Episode`."""

from copy import deepcopy
from typing import Any

from pydantic import ValidationError

from src.constants import (
    PRODUCTION_TRACK_VEO_MANUAL,
    VEO_RENDERER_LABEL,
)
from src.controllers.base_controller import BaseController
from src.dtos.episode_dto import EpisodeDTO
from src.engines.veo_prompt_compiler import (
    compile_location_plate_prompt,
    compile_veo_shots,
)
from src.errors import (
    DuplicatedEpisodeLocale,
    EpisodeNotFound,
    InvalidEpisodeTransition,
    InvalidRequestSchema,
    ScriptBudgetViolated,
    TopicNotFound,
    TurnNotFound,
)
from src.models.episode import Episode, EpisodeReview
from src.models.episode_status import EpisodeStatus, ReviewStage
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository
from src.repositories.turn_asset_repository import TurnAssetRepository
from src.schemas.episode_schema import (
    PatchEpisodeSchema,
    PatchEpisodeTurnSchema,
    PostEpisodePart2Schema,
    PostEpisodeReviewSchema,
    PostEpisodeSchema,
)
from src.schemas.script_schema import EpisodeScriptSchema
from src.utils.config_loader import load_engine_settings

VALID_LOCALES = {"pt-BR", "en-US"}
VALID_EPISODE_STATUSES = {
    EpisodeStatus.IDEA_FETCHED,
    EpisodeStatus.SCRIPTED,
    EpisodeStatus.SCRIPT_APPROVED,
    EpisodeStatus.AUDIO_READY,
    EpisodeStatus.VISUALS_READY,
    EpisodeStatus.RENDERED,
    EpisodeStatus.AWAITING_APPROVAL,
    EpisodeStatus.PUBLISHED,
    EpisodeStatus.REJECTED,
    EpisodeStatus.FAILED,
}
FINAL_EPISODE_STATUSES = {EpisodeStatus.PUBLISHED, EpisodeStatus.REJECTED}
POST_SCRIPT_MEDIA_STATUSES = {
    EpisodeStatus.AUDIO_READY,
    EpisodeStatus.VISUALS_READY,
    EpisodeStatus.RENDERED,
    EpisodeStatus.AWAITING_APPROVAL,
}

# Tabela declarativa de transicoes permitidas por revisao HITL:
# (estado_atual, estagio_review, decisao) -> estado_destino
REVIEW_TRANSITIONS: dict[tuple[str, str, str], str] = {
    (EpisodeStatus.SCRIPTED, ReviewStage.SCRIPT, EpisodeReview.APPROVED): (
        EpisodeStatus.SCRIPT_APPROVED
    ),
    (EpisodeStatus.SCRIPTED, ReviewStage.SCRIPT, EpisodeReview.REJECTED): (
        EpisodeStatus.REJECTED
    ),
    (EpisodeStatus.AWAITING_APPROVAL, ReviewStage.VIDEO, EpisodeReview.APPROVED): (
        EpisodeStatus.PUBLISHED
    ),
    (EpisodeStatus.AWAITING_APPROVAL, ReviewStage.VIDEO, EpisodeReview.REJECTED): (
        EpisodeStatus.REJECTED
    ),
}

class EpisodeController(BaseController):
    """Orquestra criação, consulta, revisões HITL e retomada de episódios.

    Controla todas as transições permitidas da máquina de estados da RFC-0001
    e bloqueia qualquer mutação sobre estados finais (`PUBLISHED`, `REJECTED`).
    """

    def __init__(self) -> None:
        """Inicializa sessão, logger e repositórios de `Topic` e `Episode`."""
        super().__init__(__name__)
        self.topic_repository = TopicRepository(self.context)
        self.episode_repository = EpisodeRepository(self.context)
        self.turn_asset_repository = TurnAssetRepository(self.context)

    def create(self, episode_payload: PostEpisodeSchema) -> dict[str, str]:
        """Cria um episódio em `IDEA_FETCHED` para um `Topic` qualificado."""
        topic = self.topic_repository.get_by_key(episode_payload.topic_key)
        if topic is None:
            raise TopicNotFound(
                description=f"Topic '{episode_payload.topic_key}' was not found.",
                translation=f"A pauta '{episode_payload.topic_key}' não foi encontrada.",
            )

        if topic.status.enumerator != TopicStatus.QUALIFIED:
            raise InvalidEpisodeTransition(
                description=(
                    f"Topic '{topic.topic_key}' is in status '{topic.status.enumerator}' "
                    "and cannot generate episodes."
                ),
                translation=(
                    f"A pauta '{topic.topic_key}' está em '{topic.status.enumerator}' "
                    "e não pode gerar episódios."
                ),
            )

        existing_episode = self.episode_repository.get_by_topic_and_locale(
            topic_id=topic.id,
            locale=episode_payload.locale,
        )
        if existing_episode is not None:
            raise DuplicatedEpisodeLocale(
                description=(
                    f"Episode already exists for topic '{topic.topic_key}' "
                    f"and locale '{episode_payload.locale}'."
                ),
                translation=(
                    f"Já existe episódio para a pauta '{topic.topic_key}' "
                    f"no idioma '{episode_payload.locale}'."
                ),
            )

        episode = self.episode_repository.create(
            topic_id=topic.id,
            locale=episode_payload.locale,
            actor="api",
        )
        episode_response = EpisodeDTO.only_obj_key(episode)
        self.session.commit()
        return episode_response

    def create_part2(
        self,
        parent_episode_key: str,
        part2_payload: PostEpisodePart2Schema,
    ) -> dict[str, str]:
        """Cria um episódio Parte 2 em `IDEA_FETCHED` vinculado a uma Parte 1."""
        parent = self._get_episode_or_raise(parent_episode_key)

        if parent.part_number != 1:
            raise InvalidEpisodeTransition(
                description=(
                    f"Episode '{parent_episode_key}' is Part {parent.part_number}; "
                    "only Part 1 episodes can spawn a Part 2 continuation."
                ),
                translation=(
                    "Apenas episódios Parte 1 podem gerar uma continuação Parte 2."
                ),
            )

        if parent.script_json is None:
            raise InvalidEpisodeTransition(
                description=(
                    f"Parent episode '{parent_episode_key}' has no script_json yet."
                ),
                translation=(
                    "O episódio Parte 1 ainda não possui roteiro gerado para continuar."
                ),
            )

        existing_child = self.episode_repository.get_child_part2(parent.id)
        existing_slot = self.episode_repository.get_by_topic_and_locale(
            topic_id=parent.topic_id,
            locale=parent.locale,
            part_number=2,
        )
        if existing_child is not None or existing_slot is not None:
            raise DuplicatedEpisodeLocale(
                description=(
                    f"A Part 2 continuation already exists for episode "
                    f"'{parent_episode_key}'."
                ),
                translation=(
                    f"Já existe uma Parte 2 cadastrada para o episódio "
                    f"'{parent_episode_key}'."
                ),
            )

        child = self.episode_repository.create(
            topic_id=parent.topic_id,
            locale=parent.locale,
            actor="studio_part2",
            reason=f"Part 2 spawned from episode {parent.episode_key}",
            part_number=2,
            parent_episode_id=parent.id,
            continuation_direction=part2_payload.continuation_direction,
        )
        episode_response = EpisodeDTO.only_obj_key(child)
        self.session.commit()
        return episode_response

    def get_by_key(self, episode_key: str) -> dict[str, Any]:
        """Retorna o DTO completo de um episódio ou levanta `EpisodeNotFound`."""
        episode = self._get_episode_or_raise(episode_key)
        return EpisodeDTO.obj_to_dict(episode)

    def list_paginated(
        self,
        locale: str | None,
        status_enumerator: str | None,
        limit: int,
        page: int,
    ) -> list[dict[str, Any]]:
        """Lista episódios paginados validando filtros opcionais de idioma e status."""
        if locale is not None and locale not in VALID_LOCALES:
            raise InvalidRequestSchema(
                description=f"Invalid locale filter: '{locale}'.",
                translation=f"Filtro de idioma inválido: '{locale}'.",
            )
        if status_enumerator is not None and status_enumerator not in VALID_EPISODE_STATUSES:
            raise InvalidRequestSchema(
                description=f"Invalid episode status filter: '{status_enumerator}'.",
                translation=f"Filtro de status de episódio inválido: '{status_enumerator}'.",
            )

        episodes = self.episode_repository.list_paginated(
            locale=locale,
            status_enumerator=status_enumerator,
            limit=limit,
            page=page,
        )
        return EpisodeDTO.list_obj_to_list_dict(episodes)

    def register_review(
        self,
        episode_key: str,
        review_payload: PostEpisodeReviewSchema,
    ) -> dict[str, Any]:
        """Registra decisão HITL (`SCRIPT` ou `VIDEO`) e transiciona o episódio."""
        episode = self._get_episode_or_raise(episode_key)
        current_status = episode.status.enumerator

        if current_status in FINAL_EPISODE_STATUSES:
            raise InvalidEpisodeTransition(
                description=(
                    f"Episode '{episode_key}' is in final status '{current_status}' "
                    "and cannot be modified."
                ),
                translation=(
                    f"O episódio '{episode_key}' está em estado final ({current_status}) "
                    "e não pode ser alterado."
                ),
            )

        transition_key = (current_status, review_payload.stage, review_payload.decision)
        target_status = REVIEW_TRANSITIONS.get(transition_key)
        if target_status is None:
            raise InvalidEpisodeTransition(
                description=(
                    f"Review stage '{review_payload.stage}' with decision "
                    f"'{review_payload.decision}' is not allowed in status '{current_status}'."
                ),
                translation=(
                    f"Revisão de '{review_payload.stage}' ({review_payload.decision}) "
                    f"não é permitida no estado '{current_status}'."
                ),
            )

        review = self.episode_repository.create_review(
            episode=episode,
            stage_enumerator=review_payload.stage,
            decision=review_payload.decision,
            reviewer=review_payload.reviewer,
            notes=review_payload.notes,
        )
        transition_reason = (
            review_payload.notes
            or f"HITL {review_payload.stage} review: {review_payload.decision}"
        )
        if (
            review_payload.stage == ReviewStage.SCRIPT
            and review_payload.decision == EpisodeReview.APPROVED
        ):
            resolved_track = (
                review_payload.production_track
                or load_engine_settings().visual.default_track
            )
            episode.visual_renderer = resolved_track
            if review_payload.notes is None:
                transition_reason = (
                    f"HITL SCRIPT review: APPROVED (track={resolved_track})"
                )
        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=target_status,
            reason=transition_reason,
            actor=review_payload.reviewer,
        )
        review_response = EpisodeDTO.review_to_dict(review)
        self.session.commit()
        return review_response

    def update_episode(
        self,
        episode_key: str,
        patch_payload: PatchEpisodeSchema,
    ) -> dict[str, Any]:
        """Despacha operações `PATCH /episode/{episode_key}` (`REQUEUE` ou `SET_TRACK`)."""
        if patch_payload.action == "SET_TRACK":
            return self.set_production_track(episode_key, patch_payload)
        return self.requeue_failed(episode_key, patch_payload)

    def set_production_track(
        self,
        episode_key: str,
        patch_payload: PatchEpisodeSchema,
    ) -> dict[str, Any]:
        """Alterna a trilha visual (`veo_manual` / `remotion_2d`) sem perder o roteiro."""
        episode = self._get_episode_or_raise(episode_key)
        current_status = episode.status.enumerator

        if current_status in FINAL_EPISODE_STATUSES:
            raise InvalidEpisodeTransition(
                description=(
                    f"Episode '{episode_key}' is in final status '{current_status}' "
                    "and cannot switch production track."
                ),
                translation=(
                    f"O episódio '{episode_key}' está em estado final ({current_status}) "
                    "e não pode trocar de trilha."
                ),
            )

        episode.visual_renderer = patch_payload.production_track
        episode.lease_until = None
        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=current_status,
            reason=(
                f"Track switched to {patch_payload.production_track}: "
                f"{patch_payload.reason}"
            ),
            actor=patch_payload.actor,
        )
        episode_response = EpisodeDTO.obj_to_dict(episode)
        self.session.commit()
        return episode_response

    def requeue_failed(
        self,
        episode_key: str,
        patch_payload: PatchEpisodeSchema,
    ) -> dict[str, Any]:
        """Re-enfileira um episódio `FAILED` para retomada idempotente."""
        episode = self._get_episode_or_raise(episode_key)
        current_status = episode.status.enumerator

        if current_status != EpisodeStatus.FAILED:
            raise InvalidEpisodeTransition(
                description=(
                    f"Only FAILED episodes can be requeued; current status is '{current_status}'."
                ),
                translation=(
                    f"Apenas episódios em FAILED podem ser re-enfileirados; "
                    f"estado atual é '{current_status}'."
                ),
            )

        resume_status = (
            EpisodeStatus.IDEA_FETCHED
            if episode.script_json is None
            else EpisodeStatus.SCRIPT_APPROVED
        )
        episode.attempts = 0
        episode.lease_until = None
        episode.last_error = None

        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=resume_status,
            reason=patch_payload.reason,
            actor=patch_payload.actor,
        )
        episode_response = EpisodeDTO.obj_to_dict(episode)
        self.session.commit()
        return episode_response

    def update_turn(
        self,
        episode_key: str,
        turn_index: int,
        turn_payload: PatchEpisodeTurnSchema,
    ) -> dict[str, Any]:
        """Edita 1 turno revalidando o orçamento de palavras e invalidando só o hash dele."""
        episode = self._get_episode_or_raise(episode_key)
        current_status = episode.status.enumerator

        if current_status in FINAL_EPISODE_STATUSES:
            raise InvalidEpisodeTransition(
                description=f"Episode '{episode_key}' is in final status '{current_status}'.",
                translation=f"O episódio '{episode_key}' está em estado final ({current_status}).",
            )
        if episode.script_json is None:
            raise InvalidEpisodeTransition(
                description=f"Episode '{episode_key}' does not have a generated script yet.",
                translation=f"O episódio '{episode_key}' ainda não possui roteiro gerado.",
            )

        updated_script_dict = deepcopy(episode.script_json)
        turns_list = updated_script_dict.get("turns", [])
        if turn_index < 0 or turn_index >= len(turns_list):
            raise TurnNotFound(
                description=f"Turn index {turn_index} does not exist in episode '{episode_key}'.",
                translation=f"O turno {turn_index} não existe no episódio '{episode_key}'.",
            )

        changes = turn_payload.model_dump(exclude_unset=True)
        turns_list[turn_index].update(changes)

        try:
            validated_script = EpisodeScriptSchema.model_validate(updated_script_dict)
        except ValidationError as validation_error:
            raise ScriptBudgetViolated(
                description=f"Edited turn violates script constraints: {validation_error}",
                translation="A edição do turno viola os limites de palavras ou ritmo do roteiro.",
            ) from validation_error

        validated_script.veo_location_prompt = compile_location_plate_prompt(
            validated_script,
            episode.locale,
        )
        validated_script.veo_shots = compile_veo_shots(
            validated_script,
            episode.locale,
        )

        updated_turn = validated_script.turns[turn_index]
        episode.script_json = validated_script.model_dump()
        turn_asset = self.turn_asset_repository.sync_turn_metadata(
            episode_id=episode.id,
            turn_index=turn_index,
            speaker=updated_turn.speaker,
            emotion=updated_turn.emotion,
            text=updated_turn.text,
        )

        if current_status in POST_SCRIPT_MEDIA_STATUSES:
            if episode.visual_renderer == VEO_RENDERER_LABEL:
                episode.visual_renderer = PRODUCTION_TRACK_VEO_MANUAL
            self.episode_repository.update_status(
                episode=episode,
                new_status_enumerator=EpisodeStatus.SCRIPT_APPROVED,
                reason=f"Turn {turn_index} edited; re-queued for selective synthesis",
                actor="api_turn_editor",
            )

        response_payload = {
            "episode_key": episode.episode_key,
            "episode_status": episode.status.enumerator,
            "turn": updated_turn.model_dump(),
            "content_hash": turn_asset.content_hash,
        }
        self.session.commit()
        return response_payload

    def _get_episode_or_raise(self, episode_key: str) -> Episode:
        """Busca o episódio por `episode_key` ou levanta `EpisodeNotFound` (404)."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        return episode