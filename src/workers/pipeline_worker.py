"""Worker autônomo 24/7 do Agentic Shorts Engine.

Executa ciclos completos e idempotentes abrindo uma sessão limpa por tick:
1. Curadoria diária conforme `config/settings.yaml` (`episodes_per_locale_day`).
2. Processamento do próximo episódio elegível via lease (`FOR UPDATE SKIP LOCKED`).
3. Cross-post multi-plataforma para episódios aprovados no Estágio 2 (`PUBLISHED`).
4. Higiene periódica de `storage/episodes/` após retenção configurada.
"""

import json
import random
import shutil
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.config import get_settings
from src.controllers.audio_factory import build_audio_providers
from src.controllers.audio_pipeline_controller import AudioPipelineController
from src.controllers.curator_controller import CuratorController
from src.controllers.llm_factory import build_llm_provider_chain
from src.controllers.metrics_controller import MetricsController
from src.controllers.metrics_factory import build_metrics_readers_by_locale
from src.controllers.pipeline_orchestrator import PipelineOrchestrator
from src.controllers.publish_controller import PublishController
from src.controllers.publish_factory import build_media_uploader, build_publishers_by_locale
from src.controllers.render_controller import RenderController
from src.controllers.veo_controller import VeoController
from src.controllers.writers_room import WritersRoomController
from src.database import Context, SessionLocal, request_context_var
from src.engines.remotion_renderer import RemotionVisualRenderer
from src.engines.veo_job_queue import (
    list_queued_veo_jobs,
    recover_interrupted_veo_jobs,
    update_veo_job,
)
from src.errors import ProviderCallError
from src.utils.config_loader import load_engine_settings
from src.utils.logger import get_logger

