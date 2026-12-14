"""Controller modular da Engenharia de Áudio Pré-Mix (`SCRIPT_APPROVED -> AUDIO_READY`).

Aplica Injeção de Dependências sobre `TTSProvider` e `ASRProvider`, garantindo:
1. Fallback por EPISÓDIO INTEIRO no TTS (nunca troca voz no meio da cena).
2. Fallback por TURNO no ASR (Groq Whisper -> alinhamento proporcional local).
3. Cache seletivo por `content_hash` via `TurnAssetRepository`.
4. Ordem obrigatória: TTS -> trim/WAV -> Whisper isolado -> offsets -> `.ass` -> -14 LUFS.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.controllers.base_controller import BaseController
from src.dtos.episode_dto import EpisodeDTO
from src.engines.alignment_engine import (
    ScheduledTurn,
    compute_timeline_offsets,
    generate_ass_subtitles,
)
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
from src.ports.asr_port import AlignedWord, ASRProvider, TurnAlignment
from src.ports.tts_port import TTSProvider
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.provider_repository import ProviderRepository
from src.repositories.turn_asset_repository import TurnAssetRepository
from src.schemas.script_schema import EpisodeScriptSchema
from src.utils.config_loader import CircuitBreakerConfig, load_engine_settings


class AudioPipelineController(BaseController):
    """Orquestra síntese, alinhamento pré-mix, legendas `.ass` e master `-14 LUFS`."""

    def __init__(
        self,
        tts_providers: list[TTSProvider],
        asr_providers: list[ASRProvider],
        audio_engine: AudioTurnEngine | None = None,
        storage_root: Path = Path("storage"),
        circuit_breaker_config: CircuitBreakerConfig | None = None,
    ) -> None:
        super().__init__(__name__)
        self.tts_providers = tts_providers
        self.asr_providers = asr_providers
        self.audio_engine = audio_engine or AudioTurnEngine()
        self.storage_root = storage_root
        self.cb_config = circuit_breaker_config or load_engine_settings().circuit_breaker
        self.episode_repository = EpisodeRepository(self.context)
        self.turn_asset_repository = TurnAssetRepository(self.context)
        self.provider_repository = ProviderRepository(self.context)

    def synthesize_episode(self, episode_key: str) -> dict[str, Any]:
        """Executa toda a cadeia de áudio pré-mix e transiciona para `AUDIO_READY`."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        if episode.status.enumerator != EpisodeStatus.SCRIPT_APPROVED:
            raise InvalidEpisodeTransition(
                description=(
                    f"Audio pipeline requires SCRIPT_APPROVED; got '{episode.status.enumerator}'."
                ),
                translation=(
                    f"Pipeline de áudio exige SCRIPT_APPROVED; "
                    f"estado atual é '{episode.status.enumerator}'."
                ),
            )
        if episode.script_json is None:
            raise InvalidEpisodeTransition(
                description=f"Episode '{episode_key}' has no script_json.",
                translation=f"O episódio '{episode_key}' não possui roteiro salvo.",
            )

        script = EpisodeScriptSchema.model_validate(episode.script_json)
        episode_dir = self.storage_root / "episodes" / episode.episode_key

        chosen_tts_name, turn_records = self._synthesize_all_turns_atomically(
            episode=episode,
            script=script,
            turns_dir=episode_dir / "turns",
        )

        durations_ms = [item["duration_ms"] for item in turn_records]
        interrupts_ms = [turn.interrupt_prev_ms for turn in script.turns]
        offsets = compute_timeline_offsets(durations_ms, interrupts_ms)

        scheduled_turns = [
            ScheduledTurn(
                turn_index=item["turn_index"],
                speaker=item["speaker"],
                audio_path=item["audio_path"],
                start_ms=start_ms,
                end_ms=end_ms,
                duration_ms=item["duration_ms"],
                words=item["words"],
            )
            for item, (start_ms, end_ms) in zip(turn_records, offsets, strict=True)
        ]

        subtitles_path = generate_ass_subtitles(
            scheduled_turns=scheduled_turns,
            output_ass_path=episode_dir / "subtitles.ass",
        )
        master_wav_path = episode_dir / "master.wav"
        master_duration_ms = self.audio_engine.mix_episode_master(
            turn_tracks=[(turn.audio_path, turn.start_ms) for turn in scheduled_turns],
            output_master_path=master_wav_path,
        )

        episode.tts_provider = chosen_tts_name
        episode.lease_until = None
        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=EpisodeStatus.AUDIO_READY,
            reason=f"Audio master ({master_duration_ms}ms) + .ass ready via {chosen_tts_name}",
            actor="audio_pipeline",
        )

        response_payload = {
            "episode": EpisodeDTO.obj_to_dict(episode),
            "master_wav_path": str(master_wav_path),
            "subtitles_ass_path": str(subtitles_path),
            "master_duration_ms": master_duration_ms,
        }
        self.session.commit()
        return response_payload

    def _synthesize_all_turns_atomically(
        self,
        episode: Episode,
        script: EpisodeScriptSchema,
        turns_dir: Path,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Aplica fallback de TTS por EPISÓDIO INTEIRO garantindo timbre único."""
        now_utc = datetime.now(UTC)
        errors: list[str] = []

        for tts_provider in self.tts_providers:
            health = self.provider_repository.get_or_create_health(
                provider_name=tts_provider.provider_name,
                capability_enumerator=ProviderCapability.TTS,
            )
            if health.cooldown_until is not None and health.cooldown_until > now_utc:
                errors.append(f"{tts_provider.provider_name}: in cooldown")
                continue

            try:
                records = self._run_turns_with_single_tts(
                    episode=episode,
                    script=script,
                    tts_provider=tts_provider,
                    turns_dir=turns_dir,
                )
            except ProviderCallError as tts_error:
                self.logger.warning(
                    "TTS provider '%s' failed mid-episode; switching whole episode: %s",
                    tts_provider.provider_name,
                    tts_error,
                )
                self.provider_repository.record_failure(
                    provider_name=tts_provider.provider_name,
                    capability_enumerator=ProviderCapability.TTS,
                    error_message=str(tts_error),
                    max_consecutive_failures=self.cb_config.max_consecutive_failures,
                    cooldown_minutes=self.cb_config.cooldown_minutes,
                    force_cooldown=tts_error.is_rate_limit,
                )
                errors.append(str(tts_error))
                continue

            self.provider_repository.record_success(
                provider_name=tts_provider.provider_name,
                capability_enumerator=ProviderCapability.TTS,
            )
            return tts_provider.provider_name, records

        raise ExternalProviderUnavailable(
            description=f"All TTS providers failed: {'; '.join(errors)}",
            translation="Todos os provedores de TTS falharam ou estão em cooldown.",
        )

    def _run_turns_with_single_tts(
        self,
        episode: Episode,
        script: EpisodeScriptSchema,
        tts_provider: TTSProvider,
        turns_dir: Path,
    ) -> list[dict[str, Any]]:
        """Processa cada turno (cache hit ou TTS -> FFmpeg WAV -> ASR pré-mix)."""
        records: list[dict[str, Any]] = []
        for turn in script.turns:
            asset = self.turn_asset_repository.sync_turn_metadata(
                episode_id=episode.id,
                turn_index=turn.index,
                speaker=turn.speaker,
                emotion=turn.emotion,
                text=turn.text,
                voice_signature=tts_provider.provider_name,
            )
            cached_audio = Path(asset.audio_path) if asset.audio_path else None
            if (
                cached_audio is not None
                and cached_audio.exists()
                and asset.duration_ms is not None
                and asset.alignment_json is not None
            ):
                words = [AlignedWord(**w) for w in asset.alignment_json["words"]]
                records.append(
                    {
                        "turn_index": turn.index,
                        "speaker": turn.speaker,
                        "audio_path": cached_audio,
                        "duration_ms": asset.duration_ms,
                        "words": words,
                    }
                )
                continue

            short_hash = asset.content_hash[:10]
            raw_path = turns_dir / f"{turn.index:02d}_{turn.speaker}_{short_hash}_raw.wav"
            clean_wav = turns_dir / f"{turn.index:02d}_{turn.speaker}_{short_hash}.wav"

            tts_result = tts_provider.synthesize_to_file(
                text=turn.text,
                locale=episode.locale,
                speaker=turn.speaker,
                tts_style=turn.tts_style,
                output_path=raw_path,
            )
            self.provider_repository.record_budget_usage(
                provider_name=tts_result.provider_name,
                capability_enumerator=ProviderCapability.TTS,
                units_consumed=tts_result.characters_consumed,
                unit_type="characters",
                cost_micros=tts_result.cost_micros,
                episode_id=episode.id,
            )
            duration_ms = self.audio_engine.trim_and_normalize_turn(raw_path, clean_wav)
            alignment = self._align_turn_with_fallback(
                wav_path=clean_wav,
                expected_text=turn.text,
                locale=episode.locale,
                duration_ms=duration_ms,
                episode_id=episode.id,
            )
            alignment_dict = {
                "provider": alignment.provider_name,
                "words": [
                    {"word": w.word, "start_ms": w.start_ms, "end_ms": w.end_ms}
                    for w in alignment.words
                ],
            }
            self.turn_asset_repository.save_audio_and_alignment(
                asset=asset,
                audio_path=str(clean_wav),
                duration_ms=duration_ms,
                alignment_json=alignment_dict,
            )
            records.append(
                {
                    "turn_index": turn.index,
                    "speaker": turn.speaker,
                    "audio_path": clean_wav,
                    "duration_ms": duration_ms,
                    "words": alignment.words,
                }
            )
        return records

    def _run_turns_with_single_tts(
        self,
        episode: Episode,
        script: EpisodeScriptSchema,
        tts_provider: TTSProvider,
        turns_dir: Path,
    ) -> list[dict[str, Any]]:
        """Processa cada turno (cache hit ou TTS -> FFmpeg WAV -> ASR pré-mix)."""
        records: list[dict[str, Any]] = []
        for turn in script.turns:
            asset = self.turn_asset_repository.sync_turn_metadata(
                episode_id=episode.id,
                turn_index=turn.index,
                speaker=turn.speaker,
                emotion=turn.emotion,
                text=turn.text,
                voice_signature=tts_provider.provider_name,
            )
            cached_audio = Path(asset.audio_path) if asset.audio_path else None
            if (
                cached_audio is not None
                and cached_audio.exists()
                and asset.duration_ms is not None
                and asset.alignment_json is not None
            ):
                words = [AlignedWord(**w) for w in asset.alignment_json["words"]]
                records.append(
                    {
                        "turn_index": turn.index,
                        "speaker": turn.speaker,
                        "audio_path": cached_audio,
                        "duration_ms": asset.duration_ms,
                        "words": words,
                    }
                )
                continue

            short_hash = asset.content_hash[:10]
            raw_path = turns_dir / f"{turn.index:02d}_{turn.speaker}_{short_hash}_raw.wav"
            clean_wav = turns_dir / f"{turn.index:02d}_{turn.speaker}_{short_hash}.wav"

            tts_result = tts_provider.synthesize_to_file(
                text=turn.text,
                locale=episode.locale,
                speaker=turn.speaker,
                tts_style=turn.tts_style,
                output_path=raw_path,
            )
            self.provider_repository.record_budget_usage(
                provider_name=tts_result.provider_name,
                capability_enumerator=ProviderCapability.TTS,
                units_consumed=tts_result.characters_consumed,
                unit_type="characters",
                cost_micros=tts_result.cost_micros,
                episode_id=episode.id,
            )
            duration_ms = self.audio_engine.trim_and_normalize_turn(raw_path, clean_wav)
            alignment = self._align_turn_with_fallback(
                wav_path=clean_wav,
                expected_text=turn.text,
                locale=episode.locale,
                duration_ms=duration_ms,
                episode_id=episode.id,
            )
            alignment_dict = {
                "provider": alignment.provider_name,
                "words": [
                    {"word": w.word, "start_ms": w.start_ms, "end_ms": w.end_ms}
                    for w in alignment.words
                ],
            }
            self.turn_asset_repository.save_audio_and_alignment(
                asset=asset,
                audio_path=str(clean_wav),
                duration_ms=duration_ms,
                alignment_json=alignment_dict,
            )
            records.append(
                {
                    "turn_index": turn.index,
                    "speaker": turn.speaker,
                    "audio_path": clean_wav,
                    "duration_ms": duration_ms,
                    "words": alignment.words,
                }
            )
        return records

    def _align_turn_with_fallback(
        self,
        wav_path: Path,
        expected_text: str,
        locale: str,
        duration_ms: int,
        episode_id: int,
    ) -> TurnAlignment:
        """Aplica fallback de ASR por TURNO (Groq Whisper -> proporcional local)."""
        now_utc = datetime.now(UTC)
        errors: list[str] = []

        for asr_provider in self.asr_providers:
            health = self.provider_repository.get_or_create_health(
                provider_name=asr_provider.provider_name,
                capability_enumerator=ProviderCapability.ASR,
            )
            if health.cooldown_until is not None and health.cooldown_until > now_utc:
                errors.append(f"{asr_provider.provider_name}: in cooldown")
                continue

            try:
                alignment = asr_provider.align_turn(
                    wav_path=wav_path,
                    expected_text=expected_text,
                    locale=locale,
                    duration_ms=duration_ms,
                )
            except ProviderCallError as asr_error:
                self.provider_repository.record_failure(
                    provider_name=asr_provider.provider_name,
                    capability_enumerator=ProviderCapability.ASR,
                    error_message=str(asr_error),
                    max_consecutive_failures=self.cb_config.max_consecutive_failures,
                    cooldown_minutes=self.cb_config.cooldown_minutes,
                    force_cooldown=asr_error.is_rate_limit,
                )
                errors.append(str(asr_error))
                continue

            self.provider_repository.record_success(
                provider_name=asr_provider.provider_name,
                capability_enumerator=ProviderCapability.ASR,
            )
            self.provider_repository.record_budget_usage(
                provider_name=alignment.provider_name,
                capability_enumerator=ProviderCapability.ASR,
                units_consumed=duration_ms,
                unit_type="milliseconds",
                cost_micros=alignment.cost_micros,
                episode_id=episode_id,
            )
            return alignment

        raise ExternalProviderUnavailable(
            description=f"All ASR providers failed: {'; '.join(errors)}",
            translation="Todos os provedores de alinhamento (ASR) falharam.",
        )