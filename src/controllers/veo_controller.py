"""Controller de montagem e pós-produção de clipes Veo 3 (Cinema 3D Tela Cheia).

Recebe os clipes `.mp4` gerados no Google Flow, extrai o áudio para alinhamento
palavra-a-palavra via Groq Whisper (com fallback proporcional), corta silêncio
final morto, concatena na timeline única, aplica BGM royalty-free contínua com
sidechain ducking (`-14 LUFS`) e renderiza legendas + card no Remotion.
"""

from pathlib import Path
from typing import Any, Literal

import httpx2

from src.config import get_settings
from src.connectors.asr_connector import GROQ_TRANSCRIPTION_URL, GroqWhisperASRConnector
from src.connectors.news_preview_connector import (
    KNOWN_SITE_NAMES,
    NewsPreviewConnector,
    extract_domain_and_site_name,
    format_published_date,
)
from src.constants import VEO_RENDERER_LABEL
from src.controllers.base_controller import BaseController
from src.dtos.episode_dto import EpisodeDTO
from src.engines.alignment_engine import ProportionalASREngine
from src.engines.remotion_renderer import RemotionVisualRenderer
from src.engines.sound_design import SoundDesignPack
from src.engines.veo_assembler import (
    concat_veo_clips,
    extract_audio_wav,
    mix_veo_master_audio,
    normalize_veo_clip,
    probe_video_duration_ms,
)
from src.errors import EpisodeNotFound, InvalidEpisodeTransition, ProviderCallError
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.ports.asr_port import AlignedWord
from src.ports.visual_port import RenderEpisodeRequest, VisualRenderer, VisualTurnInput
from src.repositories.episode_repository import EpisodeRepository
from src.schemas.script_schema import (
    EmotionId,
    EpisodeScriptSchema,
    SpeakerId,
)
from src.utils.config_loader import load_personas

TIKTOK_MONETIZABLE_MS = 60_000
TRAILING_SILENCE_PAD_MS = 320
MIN_DEAD_AIR_TO_TRIM_MS = 500
MIN_CLIP_TRIM_DURATION_MS = 1_200
DEFAULT_BGM_MOOD = "studio_groove"


def _transcribe_raw_whisper_words(
    wav_path: Path,
    locale: str,
    api_key: str,
    model_id: str = "whisper-large-v3-turbo",
) -> list[AlignedWord]:
    """Transcreve áudio livre (sem roteiro esperado) via Groq Whisper word timestamps."""
    language_code = locale.split("-")[0].lower()
    headers = {"Authorization": f"Bearer {api_key}"}
    timeout = httpx2.Timeout(connect=5.0, read=30.0, write=15.0, pool=5.0)
    try:
        with wav_path.open("rb") as audio_file:
            response = httpx2.post(
                GROQ_TRANSCRIPTION_URL,
                headers=headers,
                data={
                    "model": model_id,
                    "language": language_code,
                    "response_format": "verbose_json",
                    "timestamp_granularities[]": "word",
                },
                files={"file": (wav_path.name, audio_file, "audio/wav")},
                timeout=timeout,
            )
        response.raise_for_status()
    except httpx2.HTTPError as transport_error:
        raise ProviderCallError(
            provider_name="groq_whisper",
            message=str(transport_error),
        ) from transport_error

    raw_words = response.json().get("words") or []
    return [
        AlignedWord(
            word=str(item["word"]).strip(),
            start_ms=max(0, round(float(item["start"]) * 1000)),
            end_ms=max(1, round(float(item["end"]) * 1000)),
        )
        for item in raw_words
        if str(item.get("word", "")).strip()
    ]


