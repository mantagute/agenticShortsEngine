"""Resource HTTP de analytics multi-plataforma e análise de retenção."""

from typing import Annotated

from fastapi import Query, status
from fastapi.responses import JSONResponse

from src.controllers.retention_analyzer import AnalyticsController
from src.schemas.analytics_schema import PostAnalyticsImportSchema


class AnalyticsResource:
    """Porta de entrada HTTP para visão geral e diagnóstico de episódios."""

    def on_get_overview(
        self,
        locale: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> JSONResponse:
        """Processa `GET /analytics/overview` com filtro opcional de idioma."""
        controller = AnalyticsController()
        payload = controller.get_overview(locale=locale, limit=limit)
        return JSONResponse(
            content=payload,
            status_code=status.HTTP_200_OK,
        )

    def on_get_episode(self, episode_key: str) -> JSONResponse:
        """Processa `GET /analytics/episode/{episode_key}` com curva por turno."""
        controller = AnalyticsController()
        payload = controller.get_episode_analytics(episode_key)
        return JSONResponse(
            content=payload,
            status_code=status.HTTP_200_OK,
        )

    def on_post_import(self, payload: PostAnalyticsImportSchema) -> JSONResponse:
        """Processa `POST /analytics/import` para métricas manuais/CSV (ex.: TikTok)."""
        controller = AnalyticsController()
        saved = controller.import_platform_snapshot(payload)
        return JSONResponse(
            content=saved,
            status_code=status.HTTP_201_CREATED,
        )