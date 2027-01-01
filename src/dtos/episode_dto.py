"""Data Transfer Objects (DTOs) responsáveis por formatar respostas de `Episode`."""

from copy import deepcopy
from typing import Any

from src.models.episode import Episode, EpisodeReview
from src.models.publication import EpisodePublication

MICROS_PER_USD = 1_000_000

class EpisodeDTO:
    """Traduz models de `Episode` e `EpisodeReview` em dicionários prontos para JSON.

    Nunca expõe chaves numéricas internas (`id`, `topic_id`); converte
    `total_cost_micros` para `total_cost_usd` exclusivamente nesta fronteira.
    """

    @staticmethod
    def only_obj_key(episode: Episode) -> dict[str, str]:
        """Retorna apenas a chave externa UUID (usado em respostas HTTP 201)."""
        return {"episode_key": episode.episode_key}

    @staticmethod
    def obj_to_simplified_dict(episode: Episode) -> dict[str, Any]:
        """Converte um episódio para o formato resumido usado em listagens."""
        parent_ep = getattr(episode, "parent_episode", None)
        children = getattr(episode, "child_episodes", None) or []
        child_ep = children[0] if children else None
        return {
            "episode_key": episode.episode_key,
            "topic_key": episode.topic.topic_key,
            "locale": episode.locale,
            "part_number": getattr(episode, "part_number", 1),
            "parent_episode_key": (
                parent_ep.episode_key if parent_ep is not None else None
            ),
            "child_episode_key": (
                child_ep.episode_key if child_ep is not None else None
            ),
            "continuation_direction": getattr(
                episode,
                "continuation_direction",
                None,
            ),
            "status": episode.status.enumerator,
            "headline_card": episode.headline_card,
            "prompt_version": episode.prompt_version,
            "visual_renderer": episode.visual_renderer,
            "last_error": episode.last_error,
            "attempts": episode.attempts,
            "max_attempts": episode.max_attempts,
            "youtube_video_id": episode.youtube_video_id,
            "total_cost_usd": round(episode.total_cost_micros / MICROS_PER_USD, 6),
            "created_at": episode.created_at.isoformat(),
            "updated_at": episode.updated_at.isoformat(),
        }

    @staticmethod
    def obj_to_dict(episode: Episode) -> dict[str, Any]:
        """Converte um episódio completo com roteiro, trilha de eventos e revisões."""
        episode_dict = EpisodeDTO.obj_to_simplified_dict(episode)
        episode_dict["bgm_mood"] = episode.bgm_mood
        episode_dict["script_json"] = deepcopy(episode.script_json)
        episode_dict["llm_model_id"] = episode.llm_model_id
        episode_dict["tts_provider"] = episode.tts_provider
        episode_dict["render_path"] = episode.render_path
        episode_dict["status_events"] = [
            {
                "from_status": event.from_status.enumerator if event.from_status else None,
                "to_status": event.to_status.enumerator,
                "reason": event.reason,
                "actor": event.actor,
                "created_at": event.created_at.isoformat(),
            }
            for event in episode.status_events
        ]
        episode_dict["reviews"] = [
            EpisodeDTO.review_to_dict(review) for review in episode.reviews
        ]
        episode_dict["publications"] = [
            EpisodeDTO.publication_to_dict(publication)
            for publication in episode.publications
        ]
        return episode_dict

    @staticmethod
    def list_obj_to_list_dict(episodes: list[Episode]) -> list[dict[str, Any]]:
        """Converte uma lista paginada de episódios no formato resumido."""
        return [EpisodeDTO.obj_to_simplified_dict(episode) for episode in episodes]

    @staticmethod
    def review_to_dict(review: EpisodeReview) -> dict[str, Any]:
        """Converte uma decisão HITL (`EpisodeReview`) em dicionário plano."""
        return {
            "review_key": review.review_key,
            "stage": review.stage.enumerator,
            "decision": review.decision,
            "reviewer": review.reviewer,
            "notes": review.notes,
            "created_at": review.created_at.isoformat(),
        }

    @staticmethod
    def publication_to_dict(publication: EpisodePublication) -> dict[str, Any]:
        """Converte um registro de publicação multi-plataforma em dicionário plano."""
        return {
            "publication_key": publication.publication_key,
            "platform": publication.platform,
            "status": publication.status,
            "external_video_id": publication.external_video_id,
            "external_url": publication.external_url,
            "last_error": publication.last_error,
            "published_at": (
                publication.published_at.isoformat() if publication.published_at else None
            ),
        }