class VeoController(BaseController):
    """Orquestra pós-produção de vídeos Veo 3 em `final.mp4` 1080x1920 @ 30fps."""

    def __init__(
        self,
        visual_renderer: VisualRenderer | None = None,
        storage_root: Path = Path("storage"),
        sound_pack: SoundDesignPack | None = None,
        news_preview_connector: NewsPreviewConnector | None = None,
    ) -> None:
        """Injeta renderizador visual, storage, pack de áudio e conector de preview."""
        super().__init__(__name__)
        self.visual_renderer: VisualRenderer = visual_renderer or RemotionVisualRenderer(
            timeout_seconds=900,
        )
        self.storage_root = storage_root
        self.sound_pack = sound_pack or SoundDesignPack()
        self.news_preview_connector = news_preview_connector or NewsPreviewConnector()
        self.personas = load_personas()
        self.episode_repository = EpisodeRepository(self.context)
        self.proportional_asr = ProportionalASREngine()

    def assemble_episode_clips(
        self,
        episode_key: str,
        clip_paths: list[Path],
        bgm_mood: str | None = None,
        include_bgm: bool = True,
        show_headline_card: bool = True,
        show_subtitles: bool = True,
        part_number: Literal[0, 1, 2] | None = None,
        auto_trim_silence: bool = True,
        submit_for_approval: bool = True,
        shot_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        """Monta clipes Veo, alinha legendas, mixa áudio e renderiza `final.mp4`."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        if not clip_paths:
            raise InvalidEpisodeTransition(
                description="At least one Veo clip (.mp4) is required to assemble.",
                translation="Envie pelo menos um clipe Veo (.mp4) para montagem.",
            )

        script = self._parse_script_safely(episode)
        episode_dir = self.storage_root / "episodes" / episode.episode_key
        clips_dir = episode_dir / "veo_clips"
        clips_dir.mkdir(parents=True, exist_ok=True)

        settings = get_settings()
        groq_api_key = settings.groq_api_key
        groq_asr = GroqWhisperASRConnector(api_key=groq_api_key) if groq_api_key else None

        normalized_clips: list[Path] = []
        visual_turns: list[VisualTurnInput] = []
        used_asr_providers: set[str] = set()
        cursor_ms = 0

        for idx, raw_clip_path in enumerate(clip_paths):
            metadata_index = (
                shot_indices[idx]
                if shot_indices is not None and idx < len(shot_indices)
                else idx
            )
            speaker, emotion, expected_text = self._resolve_clip_metadata(
                script,
                metadata_index,
            )
            extracted_wav = clips_dir / f"clip_{idx:02d}.wav"
            norm_mp4 = clips_dir / f"clip_{idx:02d}_norm.mp4"

            raw_duration_ms = probe_video_duration_ms(raw_clip_path)
            extract_audio_wav(raw_clip_path, extracted_wav)

            words, provider_used = self._align_clip_words(
                wav_path=extracted_wav,
                expected_text=expected_text,
                locale=episode.locale,
                duration_ms=raw_duration_ms,
                groq_asr=groq_asr,
                groq_api_key=groq_api_key,
            )
            used_asr_providers.add(provider_used)

            trim_end_ms = self._compute_trim_end_ms(
                words=words,
                raw_duration_ms=raw_duration_ms,
                auto_trim_silence=auto_trim_silence,
            )
            norm_duration_ms = normalize_veo_clip(
                input_mp4=raw_clip_path,
                output_mp4=norm_mp4,
                trim_end_ms=trim_end_ms,
            )
            clamped_words = self._clamp_words_to_duration(words, norm_duration_ms)

            normalized_clips.append(norm_mp4)
            visual_turns.append(
                VisualTurnInput(
                    turn_index=idx,
                    speaker=speaker,
                    emotion=emotion,
                    text=expected_text or " ".join(w.word for w in clamped_words),
                    audio_path=extracted_wav,
                    start_ms=cursor_ms,
                    end_ms=cursor_ms + norm_duration_ms,
                    duration_ms=norm_duration_ms,
                    camera_shot="closeup",
                    reaction_cutaway=None,
                    sfx=None,
                    words=clamped_words,
                )
            )
            cursor_ms += norm_duration_ms

        veo_full_path = episode_dir / "veo_full.mp4"
        veo_voice_wav = episode_dir / "veo_voice.wav"
        master_wav_path = episode_dir / "master.wav"
        subtitles_ass_path = episode_dir / "subtitles.ass"
        output_mp4_path = episode_dir / "final.mp4"

        concat_veo_clips(normalized_clips, veo_full_path)
        extract_audio_wav(veo_full_path, veo_voice_wav)

        resolved_bgm_mood = (
            bgm_mood
            or episode.bgm_mood
            or (script.bgm_mood if script is not None else None)
            or DEFAULT_BGM_MOOD
        )
        bgm_path = self.sound_pack.resolve_bgm(resolved_bgm_mood) if include_bgm else None
        master_duration_ms = mix_veo_master_audio(
            voice_wav_path=veo_voice_wav,
            output_master_wav=master_wav_path,
            bgm_path=bgm_path,
        )

        headline_text = (
            episode.headline_card
            or (script.headline_card if script is not None else None)
            or (episode.topic.title if episode.topic is not None else episode.episode_key)
        )
        resolved_part_number: Literal[1, 2] | None
        if part_number == 0:
            resolved_part_number = None
        elif part_number in (1, 2):
            resolved_part_number = part_number
        else:
            resolved_part_number = script.part_number if script is not None else None

        if isinstance(episode.script_json, dict) and part_number is not None:
            updated_script = dict(episode.script_json)
            updated_script["part_number"] = resolved_part_number
            episode.script_json = updated_script

        source_name, source_domain, original_title, published_label, preview_path = (
            self._resolve_news_card_safe(episode=episode, episode_dir=episode_dir)
        )

        render_request = RenderEpisodeRequest(
            episode_key=episode.episode_key,
            locale=episode.locale,
            headline_card=headline_text,
            master_wav_path=master_wav_path,
            subtitles_ass_path=subtitles_ass_path,
            master_duration_ms=master_duration_ms,
            turns=visual_turns,
            output_mp4_path=output_mp4_path,
            news_source_name=source_name,
            news_source_domain=source_domain,
            news_original_title=original_title,
            news_published_label=published_label,
            news_preview_image_path=preview_path,
            speaker_display_names=self._resolve_speaker_display_names(episode.locale),
            full_video_path=veo_full_path,
            part_number=resolved_part_number,
            show_headline_card=show_headline_card,
            show_subtitles=show_subtitles,
        )
        render_result = self.visual_renderer.render_episode(render_request)

        episode.visual_renderer = VEO_RENDERER_LABEL
        episode.render_path = str(render_result.video_path)
        episode.bgm_mood = resolved_bgm_mood
        episode.lease_until = None

        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=EpisodeStatus.RENDERED,
            reason=(
                f"Assembled {len(clip_paths)} Veo clips "
                f"({master_duration_ms}ms) via {VEO_RENDERER_LABEL}"
            ),
            actor="veo_studio",
        )
        if submit_for_approval:
            self.episode_repository.update_status(
                episode=episode,
                new_status_enumerator=EpisodeStatus.AWAITING_APPROVAL,
                reason="Veo Cinema 3D video queued for HITL Stage 2 approval",
                actor="veo_studio",
            )

        self.session.commit()
        asr_provider = (
            "groq_whisper"
            if used_asr_providers == {"groq_whisper"}
            else ",".join(sorted(used_asr_providers))
        )
        return {
            "episode": EpisodeDTO.obj_to_dict(episode),
            "video_path": str(render_result.video_path),
            "duration_ms": master_duration_ms,
            "tiktok_monetizable": master_duration_ms >= TIKTOK_MONETIZABLE_MS,
            "clips_count": len(clip_paths),
            "asr_provider": asr_provider,
            "preview_url": f"/veo/episode/{episode.episode_key}/preview",
        }

    @staticmethod
    def _parse_script_safely(episode: Episode) -> EpisodeScriptSchema | None:
        """Valida `episode.script_json` se disponível, tolerando episódios sem roteiro."""
        if not episode.script_json:
            return None
        try:
            return EpisodeScriptSchema.model_validate(episode.script_json)
        except ValueError:
            return None

    @staticmethod
    def _resolve_clip_metadata(
        script: EpisodeScriptSchema | None,
        clip_index: int,
    ) -> tuple[SpeakerId, EmotionId, str]:
        """Obtém speaker, emoção e fala esperada priorizando `veo_shots` sobre `turns`."""
        speaker: SpeakerId = "ira"
        emotion: EmotionId = "neutro"
        expected_text = ""

        if script is not None:
            if clip_index < len(script.veo_shots):
                shot = script.veo_shots[clip_index]
                speaker = shot.speaker
                expected_text = shot.spoken_dialogue
                if shot.turn_index < len(script.turns):
                    emotion = script.turns[shot.turn_index].emotion
            elif clip_index < len(script.turns):
                turn = script.turns[clip_index]
                speaker = turn.speaker
                emotion = turn.emotion
                expected_text = turn.text

        return speaker, emotion, expected_text

    def _align_clip_words(
        self,
        wav_path: Path,
        expected_text: str,
        locale: str,
        duration_ms: int,
        groq_asr: GroqWhisperASRConnector | None,
        groq_api_key: str | None,
    ) -> tuple[list[AlignedWord], str]:
        """Alinha palavras com Groq Whisper e cai para alinhamento proporcional se falhar."""
        if groq_asr is not None and groq_api_key:
            try:
                if expected_text.strip():
                    alignment = groq_asr.align_turn(
                        wav_path=wav_path,
                        expected_text=expected_text,
                        locale=locale,
                        duration_ms=duration_ms,
                    )
                    return alignment.words, alignment.provider_name
                raw_words = _transcribe_raw_whisper_words(
                    wav_path=wav_path,
                    locale=locale,
                    api_key=groq_api_key,
                )
                if raw_words:
                    return raw_words, "groq_whisper"
            except ProviderCallError as asr_error:
                self.logger.warning(
                    "Groq Whisper failed for Veo clip '%s'; falling back: %s",
                    wav_path.name,
                    asr_error,
                )

        if expected_text.strip():
            fallback = self.proportional_asr.align_turn(
                wav_path=wav_path,
                expected_text=expected_text,
                locale=locale,
                duration_ms=duration_ms,
            )
            return fallback.words, fallback.provider_name

        return [], "none"

    @staticmethod
    def _compute_trim_end_ms(
        words: list[AlignedWord],
        raw_duration_ms: int,
        auto_trim_silence: bool,
    ) -> int | None:
        """Corta silêncio morto no final de clipes Veo deixando respiro de `320ms`."""
        if not auto_trim_silence or not words:
            return None
        last_word_end_ms = max(word.end_ms for word in words)
        candidate_trim_ms = last_word_end_ms + TRAILING_SILENCE_PAD_MS
        dead_air_ms = raw_duration_ms - candidate_trim_ms
        if dead_air_ms > MIN_DEAD_AIR_TO_TRIM_MS and candidate_trim_ms >= MIN_CLIP_TRIM_DURATION_MS:
            return candidate_trim_ms
        return None

    @staticmethod
    def _clamp_words_to_duration(
        words: list[AlignedWord],
        max_duration_ms: int,
    ) -> list[AlignedWord]:
        """Garante que os timestamps relativos de cada palavra caibam no clipe normalizado."""
        clamped: list[AlignedWord] = []
        safe_max = max(1, max_duration_ms)
        for word in words:
            start_ms = min(safe_max - 1, max(0, word.start_ms))
            end_ms = min(safe_max, max(start_ms + 1, word.end_ms))
            clamped.append(AlignedWord(word=word.word, start_ms=start_ms, end_ms=end_ms))
        return clamped

    def _resolve_news_card_safe(
        self,
        episode: Episode,
        episode_dir: Path,
    ) -> tuple[str, str, str | None, str, Path | None]:
        """Coleta metadados e `og:image` da notícia sem bloquear caso esteja offline."""
        topic = episode.topic
        primary_url = topic.source_urls[0] if (topic and topic.source_urls) else None
        source_domain, fallback_site_name = extract_domain_and_site_name(primary_url)
        published_label = format_published_date(topic.published_at, episode.locale) if topic else ""
        original_title = topic.title if topic else None
        preview_path: Path | None = None
        og_site_name: str | None = None
        cached_preview = episode_dir / "news_preview.jpg"
        try:
            preview_path, og_site_name = self.news_preview_connector.fetch_news_preview_image(
                primary_url,
                cached_preview,
            )
        except Exception as fetch_error:
            self.logger.warning(
                "News preview fetch failed for '%s': %s",
                episode.episode_key,
                fetch_error,
            )
            if cached_preview.exists():
                preview_path = cached_preview

        source_name = (
            fallback_site_name
            if source_domain in KNOWN_SITE_NAMES
            else (og_site_name or fallback_site_name)
        )
        return (
            source_name,
            source_domain,
            original_title,
            published_label,
            preview_path,
        )

    def _resolve_speaker_display_names(self, locale: str) -> dict[str, str]:
        """Obtém nomes de exibição do elenco direto de `config/personas/*.yaml`."""
        display_names: dict[str, str] = {}
        for persona_id, persona in self.personas.items():
            if locale in persona.locales:
                name = persona.locales[locale].display_name  # type: ignore[index]
            elif "pt-BR" in persona.locales:
                name = persona.locales["pt-BR"].display_name
            else:
                name = persona_id
            display_names[persona_id] = name.upper()
        return display_names
