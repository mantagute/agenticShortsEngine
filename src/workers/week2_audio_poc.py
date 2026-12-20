"""Runner PoC da Semana 2 (`SCRIPTED -> SCRIPT_APPROVED -> AUDIO_READY`).

Atua como Composition Root local: monta a cascata gratuita de TTS (fallback
por episódio inteiro) e a cascata de ASR (fallback por turno), aprova um
episódio `SCRIPTED` caso ainda não esteja aprovado e sintetiza `master.wav`
+ `subtitles.ass` em `storage/episodes/<episode_key>/`.
"""

import json
import sys
from uuid import uuid4

from src.config import get_settings
from src.connectors.asr_connector import GroqWhisperASRConnector
from src.connectors.tts_connector import GeminiTTSConnector
from src.controllers.audio_pipeline_controller import AudioPipelineController
from src.controllers.episode_controller import EpisodeController
from src.database import Context, SessionLocal, request_context_var
from src.engines.alignment_engine import ProportionalASREngine
from src.models.episode import EpisodeReview
from src.models.episode_status import EpisodeStatus, ReviewStage
from src.ports.asr_port import ASRProvider
from src.ports.tts_port import TTSProvider
from src.schemas.episode_schema import PostEpisodeReviewSchema

FREE_GEMINI_TTS_CASCADE: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
)


def build_audio_providers() -> tuple[list[TTSProvider], list[ASRProvider]]:
    """Monta as cadeias de fallback gratuitas de TTS e ASR a partir do `.env`."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY precisa estar configurada no .env.")

    tts_chain: list[TTSProvider] = [
        GeminiTTSConnector(api_key=settings.gemini_api_key, model_id=model_id)
        for model_id in FREE_GEMINI_TTS_CASCADE
    ]

    asr_chain: list[ASRProvider] = []
    if settings.groq_api_key:
        asr_chain.append(GroqWhisperASRConnector(api_key=settings.groq_api_key))
    asr_chain.append(ProportionalASREngine())

    return tts_chain, asr_chain


def resolve_target_episode_key(
    episode_controller: EpisodeController,
    explicit_episode_key: str | None,
) -> str:
    """Seleciona o episódio informado via CLI ou o `pt-BR` mais recente pronto."""
    if explicit_episode_key:
        return explicit_episode_key

    for candidate_status in (EpisodeStatus.SCRIPTED, EpisodeStatus.SCRIPT_APPROVED):
        episodes = episode_controller.list_paginated(
            locale="pt-BR",
            status_enumerator=candidate_status,
            limit=1,
            page=1,
        )
        if episodes:
            return str(episodes[0]["episode_key"])

    raise RuntimeError(
        "Nenhum episódio pt-BR em SCRIPTED ou SCRIPT_APPROVED encontrado. "
        "Rode `python -m src.workers.week1_runner` primeiro."
    )


def run_week2_audio_poc(
    explicit_episode_key: str | None = None,
    resynth: bool = False,
) -> None:
    """Aprova o roteiro (se necessário) e executa o pipeline completo de áudio."""
    database_session = SessionLocal()
    context = Context(request_id=f"week2-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)

    try:
        episode_controller = EpisodeController()
        episode_key = resolve_target_episode_key(episode_controller, explicit_episode_key)
        episode_before = episode_controller.get_by_key(episode_key)

        if episode_before["status"] == EpisodeStatus.SCRIPTED:
            episode_controller.register_review(
                episode_key=episode_key,
                review_payload=PostEpisodeReviewSchema(
                    stage=ReviewStage.SCRIPT,
                    decision=EpisodeReview.APPROVED,
                    reviewer="joao_poc",
                    notes="Aprovado localmente para PoC de áudio pré-mix (Semana 2).",
                ),
            )

        tts_chain, asr_chain = build_audio_providers()
        audio_pipeline = AudioPipelineController(
            tts_providers=tts_chain,
            asr_providers=asr_chain,
            inter_turn_delay_seconds=18.0,
        )
        synthesis_result = audio_pipeline.synthesize_episode(
            episode_key,
            allow_resynthesize=resynth,
        )

        summary = {
            "episode_key": episode_key,
            "locale": synthesis_result["episode"]["locale"],
            "status": synthesis_result["episode"]["status"],
            "tts_provider": synthesis_result["episode"]["tts_provider"],
            "master_duration_ms": synthesis_result["master_duration_ms"],
            "master_wav_path": synthesis_result["master_wav_path"],
            "subtitles_ass_path": synthesis_result["subtitles_ass_path"],
            "asr_chain_configured": [provider.provider_name for provider in asr_chain],
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


if __name__ == "__main__":
    cli_args = [arg for arg in sys.argv[1:] if arg != "--resynth"]
    resynth_flag = "--resynth" in sys.argv[1:]
    cli_episode_key = cli_args[0] if cli_args else None
    run_week2_audio_poc(cli_episode_key, resynth=resynth_flag)