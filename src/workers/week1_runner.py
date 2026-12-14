"""Runner ponta a ponta da Semana 1 (RSS -> Curador -> Sala de Roteiro PT/EN)."""

import json
from uuid import uuid4

from src.controllers.curator_controller import CuratorController
from src.controllers.llm_factory import build_llm_provider_chain
from src.controllers.writers_room import WritersRoomController
from src.database import Context, SessionLocal, request_context_var

DEFAULT_FEEDS: list[tuple[str, str]] = [
    ("hackernews", "https://hnrss.org/frontpage"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("theverge", "https://www.theverge.com/rss/index.xml"),
]


def run_week1_pipeline() -> None:
    """Coleta notícias reais, curadora 1 pauta e roteiriza `pt-BR` + `en-US`."""
    database_session = SessionLocal()
    context = Context(request_id=f"week1-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)

    try:
        llm_chain = build_llm_provider_chain(context)
        curator = CuratorController(llm_chain=llm_chain)

        candidates = curator.collect_from_feeds(DEFAULT_FEEDS)
        curation_result = curator.curate_and_spawn_episodes(candidates)

        writers_room = WritersRoomController(llm_chain=llm_chain)
        scripts_output = []
        for ep_ref in curation_result["episodes"]:
            episode_dto = writers_room.generate_for_episode(ep_ref["episode_key"])
            scripts_output.append(
                {
                    "episode_key": episode_dto["episode_key"],
                    "locale": episode_dto["locale"],
                    "status": episode_dto["status"],
                    "model": episode_dto["llm_model_id"],
                    "cost_usd": episode_dto["total_cost_usd"],
                    "headline_card": episode_dto["headline_card"],
                    "turns": episode_dto["script_json"]["turns"],
                }
            )

        output_payload = {"topic": curation_result["topic"], "episodes": scripts_output}
        print(json.dumps(output_payload, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


if __name__ == "__main__":
    run_week1_pipeline()