"""Runner PoC da Semana 3 (`AUDIO_READY -> RENDERED -> AWAITING_APPROVAL`).

Atua como Composition Root local conectando `RemotionVisualRenderer` ao
`RenderController` para gerar `storage/episodes/<episode_key>/final.mp4`.
"""

import json
import sys
from uuid import uuid4

from src.controllers.episode_controller import EpisodeController
from src.controllers.render_controller import RenderController
from src.database import Context, SessionLocal, request_context_var
from src.engines.remotion_renderer import RemotionVisualRenderer
from src.models.episode_status import EpisodeStatus


def resolve_audio_ready_episode_key(
    episode_controller: EpisodeController,
    explicit_episode_key: str | None,
) -> str:
    """Seleciona o episódio informado na CLI ou o mais recente em `AUDIO_READY`."""
    if explicit_episode_key:
        return explicit_episode_key

    episodes = episode_controller.list_paginated(
        locale=None,
        status_enumerator=EpisodeStatus.AUDIO_READY,
        limit=1,
        page=1,
    )
    if episodes:
        return str(episodes[0]["episode_key"])

    raise RuntimeError(
        "Nenhum episódio em AUDIO_READY encontrado. "
        "Rode `python -m src.workers.week2_audio_poc` primeiro."
    )

def run_week3_render_poc(
    explicit_episode_key: str | None = None,
    rerender: bool = False,
) -> None:
    """Renderiza o `.mp4` vertical 9:16 via Remotion e exibe o resumo JSON."""
    database_session = SessionLocal()
    context = Context(request_id=f"week3-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)

    try:
        episode_controller = EpisodeController()
        episode_key = resolve_audio_ready_episode_key(
            episode_controller=episode_controller,
            explicit_episode_key=explicit_episode_key,
        )
        remotion_renderer = RemotionVisualRenderer()
        render_controller = RenderController(visual_renderers=[remotion_renderer])
        result = render_controller.render_episode(episode_key, allow_rerender=rerender)

        summary = {
            "episode_key": episode_key,
            "locale": result["episode"]["locale"],
            "status": result["episode"]["status"],
            "renderer": result["renderer_name"],
            "resolution": result["resolution"],
            "duration_ms": result["duration_ms"],
            "video_path": result["video_path"],
            "total_cost_usd": result["episode"]["total_cost_usd"],
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


if __name__ == "__main__":
    cli_args = [arg for arg in sys.argv[1:] if arg != "--rerender"]
    rerender_flag = "--rerender" in sys.argv[1:]
    cli_episode_key = cli_args[0] if cli_args else None
    run_week3_render_poc(cli_episode_key, rerender=rerender_flag)