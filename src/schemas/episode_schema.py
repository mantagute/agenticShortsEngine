"""Schemas Pydantic v2 de validação de entrada para rotas de `Episode`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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

class PatchEpisodeSchema(BaseModel):
    """Contrato de entrada do `PATCH /episode/{episode_key}` (retomada de `FAILED`)."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["REQUEUE"]
    reason: str = Field(..., min_length=5, max_length=255)
    actor: str = Field(..., min_length=2, max_length=64)