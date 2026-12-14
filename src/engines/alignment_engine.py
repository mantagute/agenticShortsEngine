"""Engine CPU para alinhamento proporcional, offsets determinísticos e `.ass`."""

from dataclasses import dataclass
from pathlib import Path

from src.ports.asr_port import AlignedWord, TurnAlignment

# Cores no formato ASS (&H00BBGGRR — azul/verde/vermelho invertidos!)
SPEAKER_ASS_COLORS: dict[str, str] = {
    "intelectual": "&H004FD7FF",  # Dourado/amarelo corporativo
    "ira": "&H004B4BFF",          # Vermelho vibrante
    "caotico": "&H007BFF6B",      # Verde-neon caotico
}

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: intelectual,Arial,74,&H004FD7FF,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1
Style: ira,Arial,74,&H004B4BFF,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1
Style: caotico,Arial,74,&H007BFF6B,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

@dataclass(frozen=True)
class ScheduledTurn:
    """Um turno posicionado na timeline absoluta do episódio (em milissegundos)."""

    turn_index: int
    speaker: str
    audio_path: Path
    start_ms: int
    end_ms: int
    duration_ms: int
    words: list[AlignedWord]

class ProportionalASREngine:
    """Fallback local infinito de `ASRProvider` baseado no peso de caracteres."""

    def __init__(self) -> None:
        self.provider_name = "local_proportional_asr"

    def align_turn(
        self,
        wav_path: Path,
        expected_text: str,
        locale: str,
        duration_ms: int,
    ) -> TurnAlignment:
        """Distribui `duration_ms` proporcionalmente ao tamanho de cada palavra."""
        del wav_path, locale
        tokens = [token for token in expected_text.split() if token.strip()]
        if not tokens:
            return TurnAlignment(words=[], provider_name=self.provider_name, cost_micros=0)

        weights = [max(2, len(token)) for token in tokens]
        total_weight = sum(weights)
        cursor_ms = 0
        aligned: list[AlignedWord] = []

        for idx, (token, weight) in enumerate(zip(tokens, weights, strict=True)):
            if idx == len(tokens) - 1:
                word_end_ms = duration_ms
            else:
                word_duration = max(40, round(duration_ms * (weight / total_weight)))
                word_end_ms = min(duration_ms, cursor_ms + word_duration)
            aligned.append(AlignedWord(word=token, start_ms=cursor_ms, end_ms=word_end_ms))
            cursor_ms = word_end_ms

        return TurnAlignment(words=aligned, provider_name=self.provider_name, cost_micros=0)

def compute_timeline_offsets(
    durations_ms: list[int],
    interrupts_prev_ms: list[int],
) -> list[tuple[int, int]]:
    """Calcula pares `(start_ms, end_ms)` determinísticos aplicando sobreposições.

    Aplica clamp (`overlap <= prev_duration // 2`) para impedir que uma
    interrupção longa demais faça o turno atual começar antes da metade do anterior.
    """
    if len(durations_ms) != len(interrupts_prev_ms):
        raise ValueError("durations_ms and interrupts_prev_ms must have equal lengths.")

    timeline: list[tuple[int, int]] = []
    for idx, (duration_ms, interrupt_ms) in enumerate(
        zip(durations_ms, interrupts_prev_ms, strict=True)
    ):
        if idx == 0:
            start_ms = 0
        else:
            prev_start, prev_end = timeline[idx - 1]
            prev_duration = prev_end - prev_start
            safe_overlap = min(max(0, interrupt_ms), prev_duration // 2)
            start_ms = max(0, prev_end - safe_overlap)
        timeline.append((start_ms, start_ms + duration_ms))
    return timeline

def compute_timeline_offsets(
    durations_ms: list[int],
    interrupts_prev_ms: list[int],
) -> list[tuple[int, int]]:
    """Calcula pares `(start_ms, end_ms)` determinísticos aplicando sobreposições.

    Aplica clamp (`overlap <= prev_duration // 2`) para impedir que uma
    interrupção longa demais faça o turno atual começar antes da metade do anterior.
    """
    if len(durations_ms) != len(interrupts_prev_ms):
        raise ValueError("durations_ms and interrupts_prev_ms must have equal lengths.")

    timeline: list[tuple[int, int]] = []
    for idx, (duration_ms, interrupt_ms) in enumerate(
        zip(durations_ms, interrupts_prev_ms, strict=True)
    ):
        if idx == 0:
            start_ms = 0
        else:
            prev_start, prev_end = timeline[idx - 1]
            prev_duration = prev_end - prev_start
            safe_overlap = min(max(0, interrupt_ms), prev_duration // 2)
            start_ms = max(0, prev_end - safe_overlap)
        timeline.append((start_ms, start_ms + duration_ms))
    return timeline

def format_ass_timestamp(milliseconds: int) -> str:
    """Converte milissegundos para o formato ASS `H:MM:SS.cc` (centésimos)."""
    total_cs = max(0, round(milliseconds / 10))
    cs = total_cs % 100
    total_seconds = total_cs // 100
    seconds = total_seconds % 60
    minutes = (total_seconds // 60) % 60
    hours = total_seconds // 3600
    return f"{hours}:{minutes:02d}:{seconds:02d}.{cs:02d}"

def generate_ass_subtitles(
    scheduled_turns: list[ScheduledTurn],
    output_ass_path: Path,
    words_per_caption: int = 3,
) -> Path:
    """Desloca os timestamps pré-mix por `start_ms` e grava o arquivo `.ass`."""
    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    dialogue_lines: list[str] = []

    for turn in scheduled_turns:
        style_name = turn.speaker if turn.speaker in SPEAKER_ASS_COLORS else "intelectual"
        words = turn.words
        for offset in range(0, len(words), words_per_caption):
            chunk = words[offset : offset + words_per_caption]
            abs_start = turn.start_ms + chunk[0].start_ms
            abs_end = max(abs_start + 80, turn.start_ms + chunk[-1].end_ms)
            caption_text = " ".join(item.word for item in chunk).replace("\n", " ")
            dialogue_lines.append(
                f"Dialogue: 0,{format_ass_timestamp(abs_start)},"
                f"{format_ass_timestamp(abs_end)},{style_name},,0,0,0,,{caption_text}"
            )

    output_ass_path.write_text(
        ASS_HEADER + "\n".join(dialogue_lines) + "\n",
        encoding="utf-8",
    )
    return output_ass_path