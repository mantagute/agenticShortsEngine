"""Engine CPU para alinhamento proporcional, reconciliação ASR, offsets e `.ass`."""

import difflib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from src.ports.asr_port import AlignedWord, TurnAlignment

# Cores no formato ASS (&H00BBGGRR — azul/verde/vermelho invertidos!)
SPEAKER_ASS_COLORS: dict[str, str] = {
    "intelectual": "&H004FD7FF",  # Dourado/amarelo corporativo
    "ira": "&H004B4BFF",          # Vermelho vibrante
    "caotico": "&H007BFF6B",      # Verde-neon caotico
}

ASS_HEADER = (
    "[Script Info]\n"
    "ScriptType: v4.00+\n"
    "PlayResX: 1080\n"
    "PlayResY: 1920\n"
    "WrapStyle: 2\n"
    "\n"
    "[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, "
    "Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    "Style: intelectual,Arial,74,&H004FD7FF,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1\n"
    "Style: ira,Arial,74,&H004B4BFF,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1\n"
    "Style: caotico,Arial,74,&H007BFF6B,&H00000000,&H80000000,-1,1,6,2,2,80,80,420,1\n"
    "\n"
    "[Events]\n"
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
)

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
        """Identifica o engine como provedor local determinístico de fallback."""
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


def _normalize_token(token: str) -> str:
    """Normaliza palavra removendo acentos, caixa e pontuação para matching ASR."""
    decomposed = unicodedata.normalize("NFKD", token)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in without_marks.lower() if ch.isalnum())


def _distribute_span_proportionally(
    tokens: list[str],
    start_ms: int,
    end_ms: int,
) -> list[tuple[int, int]]:
    """Distribui `[start_ms, end_ms]` entre `tokens` pelo peso de caracteres."""
    count = len(tokens)
    if count == 0:
        return []

    safe_start = max(0, start_ms)
    safe_end = max(safe_start + count, end_ms)
    total_span = safe_end - safe_start
    weights = [max(2, len(token)) for token in tokens]
    total_weight = sum(weights)

    spans: list[tuple[int, int]] = []
    cursor_ms = safe_start
    for idx, weight in enumerate(weights):
        remaining = count - idx - 1
        if idx == count - 1:
            word_end_ms = safe_end
        else:
            raw_dur = max(1, round(total_span * (weight / total_weight)))
            max_allowed_end = safe_end - remaining
            word_end_ms = min(max_allowed_end, max(cursor_ms + 1, cursor_ms + raw_dur))
        spans.append((cursor_ms, word_end_ms))
        cursor_ms = word_end_ms
    return spans


def reconcile_words_with_script(
    asr_words: list[AlignedWord],
    expected_text: str,
    duration_ms: int,
) -> list[AlignedWord]:
    """Reconcilia timestamps do ASR com o texto canônico do roteiro (zero typos)."""
    script_tokens = [tok for tok in expected_text.split() if tok.strip()]
    if not script_tokens:
        return asr_words
    if not asr_words:
        return (
            ProportionalASREngine()
            .align_turn(Path("."), expected_text, "", max(len(script_tokens), duration_ms))
            .words
        )

    script_norms = [_normalize_token(tok) for tok in script_tokens]
    asr_norms = [_normalize_token(item.word) for item in asr_words]
    matcher = difflib.SequenceMatcher(a=script_norms, b=asr_norms, autojunk=False)

    # Pass 1: ancora matches exatos (`equal`) e redistribui substituições (`replace`).
    slots: list[tuple[int, int] | None] = [None] * len(script_tokens)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for script_idx, asr_idx in zip(range(i1, i2), range(j1, j2), strict=True):
                asr_item = asr_words[asr_idx]
                slots[script_idx] = (
                    max(0, asr_item.start_ms),
                    max(max(0, asr_item.start_ms) + 1, asr_item.end_ms),
                )
        elif tag == "replace":
            span_start = max(0, asr_words[j1].start_ms)
            span_end = max(span_start + 1, asr_words[j2 - 1].end_ms)
            distributed = _distribute_span_proportionally(
                script_tokens[i1:i2],
                span_start,
                span_end,
            )
            for offset, span in enumerate(distributed):
                slots[i1 + offset] = span
        # `insert`: descarta alucinações extras do ASR.
        # `delete`: mantém `None` para interpolação no Pass 2.

    # Pass 2: interpola palavras engolidas pelo ASR entre os vizinhos ancorados.
    idx = 0
    total_tokens = len(script_tokens)
    while idx < total_tokens:
        if slots[idx] is not None:
            idx += 1
            continue
        run_start = idx
        while idx < total_tokens and slots[idx] is None:
            idx += 1
        run_end = idx
        count = run_end - run_start

        prev_slot = slots[run_start - 1] if run_start > 0 else None
        next_slot = slots[run_end] if run_end < total_tokens else None
        left_ms = prev_slot[1] if prev_slot is not None else 0
        if next_slot is not None:
            right_ms = next_slot[0]
        else:
            right_ms = max(duration_ms, left_ms + 40 * count)

        if right_ms <= left_ms:
            if next_slot is None:
                right_ms = max(duration_ms, left_ms + 40 * count)
            else:
                right_ms = left_ms + 40 * count

        distributed = _distribute_span_proportionally(
            script_tokens[run_start:run_end],
            left_ms,
            right_ms,
        )
        for offset, span in enumerate(distributed):
            slots[run_start + offset] = span

    # Pass 3: garante monotonicidade estrita (`start >= 0`, `end >= start + 1`).
    reconciled: list[AlignedWord] = []
    prev_end_ms = 0
    for token, slot in zip(script_tokens, slots, strict=True):
        raw_start, raw_end = slot if slot is not None else (prev_end_ms, prev_end_ms + 40)
        start_ms = max(0, max(prev_end_ms, raw_start))
        end_ms = max(start_ms + 1, raw_end)
        reconciled.append(AlignedWord(word=token, start_ms=start_ms, end_ms=end_ms))
        prev_end_ms = end_ms

    return reconciled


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