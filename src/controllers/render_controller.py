"""Controller de orquestração visual (`AUDIO_READY -> RENDERED -> AWAITING_APPROVAL`).

Reconstrói a timeline determinística a partir de `episode_turn_asset`, executa
a cadeia de `VisualRenderer` com fallback por episódio inteiro e circuit breaker
persistido (`ProviderCapability.VISUAL`) e grava o caminho final do `.mp4`.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.controllers.base_controller import BaseController
from src.dtos.episode_dto import EpisodeDTO
from src.engines.alignment_engine import compute_timeline_offsets
from src.engines.audio_engine import AudioTurnEngine
from src.errors import (
    EpisodeNotFound,
    ExternalProviderUnavailable,
    InvalidEpisodeTransition,
    ProviderCallError,
)
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.models.provider import ProviderCapability
from src.ports.asr_port import AlignedWord
from src.ports.visual_port import (
    RenderedVideoResult,
    RenderEpisodeRequest,
    VisualRenderer,
    VisualTurnInput,
)
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.provider_repository import ProviderRepository
from src.repositories.turn_asset_repository import TurnAssetRepository
from src.schemas.script_schema import EpisodeScriptSchema
from src.utils.config_loader import CircuitBreakerConfig, load_engine_settings

RENDERABLE_STATUSES = {EpisodeStatus.AUDIO_READY, EpisodeStatus.VISUALS_READY}

class RenderController(BaseController):
    """Orquestra composição visual 9:16 com fallback, FinOps e máquina de estados."""

    def __init__(
        self,
        visual_renderers: list[VisualRenderer],
        storage_root: Path = Path("storage"),
        circuit_breaker_config: CircuitBreakerConfig | None = None,
    ) -> None:
        """Injeta cadeia de renderizadores visuais, diretório de mídia e disjuntor."""
        super().__init__(__name__)
        self.visual_renderers = visual_renderers
        self.storage_root = storage_root
        self.cb_config = circuit_breaker_config or load_engine_settings().circuit_breaker
        self.episode_repository = EpisodeRepository(self.context)
        self.turn_asset_repository = TurnAssetRepository(self.context)
        self.provider_repository = ProviderRepository(self.context)

    def render_episode(
        self,
        episode_key: str,
        submit_for_approval: bool = True,
    ) -> dict[str, Any]:
        """Renderiza `final.mp4` para um episódio `AUDIO_READY` e atualiza o banco."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        if episode.status.enumerator not in RENDERABLE_STATUSES:
            raise InvalidEpisodeTransition(
                description=(
                    f"Visual render requires AUDIO_READY; got '{episode.status.enumerator}'."
                ),
                translation=(
                    f"Renderização visual exige AUDIO_READY; "
                    f"estado atual é '{episode.status.enumerator}'."
                ),
            )
        if episode.script_json is None:
            raise InvalidEpisodeTransition(
                description=f"Episode '{episode_key}' has no script_json.",
                translation=f"O episódio '{episode_key}' não possui roteiro salvo.",
            )

        render_request = self._build_render_request(episode)
        render_result = self._execute_render_with_fallback(
            episode=episode,
            render_request=render_request,
        )

        episode.visual_renderer = render_result.renderer_name
        episode.render_path = str(render_result.video_path)
        episode.total_cost_micros += render_result.cost_micros
        episode.lease_until = None

        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=EpisodeStatus.RENDERED,
            reason=(
                f"Rendered {render_result.width}x{render_result.height} "
                f"({render_result.duration_ms}ms) via {render_result.renderer_name}"
            ),
            actor="render_pipeline",
        )
        if submit_for_approval:
            self.episode_repository.update_status(
                episode=episode,
                new_status_enumerator=EpisodeStatus.AWAITING_APPROVAL,
                reason="Video queued for HITL Stage 2 approval",
                actor="render_pipeline",
            )

        response_payload = {
            "episode": EpisodeDTO.obj_to_dict(episode),
            "video_path": str(render_result.video_path),
            "renderer_name": render_result.renderer_name,
            "duration_ms": render_result.duration_ms,
            "resolution": f"{render_result.width}x{render_result.height}",
            "fps": render_result.fps,
        }
        self.session.commit()
        return response_payload

    def _build_render_request(self, episode: Episode) -> RenderEpisodeRequest:
        """Carrega roteiro, assets de turno e master WAV montando `RenderEpisodeRequest`."""
        script = EpisodeScriptSchema.model_validate(episode.script_json)
        episode_dir = self.storage_root / "episodes" / episode.episode_key
        master_wav_path = episode_dir / "master.wav"
        subtitles_ass_path = episode_dir / "subtitles.ass"
        output_mp4_path = episode_dir / "final.mp4"

        if not master_wav_path.exists():
            raise InvalidEpisodeTransition(
                description=f"Master audio file missing at '{master_wav_path}'.",
                translation="O arquivo master.wav não foi encontrado para este episódio.",
            )

        assets = self.turn_asset_repository.list_by_episode(episode.id)
        assets_by_index = {asset.turn_index: asset for asset in assets}
        if len(assets_by_index) < len(script.turns):
            raise InvalidEpisodeTransition(
                description="Turn audio assets are incomplete for visual rendering.",
                translation="Os áudios de turnos estão incompletos para renderização visual.",
            )

        ordered_assets = []
        for turn in script.turns:
            asset = assets_by_index.get(turn.index)
            if (
                asset is None
                or not asset.audio_path
                or asset.duration_ms is None
                or asset.alignment_json is None
            ):
                raise InvalidEpisodeTransition(
                    description=f"Turn {turn.index} is missing synthesized audio or alignment.",
                    translation=f"O turno {turn.index} não possui áudio ou alinhamento salvo.",
                )
            ordered_assets.append(asset)

        durations_ms = [int(asset.duration_ms) for asset in ordered_assets]
        interrupts_ms = [turn.interrupt_prev_ms for turn in script.turns]
        offsets = compute_timeline_offsets(durations_ms, interrupts_ms)

        visual_turns: list[VisualTurnInput] = []
        for turn, asset, (start_ms, end_ms) in zip(
            script.turns,
            ordered_assets,
            offsets,
            strict=True,
        ):
            words = [
                AlignedWord(
                    word=str(word_item["word"]),
                    start_ms=int(word_item["start_ms"]),
                    end_ms=int(word_item["end_ms"]),
                )
                for word_item in asset.alignment_json.get("words", [])
            ]
            visual_turns.append(
                VisualTurnInput(
                    turn_index=turn.index,
                    speaker=turn.speaker,
                    emotion=turn.emotion,
                    text=turn.text,
                    audio_path=Path(asset.audio_path),
                    start_ms=start_ms,
                    end_ms=end_ms,
                    duration_ms=int(asset.duration_ms),
                    camera_shot=turn.camera_shot,
                    reaction_cutaway=turn.reaction_cutaway,
                    sfx=turn.sfx,
                    words=words,
                )
            )

        master_duration_ms = AudioTurnEngine.measure_wav_duration_ms(master_wav_path)
        return RenderEpisodeRequest(
            episode_key=episode.episode_key,
            locale=episode.locale,
            headline_card=episode.headline_card or script.headline_card,
            master_wav_path=master_wav_path,
            subtitles_ass_path=subtitles_ass_path,
            master_duration_ms=master_duration_ms,
            turns=visual_turns,
            output_mp4_path=output_mp4_path,
        )

    def _execute_render_with_fallback(
        self,
        episode: Episode,
        render_request: RenderEpisodeRequest,
    ) -> RenderedVideoResult:
        """Executa a cadeia de `VisualRenderer` com disjuntor persistido em `VISUAL`."""
        now_utc = datetime.now(UTC)
        errors: list[str] = []

        for renderer in self.visual_renderers:
            health = self.provider_repository.get_or_create_health(
                provider_name=renderer.renderer_name,
                capability_enumerator=ProviderCapability.VISUAL,
            )
            if health.cooldown_until is not None and health.cooldown_until > now_utc:
                errors.append(f"{renderer.renderer_name}: in cooldown")
                continue

            try:
                render_result = renderer.render_episode(render_request)
            except ProviderCallError as render_error:
                self.logger.warning(
                    "Visual renderer '%s' failed; trying next fallback: %s",
                    renderer.renderer_name,
                    render_error,
                )
                self.provider_repository.record_failure(
                    provider_name=renderer.renderer_name,
                    capability_enumerator=ProviderCapability.VISUAL,
                    error_message=str(render_error),
                    max_consecutive_failures=self.cb_config.max_consecutive_failures,
                    cooldown_minutes=self.cb_config.cooldown_minutes,
                    force_cooldown=render_error.is_rate_limit,
                )
                self.session.commit()
                errors.append(str(render_error))
                continue

            self.provider_repository.record_success(
                provider_name=renderer.renderer_name,
                capability_enumerator=ProviderCapability.VISUAL,
            )
            self.provider_repository.record_budget_usage(
                provider_name=render_result.renderer_name,
                capability_enumerator=ProviderCapability.VISUAL,
                units_consumed=render_result.duration_ms,
                unit_type="milliseconds",
                cost_micros=render_result.cost_micros,
                episode_id=episode.id,
            )
            return render_result

        raise ExternalProviderUnavailable(
            description=f"All visual renderers failed: {'; '.join(errors)}",
            translation="Todos os motores visuais configurados falharam ou estão em cooldown.",
        )

    