"""Contrato abstrato (`Protocol`) para alinhamento palavra-a-palavra (ASR)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class AlignedWord:
    """Uma palavra alinhada no tempo relativo (ms) dentro do WAV do turno."""

    word: str
    start_ms: int
    end_ms: int

@dataclass(frozen=True)
class TurnAlignment:
    """Resultado normalizado de alinhamento devolvido por qualquer `ASRProvider`."""

    words: list[AlignedWord]
    provider_name: str
    cost_micros: int

class ASRProvider(Protocol):
    """Interface plugável de ASR pré-mix (Groq Whisper, faster-whisper ou local)."""

    provider_name: str

    def align_turn(
        self,
        wav_path: Path,
        expected_text: str,
        locale: str,
        duration_ms: int,
    ) -> TurnAlignment:
        """Retorna timestamps relativos por palavra para o WAV isolado de 1 turno."""
        ...