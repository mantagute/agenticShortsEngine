"""Ponto de partida da Control Plane API (FastAPI).

Monta a aplicação conectando tradutores de erro, middlewares na ordem exata
de casca de cebola e todas as rotas REST expostas pelo serviço.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.errors import register_exception_handlers
from src.middlewares import (
    register_internal_token_middleware,
    register_request_context_middleware,
    register_request_logger_middleware,
    register_session_manager_middleware,
)
from src.resources.analytics import AnalyticsResource
from src.resources.episode import EpisodeResource
from src.resources.health import HealthResource
from src.resources.studio_auth import StudioAuthResource
from src.resources.topic import TopicResource
from src.resources.veo import VeoResource


def create_app() -> FastAPI:
    """Constrói e configura a instância principal da aplicação FastAPI."""
    application = FastAPI(
        title="Agentic Shorts Engine API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    register_exception_handlers(application)

    # Ordem LIFO da Starlette/FastAPI: o ultimo registrado e o mais externo.
    # Execucao na entrada: context -> logger -> internal_token -> session_manager.
    register_session_manager_middleware(application)
    register_internal_token_middleware(application)
    register_request_logger_middleware(application)
    register_request_context_middleware(application)

    health_resource = HealthResource()
    application.add_api_route(
        "/health",
        health_resource.on_get,
        methods=["GET"],
    )

    topic_resource = TopicResource()
    application.add_api_route(
        "/topic",
        topic_resource.on_post,
        methods=["POST"],
    )
    application.add_api_route(
        "/topic/{topic_key}",
        topic_resource.on_get_by_key,
        methods=["GET"],
    )
    application.add_api_route(
        "/topics",
        topic_resource.on_get_list,
        methods=["GET"],
    )

    episode_resource = EpisodeResource()
    application.add_api_route(
        "/episode",
        episode_resource.on_post,
        methods=["POST"],
    )
    application.add_api_route(
        "/episode/{episode_key}",
        episode_resource.on_get_by_key,
        methods=["GET"],
    )
    application.add_api_route(
        "/episodes",
        episode_resource.on_get_list,
        methods=["GET"],
    )
    application.add_api_route(
        "/episode/{episode_key}/review",
        episode_resource.on_post_review,
        methods=["POST"],
    )
    application.add_api_route(
        "/episode/{episode_key}",
        episode_resource.on_patch,
        methods=["PATCH"],
    )
    application.add_api_route(
        "/episode/{episode_key}/turn/{turn_index}",
        episode_resource.on_patch_turn,
        methods=["PATCH"],
    )
    application.add_api_route(
        "/episode/{episode_key}/veo-shots",
        episode_resource.on_post_veo_shots,
        methods=["POST"],
    )
    application.add_api_route(
        "/episode/{episode_key}/part2",
        episode_resource.on_post_part2,
        methods=["POST"],
    )
    veo_resource = VeoResource()
    application.add_api_route(
        "/veo/episode/{episode_key}/slots",
        veo_resource.on_get_slots,
        methods=["GET"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/slots/{shot_index}",
        veo_resource.on_put_slot,
        methods=["PUT"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/slots/{shot_index}",
        veo_resource.on_delete_slot,
        methods=["DELETE"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/slots/{shot_index}/file",
        veo_resource.on_get_slot_file,
        methods=["GET"],
    )
    application.add_api_route(
        "/veo/character-sheets/{persona_id}",
        veo_resource.on_get_character_sheet,
        methods=["GET"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/assemble",
        veo_resource.on_post_assemble,
        methods=["POST"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/status",
        veo_resource.on_get_status,
        methods=["GET"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/retry",
        veo_resource.on_post_retry,
        methods=["POST"],
    )
    application.add_api_route(
        "/veo/episode/{episode_key}/preview",
        veo_resource.on_get_preview,
        methods=["GET"],
    )
    analytics_resource = AnalyticsResource()
    application.add_api_route(
        "/analytics/overview",
        analytics_resource.on_get_overview,
        methods=["GET"],
    )
    application.add_api_route(
        "/analytics/episode/{episode_key}",
        analytics_resource.on_get_episode,
        methods=["GET"],
    )
    application.add_api_route(
        "/analytics/import",
        analytics_resource.on_post_import,
        methods=["POST"],
    )
    application.add_api_route(
        "/analytics/import/csv/preview",
        analytics_resource.on_post_import_csv_preview,
        methods=["POST"],
    )
    application.add_api_route(
        "/analytics/import/batch",
        analytics_resource.on_post_import_batch,
        methods=["POST"],
    )
    studio_auth_resource = StudioAuthResource()
    application.add_api_route(
        "/studio/auth/login",
        studio_auth_resource.on_post_login,
        methods=["POST"],
    )
    application.add_api_route(
        "/studio/auth/logout",
        studio_auth_resource.on_post_logout,
        methods=["POST"],
    )
    application.add_api_route(
        "/studio/auth/me",
        studio_auth_resource.on_get_me,
        methods=["GET"],
    )

    studio_dist = Path("studio/dist")
    if (studio_dist / "index.html").is_file():
        application.mount(
            "/studio",
            StaticFiles(directory=studio_dist, html=True),
            name="studio",
        )

    return application


app = create_app()