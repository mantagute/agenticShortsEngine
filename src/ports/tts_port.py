"""Contrato abstrato (`Protocol`) para provedores de síntese de voz (TTS)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class SynthesizedTurnAudio:
    """Resultado bruto devolvido por um `TTSProvider` antes do pós-processamento."""

    raw_audio_path: Path
    provider_name: str
    voice_id: str
    characters_consumed: int
    cost_micros: int

class TTSProvider(Protocol):
    """Interface plugável de TTS (Edge-TTS gratuito, Kokoro ou Piper local).

    Regra da RFC-0001: a escolha/fallback de `TTSProvider` vale sempre para o
    episódio inteiro, nunca trocando de provedor no meio dos turnos.
    """

    provider_name: str

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_rate: str,
        tts_pitch: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        """Sintetiza `text` com perfil prosódico (`rate`/`pitch`) em `output_path`."""
        ...