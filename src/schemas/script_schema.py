"""Schema Pydantic v2 (validador neuro-simbólico) para roteiros de Shorts.

Enjaula a saída probabilística do LLM garantindo ritmo de retenção (6–10 turnos,
120–160 palavras totais, <= 22 palavras por turno), presença do trio completo,
emoções válidas para o Asset Pack 3D e ausência de clichês proibidos.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SpeakerId = Literal["intelectual", "ira", "caotico"]
EmotionId = Literal["neutro", "falando", "indignado", "desprezo", "chocado"]
SfxId = Literal["vine_boom", "sigh", "record_scratch", "coffee_sip"]
NarrativeMode = Literal["parallel_worlds", "shared_location"]
VeoTransitionType = Literal["jump_cut", "extend_scene", "reverse_angle"]

MIN_VEO_TOTAL_SECONDS = 60
REQUIRED_SPEAKERS = {"intelectual", "ira", "caotico"}
MIN_TOTAL_WORDS = 120
MAX_TOTAL_WORDS = 160
MAX_WORDS_PER_TURN = 22
MIN_ACTIVE_INTERRUPTIONS = 2
MAX_ROAST_NICKNAMES_PER_EPISODE = 2
PARROT_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "to",
        "in",
        "is",
        "are",
        "for",
        "that",
        "this",
        "on",
        "at",
        "it",
        "my",
        "your",
        "o",
        "os",
        "as",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "que",
        "e",
        "um",
        "uma",
        "para",
        "por",
        "com",
        "se",
    }
)
OPENING_PROFANITY_BLACKLIST = (
    "caralho",
    "porra",
    "puta",
    "foda-se",
    "buceta",
    "fuck",
    "fucking",
    "shit",
    "bitch",
)

def _contains_phrase(text_lower: str, phrase: str) -> bool:
    """Verifica ocorrência da frase respeitando fronteiras de palavra."""
    cleaned = phrase.strip().lower()
    if not cleaned:
        return False
    pattern = rf"(?<!\w){re.escape(cleaned)}(?!\w)"
    return re.search(pattern, text_lower) is not None


def _tokenize_words(text: str) -> list[str]:
    """Extrai tokens alfanuméricos/acentuados em minúsculas para detecção de eco."""
    return re.findall(r"[a-z0-9à-ÿ]+", text.lower())


def _is_parrot_content_word(word: str) -> bool:
    """Identifica palavras de conteúdo (>=4 chars e fora das stopwords)."""
    return len(word) >= 4 and word not in PARROT_STOPWORDS


class ReactionCutawaySchema(BaseModel):
    """Corte silencioso de reação (0,4s–1,2s) para quebrar monotonia visual."""

    model_config = ConfigDict(extra="forbid")

    speaker: SpeakerId
    emotion: EmotionId
    duration_ms: int = Field(..., ge=400, le=1200)


class VeoShotSchema(BaseModel):
    """Tomada cinematográfica 9:16 pronta para colar no Gemini / Google Flow (Veo 3)."""

    model_config = ConfigDict(extra="forbid")

    shot_index: int = Field(..., ge=0)
    turn_index: int = Field(..., ge=0)
    speaker: SpeakerId
    duration_seconds: int = Field(default=8, ge=5, le=12)
    aspect_ratio: Literal["9:16"] = "9:16"
    transition_type: VeoTransitionType = "jump_cut"
    reference_ingredients: list[SpeakerId] = Field(..., min_length=1, max_length=3)
    scene_setting: str = Field(..., min_length=6, max_length=280)
    physical_action: str = Field(..., min_length=6, max_length=280)
    spoken_dialogue: str = Field(..., min_length=3, max_length=240)
    veo_prompt: str = Field(..., min_length=40, max_length=2000)


class ScriptTurnSchema(BaseModel):
    """Um turno de fala individual com metadados de direção de áudio, cena e câmera."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(..., ge=0)
    speaker: SpeakerId
    emotion: EmotionId
    tts_style: str = Field(..., min_length=3, max_length=120)
    text: str = Field(..., min_length=3, max_length=220)
    interrupt_prev_ms: int = Field(default=0, ge=0, le=400)
    camera_shot: Literal["closeup", "medium", "split"] = "closeup"
    reaction_cutaway: ReactionCutawaySchema | None = None
    sfx: SfxId | None = None
    scene_setting: str | None = Field(default=None, min_length=6, max_length=280)
    physical_action: str | None = Field(default=None, min_length=6, max_length=280)

    @property
    def word_count(self) -> int:
        """Conta palavras reais da fala separadas por espaço em branco."""
        return len(self.text.split())

