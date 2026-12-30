"""Schema Pydantic v2 para importação manual/CSV de métricas (`POST /analytics/import`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PostAnalyticsImportSchema(BaseModel):
    """Contrato tipado para gravar snapshot de métricas de TikTok ou outra rede."""

    model_config = ConfigDict(extra="forbid")

    episode_key: str = Field(..., pattern=r"^[0-9a-f-]{36}$")
    platform: Literal["tiktok", "instagram", "facebook", "youtube"] = "tiktok"
    external_video_id: str = Field(default="manual", min_length=1, max_length=128)
    external_url: str | None = Field(default=None, max_length=500)
    views: int = Field(default=0, ge=0)
    reach: int = Field(default=0, ge=0)
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    shares: int = Field(default=0, ge=0)
    saves: int = Field(default=0, ge=0)
    avg_watch_seconds: float = Field(default=0.0, ge=0.0, le=3600.0)
    avg_view_pct: float | None = Field(default=None, ge=0.0, le=500.0)
    subs_gained: int = Field(default=0, ge=0)
    top_comments: list[str] = Field(default_factory=list, max_length=30)
    retention_curve: list[dict[str, float]] = Field(default_factory=list, max_length=120)


class PostAnalyticsBatchImportSchema(BaseModel):
    """Contrato para importação em lote de múltiplos vídeos a partir de CSV."""

    model_config = ConfigDict(extra="forbid")

    items: list[PostAnalyticsImportSchema] = Field(..., min_length=1, max_length=200)