DEFAULT_FEEDS: list[tuple[str, str]] = [
    (
        "cnbc_business",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10001147",
    ),
    (
        "cnbc_finance",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
    ),
    ("theverge", "https://www.theverge.com/rss/index.xml"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("ars_technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("wired", "https://www.wired.com/feed/rss"),
    ("g1_economia", "https://g1.globo.com/rss/g1/economia/"),
]

BASE_POLL_SECONDS = 30.0
STORAGE_RETENTION_DAYS = 7

def process_pending_veo_jobs(database_session: Session) -> list[dict[str, object]]:
    """Processa jobs assíncronos de montagem Veo enfileirados em `storage/veo_jobs/`."""
    logger = get_logger(__name__)
    processed: list[dict[str, object]] = []
    for job in list_queued_veo_jobs():
        episode_key = str(job.get("episode_key", ""))
        if not episode_key:
            continue
        raw_clips = [Path(str(path_str)) for path_str in job.get("clip_paths", [])]
        options_raw = job.get("options")
        options = options_raw if isinstance(options_raw, dict) else {}
        part_raw = options.get("part_number")
        part_number: Literal[0, 1, 2] | None = (
            0
            if part_raw == 0
            else 1
            if part_raw == 1
            else 2
            if part_raw == 2
            else None
        )
        raw_shot_indices = options.get("shot_indices")
        shot_indices: list[int] | None = None
        if isinstance(raw_shot_indices, list) and all(
            isinstance(item, int) for item in raw_shot_indices
        ):
            shot_indices = list(raw_shot_indices)

        update_veo_job(episode_key, status="PROCESSING")
        logger.info("Starting Veo job for '%s' (%d clips)", episode_key, len(raw_clips))
        try:
            controller = VeoController()
            result = controller.assemble_episode_clips(
                episode_key=episode_key,
                clip_paths=raw_clips,
                bgm_mood=options.get("bgm_mood"),
                include_bgm=bool(options.get("include_bgm", True)),
                show_headline_card=bool(options.get("show_headline_card", True)),
                show_subtitles=bool(options.get("show_subtitles", True)),
                part_number=part_number,
                auto_trim_silence=bool(options.get("auto_trim_silence", True)),
                submit_for_approval=bool(options.get("submit_for_approval", True)),
                shot_indices=shot_indices,
            )
            update_veo_job(episode_key, status="DONE", result=result, error=None)
            logger.info("Completed Veo job for '%s'", episode_key)
            if raw_clips:
                upload_dir = raw_clips[0].parent
                if "veo_uploads" in upload_dir.parts:
                    shutil.rmtree(upload_dir, ignore_errors=True)
            processed.append({"episode_key": episode_key, "status": "DONE"})
        except Exception as exc:  # noqa: BLE001
            database_session.rollback()
            logger.warning("Veo job failed for '%s': %s", episode_key, exc)
            update_veo_job(episode_key, status="FAILED", error=str(exc))
            processed.append({"episode_key": episode_key, "status": "FAILED"})
    return processed


def run_single_cycle(enable_curation: bool = True) -> dict[str, object]:
    """Executa 1 ciclo completo do pipeline com sessão e contexto isolados."""
    settings = get_settings()
    engine_settings = load_engine_settings()
    database_session = SessionLocal()
    context = Context(request_id=f"worker-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)

    try:
        llm_chain = build_llm_provider_chain(context)
        tts_chain, asr_chain = build_audio_providers()
        privacy_raw = settings.youtube_default_privacy.lower()
        privacy: Literal["private", "unlisted", "public"] = (
            privacy_raw if privacy_raw in {"private", "unlisted", "public"} else "private"
        )

        orchestrator = PipelineOrchestrator(
            curator=CuratorController(llm_chain=llm_chain),
            writers_room=WritersRoomController(llm_chain=llm_chain),
            audio_pipeline=AudioPipelineController(
                tts_providers=tts_chain,
                asr_providers=asr_chain,
                inter_turn_delay_seconds=18.0,
            ),
            render_controller=RenderController(visual_renderers=[RemotionVisualRenderer()]),
            publish_controller=PublishController(
                publishers_by_locale=build_publishers_by_locale(settings),
                public_media_base_url=settings.public_media_base_url,
                default_privacy=privacy,
                media_uploader=build_media_uploader(settings),
            ),
            retry_backoff_seconds=120,
        )

        curated = None
        if enable_curation:
            curated = orchestrator.run_daily_curation_if_due(
                feeds=DEFAULT_FEEDS,
                episodes_per_locale_day=engine_settings.cadence.episodes_per_locale_day,
            )

        publications = orchestrator.process_pending_publications(
            respect_publish_windows=engine_settings.cadence.respect_publish_windows,
            jitter_minutes=engine_settings.cadence.publish_jitter_minutes,
        )
        veo_jobs = process_pending_veo_jobs(database_session)
        work_result = orchestrator.process_next_work_item()
        cleaned_keys = orchestrator.run_storage_cleanup(retention_days=STORAGE_RETENTION_DAYS)

        return {
            "curated_topic": curated["topic"]["topic_key"] if curated else None,
            "veo_jobs_processed": len(veo_jobs),
            "work_item": work_result,
            "publications_attempted": len(publications),
            "storage_cleaned": cleaned_keys,
        }
    finally:
        request_context_var.reset(reset_token)
        database_session.close()



def run_worker_forever(run_once: bool = False, skip_curation: bool = False) -> None:
    """Mantém o worker em loop contínuo com jitter (ou 1 rodada com `--once`)."""
    logger = get_logger(__name__)
    logger.info("Pipeline Worker started (run_once=%s)", run_once)
    if not run_once:
        recovered_veo_jobs = recover_interrupted_veo_jobs()
        if recovered_veo_jobs:
            logger.warning(
                "Recovered interrupted Veo jobs on startup: %s",
                json.dumps(recovered_veo_jobs),
            )

    metrics_tz = ZoneInfo("America/Sao_Paulo")
    last_metrics_date: date | None = None

    while True:
        try:
            cycle_summary = run_single_cycle(enable_curation=not skip_curation)
            now_brt = datetime.now(metrics_tz)
            if not run_once and now_brt.hour >= 8 and last_metrics_date != now_brt.date():
                metrics_summary = capture_metrics_now()
                last_metrics_date = now_brt.date()
                logger.info(
                    "Daily metrics captured: videos=%s audience=%s",
                    metrics_summary["video_snapshots_created"],
                    metrics_summary["audience_snapshots_created"],
                )
            if any(
                [
                    cycle_summary["curated_topic"],
                    cycle_summary["veo_jobs_processed"],
                    cycle_summary["work_item"],
                    cycle_summary["publications_attempted"],
                    cycle_summary["storage_cleaned"],
                ]
            ):
                logger.info("Worker cycle summary: %s", json.dumps(cycle_summary))
        except Exception as cycle_error:  # noqa: BLE001
            logger.warning("Pipeline worker cycle failed: %s", cycle_error)

        if run_once:
            return
        time.sleep(BASE_POLL_SECONDS + random.uniform(0.0, 10.0))


def resynthesize_episode(episode_key: str) -> None:
    """Atalho manual para ressintetizar áudio de um episódio específico (`--resynth`)."""
    database_session = SessionLocal()
    context = Context(request_id=f"resynth-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        tts_chain, asr_chain = build_audio_providers()
        pipeline = AudioPipelineController(
            tts_providers=tts_chain,
            asr_providers=asr_chain,
            inter_turn_delay_seconds=18.0,
        )
        result = pipeline.synthesize_episode(episode_key, allow_resynthesize=True)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def rerender_episode(episode_key: str) -> None:
    """Atalho manual para re-renderizar vídeo de um episódio específico (`--rerender`)."""
    database_session = SessionLocal()
    context = Context(request_id=f"rerender-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        controller = RenderController(visual_renderers=[RemotionVisualRenderer()])
        result = controller.render_episode(episode_key, allow_rerender=True)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()

def check_publishers() -> None:
    """Valida conectores de publicação ativos no `.env` (`--publish-check`)."""
    settings = get_settings()
    publishers_by_locale = build_publishers_by_locale(settings)
    report: dict[str, list[dict[str, object]]] = {}

    for locale, publishers in publishers_by_locale.items():
        locale_checks: list[dict[str, object]] = []
        for publisher in publishers:
            verify_fn = getattr(publisher, "verify_credentials", None)
            if callable(verify_fn):
                try:
                    details = verify_fn()
                    locale_checks.append(
                        {
                            "platform": publisher.platform,
                            "provider": publisher.provider_name,
                            "status": "ok",
                            "details": details,
                        }
                    )
                except ProviderCallError as auth_error:
                    locale_checks.append(
                        {
                            "platform": publisher.platform,
                            "provider": publisher.provider_name,
                            "status": "error",
                            "error": str(auth_error),
                        }
                    )
            else:
                locale_checks.append(
                    {
                        "platform": publisher.platform,
                        "provider": publisher.provider_name,
                        "status": "configured",
                    }
                )
        report[locale] = locale_checks

    print(json.dumps(report, indent=2, ensure_ascii=False))


def publish_single_episode(episode_key: str) -> None:
    """Atalho manual para publicar/re-tentar um episódio aprovado (`--publish`)."""
    settings = get_settings()
    privacy_raw = settings.youtube_default_privacy.lower()
    privacy: Literal["private", "unlisted", "public"] = (
        privacy_raw if privacy_raw in {"private", "unlisted", "public"} else "private"
    )

    database_session = SessionLocal()
    context = Context(request_id=f"publish-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        controller = PublishController(
            publishers_by_locale=build_publishers_by_locale(settings),
            public_media_base_url=settings.public_media_base_url,
            default_privacy=privacy,
            media_uploader=build_media_uploader(settings),
        )
        result = controller.publish_episode(episode_key)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def capture_metrics_now() -> dict[str, object]:
    """Atalho manual e agendado para coletar métricas multi-plataforma (`--metrics`)."""
    settings = get_settings()
    database_session = SessionLocal()
    context = Context(request_id=f"metrics-{uuid4().hex[:8]}", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        controller = MetricsController(
            platform_readers_by_locale=build_metrics_readers_by_locale(settings),
        )
        result = controller.capture_multi_platform_metrics()
        return result
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--resynth" in args:
        target_index = args.index("--resynth") + 1
        resynthesize_episode(args[target_index])
    elif "--rerender" in args:
        target_index = args.index("--rerender") + 1
        rerender_episode(args[target_index])
    elif "--publish-check" in args:
        check_publishers()
    elif "--publish" in args:
        target_index = args.index("--publish") + 1
        publish_single_episode(args[target_index])
    elif "--metrics" in args:
        print(json.dumps(capture_metrics_now(), indent=2, ensure_ascii=False))
    else:
        once_flag = "--once" in args
        no_curate_flag = "--no-curate" in args
        run_worker_forever(run_once=once_flag, skip_curation=no_curate_flag)