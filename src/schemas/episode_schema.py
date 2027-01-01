"""Schemas Pydantic v2 de validação de entrada para rotas de `Episode`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.constants import ProductionTrack
from src.schemas.script_schema import EmotionId, ReactionCutawaySchema, SfxId


class PostEpisodeSchema(BaseModel):
    """Contrato de entrada do `POST /episode` (cria episódio em `IDEA_FETCHED`)."""

    model_config = ConfigDict(extra="forbid")

    topic_key: str = Field(..., pattern=r"^[0-9a-f-]{36}$")
    locale: Literal["pt-BR", "en-US"]


class PostEpisodeReviewSchema(BaseModel):
    """Contrato de entrada do `POST /episode/{episode_key}/review` (HITL 1 e 2)."""

    model_config = ConfigDict(extra="forbid")

    stage: Literal["SCRIPT", "VIDEO"]
    decision: Literal["APPROVED", "REJECTED"]
    reviewer: str = Field(..., min_length=2, max_length=64)
    notes: str | None = Field(default=None, max_length=500)
    production_track: ProductionTrack | None = None


class PatchEpisodeSchema(BaseModel):
    """Contrato de entrada do `PATCH /episode/{episode_key}` (`REQUEUE` ou `SET_TRACK`)."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["REQUEUE", "SET_TRACK"]
    reason: str = Field(..., min_length=5, max_length=255)
    actor: str = Field(..., min_length=2, max_length=64)
    production_track: ProductionTrack | None = None

    @model_validator(mode="after")
    def validate_track_for_action(self) -> "PatchEpisodeSchema":
        """Exige `production_track` em `SET_TRACK` e proíbe em `REQUEUE`."""
        if self.action == "SET_TRACK" and self.production_track is None:
            raise ValueError("production_track is required when action is 'SET_TRACK'.")
        if self.action == "REQUEUE" and self.production_track is not None:
            raise ValueError("production_track is not allowed when action is 'REQUEUE'.")
        return self

class PatchEpisodeTurnSchema(BaseModel):
    """Contrato de entrada do `PATCH /episode/{episode_key}/turn/{turn_index}`."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, min_length=3, max_length=220)
    emotion: EmotionId | None = None
    tts_style: str | None = Field(default=None, min_length=3, max_length=120)
    interrupt_prev_ms: int | None = Field(default=None, ge=0, le=400)
    reaction_cutaway: ReactionCutawaySchema | None = None
    sfx: SfxId | None = None

    @model_validator(mode="after")
    def ensure_at_least_one_field_provided(self) -> "PatchEpisodeTurnSchema":
        """Exige pelo menos um campo enviado no corpo do PATCH (`minProperties: 1`)."""
        if not self.model_dump(exclude_unset=True):
            raise ValueError("At least one turn attribute must be provided for PATCH.")
        return self

class PostEpisodePart2Schema(BaseModel):
    """Contrato de entrada do `POST /episode/{episode_key}/part2`."""

    model_config = ConfigDict(extra="forbid")

    continuation_direction: str | None = Field(
        default=None,
        min_length=4,
        max_length=400,
    )
    location_mode: Literal["new_payoff", "same_location"] = "new_payoff"

    @field_validator("continuation_direction", mode="before")
    @classmethod
    def normalize_blank_direction(cls, value: object) -> object:
        """Converte string vazia ou só espaços em `None`."""
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value