class EpisodeScriptSchema(BaseModel):
    """Contrato completo validado pela Sala de Roteiro antes de gravar no banco."""

    model_config = ConfigDict(extra="forbid")

    headline_card: str = Field(..., min_length=8, max_length=160)
    youtube_title: str | None = Field(default=None, min_length=8, max_length=90)
    engagement_cta: str | None = Field(default=None, min_length=8, max_length=140)
    bgm_mood: str = Field(..., min_length=3, max_length=64)
    turns: list[ScriptTurnSchema] = Field(..., min_length=6, max_length=10)
    catchphrases_used: list[str] = Field(default_factory=list, max_length=6)
    callback_ref: str | None = Field(default=None, max_length=160)
    narrative_mode: NarrativeMode | None = Field(default=None)
    part_number: Literal[1, 2] | None = Field(default=1)
    cliffhanger_hook: str | None = Field(default=None, min_length=6, max_length=240)
    loop_bridge: str | None = Field(default=None, min_length=6, max_length=240)
    veo_location_prompt: str | None = Field(default=None, max_length=1200)
    veo_shots: list[VeoShotSchema] = Field(default_factory=list, max_length=12)

    @property
    def total_words(self) -> int:
        """Retorna a soma total de palavras de todos os turnos do episódio."""
        return sum(turn.word_count for turn in self.turns)

    @property
    def estimated_veo_duration_seconds(self) -> int:
        """Soma a duração estimada (em segundos) de todas as tomadas Veo."""
        return sum(shot.duration_seconds for shot in self.veo_shots)

    @model_validator(mode="after")
    def validate_pacing_and_cast(self) -> "EpisodeScriptSchema":
        """Valida ritmo de Shorts, índices sequenciais e participação do trio."""
        for expected_index, turn in enumerate(self.turns):
            if turn.index != expected_index:
                raise ValueError(
                    f"Turn at position {expected_index} has index={turn.index}; "
                    f"expected sequential index {expected_index}."
                )
            if turn.word_count > MAX_WORDS_PER_TURN:
                raise ValueError(
                    f"Turn {turn.index} ({turn.speaker}) has {turn.word_count} words; "
                    f"maximum allowed per turn is {MAX_WORDS_PER_TURN}."
                )

        if self.turns[0].interrupt_prev_ms != 0:
            raise ValueError("Turn 0 must have interrupt_prev_ms=0.")

        if not (MIN_TOTAL_WORDS <= self.total_words <= MAX_TOTAL_WORDS):
            if self.total_words < MIN_TOTAL_WORDS:
                missing = 140 - self.total_words
                hint = f"ADD ~{missing} words (use 8 or 9 turns with 16-19 words per turn)"
            else:
                excess = self.total_words - 140
                hint = f"REMOVE ~{excess} words (keep turns concise around 16-18 words)"
            raise ValueError(
                f"Total word count is {self.total_words}; "
                f"must be between {MIN_TOTAL_WORDS} and {MAX_TOTAL_WORDS} words. {hint}."
            )

        present_speakers = {turn.speaker for turn in self.turns}
        missing_speakers = REQUIRED_SPEAKERS - present_speakers
        if missing_speakers:
            missing_list = ", ".join(sorted(missing_speakers))
            raise ValueError(f"All 3 cast members must speak; missing: {missing_list}.")

        for expected_index in range(1, len(self.turns)):
            turn = self.turns[expected_index]
            if turn.speaker == self.turns[expected_index - 1].speaker:
                raise ValueError(
                    f"Turn {turn.index} repeats speaker '{turn.speaker}' consecutively; "
                    "alternate speakers on every turn (never two turns in a row by the "
                    "same speaker)."
                )

        active_interruptions = sum(
            1 for turn in self.turns[1:] if turn.interrupt_prev_ms >= 80
        )
        if active_interruptions < MIN_ACTIVE_INTERRUPTIONS:
            raise ValueError(
                f"Only {active_interruptions} turns have interrupt_prev_ms >= 80; "
                f"include at least {MIN_ACTIVE_INTERRUPTIONS} interruptions (120-240ms)."
            )

        return self

    def find_forbidden_cliches(self, forbidden_cliches: list[str]) -> list[str]:
        """Retorna clichês proibidos encontrados nas falas (case-insensitive)."""
        full_dialogue = " ".join(turn.text.lower() for turn in self.turns)
        return [cliche for cliche in forbidden_cliches if cliche.lower() in full_dialogue]

    def find_invalid_persona_emotions(
        self,
        allowed_emotions_by_speaker: dict[str, list[str]],
    ) -> list[str]:
        """Retorna violações caso um personagem use emoção fora do seu YAML."""
        violations: list[str] = []
        for turn in self.turns:
            allowed = allowed_emotions_by_speaker.get(turn.speaker, [])
            if allowed and turn.emotion not in allowed:
                violations.append(
                    f"Turn {turn.index}: speaker '{turn.speaker}' cannot use "
                    f"emotion '{turn.emotion}' (allowed: {allowed})."
                )
        return violations

    def find_opening_profanity(self) -> list[str]:
        """Detecta palavrões pesados nos 2 primeiros turnos (janela Ad-Friendly)."""
        opening_text = " ".join(turn.text.lower() for turn in self.turns[:2])
        return [word for word in OPENING_PROFANITY_BLACKLIST if word in opening_text]

    def find_self_reference_violations(
        self,
        display_names_by_speaker: dict[str, str],
        roast_nicknames_by_speaker: dict[str, list[str]],
    ) -> list[str]:
        """Detecta quando um personagem usa o próprio nome ou o próprio estereótipo."""
        violations: list[str] = []
        for turn in self.turns:
            text_lower = turn.text.lower()
            for nickname in roast_nicknames_by_speaker.get(turn.speaker, []):
                if _contains_phrase(text_lower, nickname):
                    violations.append(
                        f"Turn {turn.index}: speaker '{turn.speaker}' used their OWN "
                        f"roast nickname '{nickname}'. Characters must NEVER call "
                        "themselves by their own stereotype — only OTHER speakers may "
                        "tease them with it."
                    )

            own_name = display_names_by_speaker.get(turn.speaker, "")
            if own_name and _contains_phrase(text_lower, own_name):
                violations.append(
                    f"Turn {turn.index}: speaker '{turn.speaker}' said their OWN "
                    f"display_name '{own_name}'. Address OTHER speakers by name instead."
                )

        return violations

    def find_excessive_roasts(
        self,
        roast_nicknames_by_speaker: dict[str, list[str]],
        max_total_roasts: int = MAX_ROAST_NICKNAMES_PER_EPISODE,
    ) -> list[str]:
        """Impede que o episódio vire troca repetitiva de ofensas entre o elenco."""
        matched: list[str] = []
        for turn in self.turns:
            text_lower = turn.text.lower()
            seen_in_turn: set[str] = set()
            for target_speaker, nicknames in roast_nicknames_by_speaker.items():
                if target_speaker == turn.speaker:
                    continue
                for nickname in nicknames:
                    nick_key = nickname.strip().lower()
                    if nick_key in seen_in_turn:
                        continue
                    if _contains_phrase(text_lower, nickname):
                        seen_in_turn.add(nick_key)
                        matched.append(
                            f"turn {turn.index} ({turn.speaker}->{target_speaker}: '{nickname}')"
                        )

        if len(matched) > max_total_roasts:
            return [
                f"Too many roast nicknames ({len(matched)} > max {max_total_roasts}): "
                f"{', '.join(matched)}. Keep banter substantive and reserve at most "
                f"1-{max_total_roasts} teasing nicknames for a mid-debate pivot hook "
                "or the final punchline."
            ]

        return []

    def find_adjacent_parroting_violations(
        self,
        max_allowed_echoes: int = 1,
    ) -> list[str]:
        """Detecta turnos adjacentes que repetem trechos literais da fala anterior."""
        echoes: list[str] = []
        for idx in range(1, len(self.turns)):
            prev_tokens = _tokenize_words(self.turns[idx - 1].text)
            curr_tokens = _tokenize_words(self.turns[idx].text)

            prev_trigrams = {
                tuple(prev_tokens[pos : pos + 3])
                for pos in range(max(0, len(prev_tokens) - 2))
            }
            prev_bigrams = {
                tuple(prev_tokens[pos : pos + 2])
                for pos in range(max(0, len(prev_tokens) - 1))
            }

            echoed_phrase: str | None = None
            for pos in range(max(0, len(curr_tokens) - 2)):
                trigram = tuple(curr_tokens[pos : pos + 3])
                content_hits = sum(1 for word in trigram if _is_parrot_content_word(word))
                if content_hits >= 2 and trigram in prev_trigrams:
                    echoed_phrase = " ".join(trigram)
                    break

            if echoed_phrase is None:
                opening_tokens = curr_tokens[:5]
                for pos in range(max(0, len(opening_tokens) - 1)):
                    bigram = tuple(opening_tokens[pos : pos + 2])
                    if (
                        all(_is_parrot_content_word(word) for word in bigram)
                        and bigram in prev_bigrams
                    ):
                        echoed_phrase = " ".join(bigram)
                        break

            if echoed_phrase is not None:
                echoes.append(f"turn {idx} echoed '{echoed_phrase}' from turn {idx - 1}")

        if len(echoes) > max_allowed_echoes:
            return [
                f"Too much adjacent parroting ({len(echoes)} > max {max_allowed_echoes}): "
                f"{'; '.join(echoes)}. React to the MEANING with fresh phrasing instead "
                "of repeating phrases from the previous turn."
            ]

        return []

    def find_veo_shot_violations(
        self,
        min_total_seconds: int = MIN_VEO_TOTAL_SECONDS,
    ) -> list[str]:
        """Valida sequência, trava de 60s+ (TikTok) e ausência de música nos prompts Veo."""
        if not self.veo_shots:
            return ["No veo_shots compiled yet."]

        violations: list[str] = []
        for expected_idx, shot in enumerate(self.veo_shots):
            if shot.shot_index != expected_idx:
                violations.append(
                    f"Veo shot at position {expected_idx} has shot_index={shot.shot_index}."
                )
            prompt_lower = shot.veo_prompt.lower()
            if "9:16" not in prompt_lower:
                violations.append(f"Veo shot {shot.shot_index} prompt is missing '9:16' format.")
            if "no background music" not in prompt_lower:
                violations.append(
                    f"Veo shot {shot.shot_index} prompt is missing 'no background music' lock."
                )

        total_seconds = self.estimated_veo_duration_seconds
        if total_seconds < min_total_seconds:
            violations.append(
                f"Total Veo duration is {total_seconds}s; minimum is {min_total_seconds}s "
                "for TikTok Creator Rewards monetization."
            )

        return violations