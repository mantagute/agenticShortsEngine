"""Connector gratuito de síntese neural via Microsoft Edge-TTS (SSML prosódico)."""

import asyncio
from pathlib import Path

import edge_tts

from src.errors import ProviderCallError
from src.ports.tts_port import SynthesizedTurnAudio

DEFAULT_VOICE_MAP: dict[tuple[str, str], str] = {
    ("pt-BR", "intelectual"): "pt-BR-AntonioNeural",
    ("pt-BR", "ira"): "pt-BR-FranciscaNeural",
    ("pt-BR", "caotico"): "pt-BR-ThalitaMultilingualNeural",
    ("en-US", "intelectual"): "en-US-AndrewNeural",
    ("en-US", "ira"): "en-US-GuyNeural",
    ("en-US", "caotico"): "en-US-AvaNeural",
}

class EdgeTTSConnector:
    """Sintetiza falas gratuitamente aplicando `rate` e `pitch` por personagem."""

    def __init__(
        self,
        voice_map: dict[tuple[str, str], str] | None = None,
        timeout_seconds: float = 25.0,
    ) -> None:
        self.provider_name = "edge_tts"
        self.voice_map = voice_map or DEFAULT_VOICE_MAP
        self.timeout_seconds = timeout_seconds

    def resolve_voice_id(self, locale: str, speaker: str) -> str:
        """Retorna o `voice_id` configurado para o par `(locale, speaker)`."""
        voice_id = self.voice_map.get((locale, speaker))
        if voice_id is None:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"No voice mapped for locale='{locale}', speaker='{speaker}'.",
            )
        return voice_id

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_rate: str,
        tts_pitch: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        """Gera arquivo de áudio bruto via Edge-TTS com timeout rígido."""
        voice_id = self.resolve_voice_id(locale, speaker)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        async def _save() -> None:
            communicator = edge_tts.Communicate(
                text=text,
                voice=voice_id,
                rate=tts_rate,
                pitch=tts_pitch,
            )
            await asyncio.wait_for(
                communicator.save(str(output_path)),
                timeout=self.timeout_seconds,
            )

        try:
            asyncio.run(_save())
        except Exception as tts_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Edge-TTS synthesis failed: {tts_error}",
            ) from tts_error

        return SynthesizedTurnAudio(
            raw_audio_path=output_path,
            provider_name=self.provider_name,
            voice_id=voice_id,
            characters_consumed=len(text),
            cost_micros=0,
        )