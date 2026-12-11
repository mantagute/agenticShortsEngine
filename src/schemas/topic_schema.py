"""Schemas Pydantic v2 de validação de entrada para rotas de `Topic`."""

from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

HttpUrlString = Annotated[str, Field(pattern=r"^https?://.+")]
VerifiedFactString = Annotated[str, Field(min_length=5, max_length=300)]

class PostTopicSchema(BaseModel):
    """Contrato de entrada do `POST /topic` (`TopicBrief` da RFC-0001).

    Valida exclusivamente formato, faixas e obrigatoriedade; regras de mundo
    (duplicidade no banco, janela de frescor real e score mínimo) vivem no
    `TopicController`.
    """

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=10, max_length=280)
    summary: str = Field(..., min_length=20, max_length=2000)
    source_urls: list[HttpUrlString] = Field(..., min_length=1, max_length=5)
    verified_facts: list[VerifiedFactString] = Field(..., min_length=1, max_length=8)
    published_at: AwareDatetime
    max_age_hours: int = Field(default=36, ge=1, le=72)
    brand_safety_score: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    friction_score: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    global_appeal: bool = True
    dedup_fingerprint: str = Field(..., pattern=r"^[a-f0-9]{64}$")