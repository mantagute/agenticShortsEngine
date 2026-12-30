"""Resource HTTP de analytics multi-plataforma e análise de retenção."""

from typing import Annotated

from fastapi import File, Form, Query, UploadFile, status
from fastapi.responses import JSONResponse

from src.controllers.retention_analyzer import AnalyticsController
from src.schemas.analytics_schema import (
    PostAnalyticsBatchImportSchema,
    PostAnalyticsImportSchema,
)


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

    async def on_post_import_csv_preview(
        self,
        file: Annotated[UploadFile, File(...)],
        platform: Annotated[str, Form()] = "tiktok",
    ) -> JSONResponse:
        """Processa `POST /analytics/import/csv/preview` retornando linhas + auto-match."""
        raw_bytes = await file.read()
        raw_csv = raw_bytes.decode("utf-8", errors="replace")
        controller = AnalyticsController()
        preview = controller.preview_platform_csv(
            raw_csv=raw_csv,
            filename=file.filename or "upload.csv",
            platform=platform,
        )
        return JSONResponse(
            content=preview,
            status_code=status.HTTP_200_OK,
        )

    def on_post_import_batch(
        self,
        payload: PostAnalyticsBatchImportSchema,
    ) -> JSONResponse:
        """Processa `POST /analytics/import/batch` em uma única transação atômica."""
        controller = AnalyticsController()
        result = controller.import_platform_snapshots_batch(payload)
        return JSONResponse(
            content=result,
            status_code=status.HTTP_201_CREATED,
        )