"""Compilador determinístico de prompts Veo 3 / Google Flow (9:16, 60s+).

Traduz um `EpisodeScriptSchema` em uma lista ordenada de tomadas `VeoShotSchema`
com bíblia visual e vocal consistente para os personagens (`Enzo/Sol/Carlão` ou
`Brad/River/Steve`), âncora visual explícita em `Dialogue:` (evitando troca de
vozes no two-shot), trava rígida de cenário único (`shared_location`),
higienização de `scene_setting`/`physical_action` em inglês e áudio sem música.
"""

import math
import re
from dataclasses import dataclass

from src.schemas.script_schema import (
    EpisodeScriptSchema,
    SpeakerId,
    VeoShotSchema,
    VeoTransitionType,
)

ALL_CAST: tuple[SpeakerId, ...] = ("intelectual", "ira", "caotico")

SILENT_LISTENER_POSTURES: tuple[str, ...] = (
    "leaning slightly forward with relaxed hands, listening intently with eyes and eyebrows, "
    "mouth closed",
    "hands relaxed at their sides, tilting their head skeptically and reacting only with eyes "
    "and eyebrows, mouth closed",
    "resting one hand thoughtfully near their chin, watching in quiet disbelief with mouth "
    "closed",
    "shoulders angled naturally toward the speaker, reacting subtly with raised eyebrows and "
    "mouth closed",
)

SPEAKER_EXPRESSIVE_GESTURES: tuple[str, ...] = (
    "gesturing expressively with open hands while leaning slightly forward",
    "raising one hand emphatically with animated eyebrows and confident posture",
    "tilting their head with a wry half-shrug and natural conversational hand gestures",
    "leaning in with sharp comedic timing and calm, expressive hand movements",
)

DEFAULT_SHARED_LOCATIONS: dict[str, str] = {
    "pt-BR": (
        "Everyday Brazilian neighborhood supermarket beverage aisle under bright fluorescent "
        "lights, metal shopping cart and stocked shelves softly blurred behind, authentic local "
        "details, clean top headroom"
    ),
    "en-US": (
        "Everyday American neighborhood grocery store aisle under bright overhead lights, "
        "metal shopping cart and stocked shelves softly blurred behind, authentic local "
        "details, clean top headroom"
    ),
}

# Detecta palavras inequivocamente em português (permite nomes próprios como "São Paulo" / "café").
_NON_ENGLISH_ACTION_RE = re.compile(
    r"\b(?:com|para|pelo|pela|numa|nesta|nesse|sobre|entre|enquanto|quando|"
    r"olha|aponta|segura|bate|cruza|cospe|puxa|ergue|balanca|limpa|apoia|agarra|"
    r"despeja|toma|sorri|gargalha|boteco|letreiro|piscando|colete|camisa|sarja|"
    r"batata|saleiro|amendoim|copo|guardanapo|caneta|cadeira|mesa|chope|balcao|"
    r"ao\s+entardecer|ao\s+fundo|frente|mao|maos|bracos|olhos|cabeca|"
    r"colega|boca|dedo|tela|celular|garrafa|prato|travessa|conteudo|meio|"
    r"ajeita|balança|braços|cabeça|mão|mãos|conteúdo|balcão)\b",
    re.IGNORECASE,
)

# Rejeita composições multi-painel (`split-screen`, `collage`, etc.) em `scene_setting`.
_INVALID_SETTING_COMPOSITION_RE = re.compile(
    r"\b(?:split[\s-]?screen|side[\s-]?by[\s-]?side|collage|diptych|montage|"
    r"grid\s+of|divided\s+(?:screen|frame|into\s+two)|"
    r"inside\s+(?:a\s+|the\s+|[\w']+s\s+)?(?:car|sedan|suv|truck|cab|taxi|vehicle))\b",
    re.IGNORECASE,
)

# Remove frases que conflitam com `no signs` ou forçam o Veo a reiluminar o cenário.
_CONFLICTING_SIGN_RE = re.compile(
    r",?\s*(?:with|featuring|and)?\s*(?:a\s+)?(?:flickering|flashing|blinking|glowing)?\s*"
    r"(?:neon\s+signs?|flashing\s+signs?|letreiro\s+neon(?:\s+piscando)?|billboards?)\s*"
    r"(?:in\s+the\s+background|behind|overhead|ao\s+fundo)?",
    re.IGNORECASE,
)

# Evita ações que contradizem a Character Sheet, bloqueiam a boca ou inventam props/móveis.
_CONFLICTING_ACTION_TERMS_RE = re.compile(
    r"\b(?:patagonia|fleece|sarja|camisa|colete|vest|jacket|shirt|turtleneck|corduroy|"
    r"burrito|fries|batata|saleiro|salt\s+shaker|peanut|amendoim|avocado|toast|ketchup|"
    r"hot\s+sauce|fork|garfo|plate|travessa|shaker|napkin|guardanapo|bill|receipt|"
    r"across\s+the\s+screen|split[\s-]?screen|"
    r"sip|sips|sipping|drink|drinks|drinking|eat|eats|eating|bite|bites|biting|"
    r"chew|chews|chewing|swallow|cough|yawn|laugh|laughs|laughing|laughter|"
    r"giggle|chuckle|snicker|cackle|"
    r"gaming\s+chair|chair|sofa|couch|bed|desk|table|counter|bowl|cereal|bottle|"
    r"water|glass|mug|cup|coffee|latte|matcha|beer|wine|cocktail|coaster|"
    r"smartphone|phone|laptop|tablet|screen|monitor|video\s+frame|portrait|mirror|"
    r"sunglasses|helmet|backpack|"
    r"extinguisher|dryer|toaster|tongs|pastry|pastries|bagel|cord|cable|plug|hose|"
    r"clipboard|wallet|cash|coins|broom|mop|bucket|smoke|smoking|sparks|flame|"
    r"dashboard|steering\s+wheel)\b",
    re.IGNORECASE,
)

# Apelidos de provocações das personas (espelha `config/personas/*.yaml`) para resolver ouvinte.
PEER_ROAST_NICKNAMES: dict[str, dict[SpeakerId, tuple[str, ...]]] = {
    "pt-BR": {
        "intelectual": (
            "ceo de mei",
            "playboy de colete",
            "coach de linkedin",
            "herdeiro de startup",
        ),
        "ira": (
            "militante de ecobag",
            "colunista de sarau",
            "fiscal de boleto",
            "palestrinha de humanas",
        ),
        "caotico": (
            "afegão médio",
            "afegao medio",
            "clt cansado",
            "guerreiro do busão",
            "guerreiro do busao",
            "gênio do atalho",
            "genio do atalho",
        ),
    },
    "en-US": {
        "intelectual": (
            "trust-fund founder",
            "patagonia vest bro",
            "linkedin lunatic",
            "podcast bro",
        ),
        "ira": (
            "tote-bag activist",
            "brooklyn essay bro",
            "doomscroll philosopher",
            "coffee-shop lecturer",
        ),
        "caotico": (
            "average joe",
            "9-to-5 npc",
            "bare-minimum legend",
            "shortcut strategist",
        ),
    },
}

# Guia fonético positivo para siglas/jargões em falas `pt-BR` (evita "Ceéu" para CEO).
PT_BR_ACRONYM_PRONUNCIATIONS: dict[str, str] = {
    "CEO": '"see-ee-oh"',
    "AI": '"ay-eye"',
    "IA": '"ee-ah"',
    "CLT": '"seh-eh-lee-teh"',
    "PJ": '"peh-zhoh-tah"',
    "MEI": '"may"',
    "KPI": '"kay-pee-eye"',
    "ROI": '"hoy"',
    "IPO": '"eye-pee-oh"',
    "MVP": '"em-vee-pee"',
    "B2B": '"bee-too-bee"',
    "SaaS": '"sass"',
}


@dataclass(frozen=True)
class VeoCharacterProfile:
    """Assinatura visual, vocal e de mundo físico de cada persona no Veo 3."""

    display_name: str
    short_visual_anchor: str
    visual_traits: str
    vocal_signature: str
    default_setting: str
    default_action: str


VEO_CHARACTER_BIBLE: dict[str, dict[SpeakerId, VeoCharacterProfile]] = {
    "pt-BR": {
        "intelectual": VeoCharacterProfile(
            display_name="Enzo",
            short_visual_anchor="the man in tortoiseshell glasses and a navy puffer vest",
            visual_traits=(
                "Pixar-style 3D young Brazilian finance bro with swept-back brown hair, "
                "tortoiseshell glasses, light blue button-down shirt under a navy quilted "
                "puffer vest, confident smug half-smile"
            ),
            vocal_signature=(
                "crisp upbeat young Brazilian male voice with smooth Faria Lima corporate "
                "cadence"
            ),
            default_setting=(
                "Sleek glass-walled Faria Lima coworking cafe overlooking São Paulo skyscrapers "
                "at golden hour, softly blurred background with clean top headroom"
            ),
            default_action=(
                "gesturing smoothly with open hands while pitching confidently with a smug "
                "half-smile"
            ),
        ),
        "ira": VeoCharacterProfile(
            display_name="Sol",
            short_visual_anchor=(
                "the young man with wavy dark hair and a charcoal corduroy jacket with pins"
            ),
            visual_traits=(
                "Pixar-style 3D young Brazilian critic with wavy dark hair and subtle red "
                "highlights, light stubble, black turtleneck under a charcoal corduroy "
                "jacket with red circle and gold triangle pins, canvas tote strap"
            ),
            vocal_signature=(
                "sharp, energetic, fast-paced young Brazilian male voice dripping with dry irony"
            ),
            default_setting=(
                "Sunlit downtown São Paulo street corner and quiet sidewalk cafe facade "
                "in soft bokeh, warm city light and clean top headroom"
            ),
            default_action=(
                "gesturing sharply toward the speaker with raised eyebrows and dry disbelief"
            ),
        ),
        "caotico": VeoCharacterProfile(
            display_name="Carlão",
            short_visual_anchor="the tattooed man with a buzzcut, goatee, and black tank top",
            visual_traits=(
                "Pixar-style 3D everyday Brazilian worker with buzzcut fade, neat goatee, "
                "silver chain necklace, black ribbed tank top with sunglasses tucked in "
                "the collar, and detailed arm tattoos"
            ),
            vocal_signature=(
                "warm, tired, deadpan Brazilian baritone with comedic street-smart timing"
            ),
            default_setting=(
                "Bustling Brazilian construction site break area next to scaffolding and a "
                "plastic lunchbox table, sunlight filtering through dust"
            ),
            default_action=(
                "leaning forward with a deadpan half-shrug and expressive open-hand gestures"
            ),
        ),
    },
    "en-US": {
        "intelectual": VeoCharacterProfile(
            display_name="Brad",
            short_visual_anchor="the man in tortoiseshell glasses and a navy puffer vest",
            visual_traits=(
                "Pixar-style 3D young American finance/tech bro with swept-back brown hair, "
                "tortoiseshell glasses, light blue button-down shirt under a navy quilted "
                "puffer vest, confident smug half-smile"
            ),
            vocal_signature=(
                "polished, upbeat young American male voice with smug Manhattan founder "
                "cadence"
            ),
            default_setting=(
                "Glass-walled Manhattan conference room overlooking skyline towers at sunset, "
                "softly blurred background with clean top headroom"
            ),
            default_action=(
                "leaning confidently forward with polished open-hand gestures and a smug smile"
            ),
        ),
        "ira": VeoCharacterProfile(
            display_name="River",
            short_visual_anchor=(
                "the young man with wavy dark hair and a charcoal corduroy jacket with pins"
            ),
            visual_traits=(
                "Pixar-style 3D young American critic with wavy dark hair and subtle red "
                "highlights, light stubble, black turtleneck under a charcoal corduroy "
                "jacket with red circle and gold triangle pins, canvas tote strap"
            ),
            vocal_signature=(
                "sharp, brisk, sarcastic young American male voice with deadpan conviction"
            ),
            default_setting=(
                "Lively Brooklyn urban street corner outside a neighborhood grocery store "
                "in soft depth-of-field bokeh, clean top headroom"
            ),
            default_action=(
                "gesturing sharply with skeptical eyebrows and sarcastic deadpan intensity"
            ),
        ),
        "caotico": VeoCharacterProfile(
            display_name="Steve",
            short_visual_anchor="the tattooed man with a buzzcut, goatee, and black tank top",
            visual_traits=(
                "Pixar-style 3D everyday American worker with buzzcut fade, neat goatee, "
                "silver chain necklace, black ribbed tank top with sunglasses tucked in "
                "the collar, and detailed arm tattoos"
            ),
            vocal_signature=(
                "relaxed, tired, sarcastic American baritone with dry comedic timing"
            ),
            default_setting=(
                "Active urban construction site lunch break beside steel scaffolding and a "
                "folding table with clean top headroom"
            ),
            default_action=(
                "giving a deadpan half-shrug with relaxed, expressive conversational gestures"
            ),
        ),
    },
}

EMOTION_CAMERA_DIRECTION: dict[str, str] = {
    "neutro": "steady cinematic medium close-up, calm natural head tilts",
    "falando": "dynamic handheld medium close-up, expressive eyebrows and hand gestures",
    "indignado": "energetic slight low-angle push-in, animated disbelief and sharp gestures",
    "desprezo": "sleek slight dolly-in, raised eyebrow, smug unbothered posture",
    "chocado": "quick snap-zoom reaction shot, wide eyes and surprised recoil",
}


def _resolve_locale_bible(locale: str) -> tuple[str, dict[SpeakerId, VeoCharacterProfile]]:
    """Normaliza o locale para `pt-BR` ou `en-US` e retorna rótulo de idioma + bíblia."""
    if locale.lower().startswith("pt"):
        return "Brazilian Portuguese", VEO_CHARACTER_BIBLE["pt-BR"]
    return "American English", VEO_CHARACTER_BIBLE["en-US"]


def _clean_sentence_fragment(text: str) -> str:
    """Normaliza espaços e remove pontuação final duplicada."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    return cleaned.rstrip(". ")


def _sanitize_scene_setting(raw_setting: str | None, fallback_setting: str) -> str:
    """Garante `scene_setting` em inglês limpo e sem letreiros neon/piscantes."""
    if not raw_setting or not raw_setting.strip():
        return fallback_setting
    cleaned = _clean_sentence_fragment(raw_setting)
    if (
        _NON_ENGLISH_ACTION_RE.search(cleaned)
        or _INVALID_SETTING_COMPOSITION_RE.search(cleaned)
    ):
        return fallback_setting
    stripped = _CONFLICTING_SIGN_RE.sub("", cleaned)
    stripped = _clean_sentence_fragment(stripped)
    return stripped if len(stripped) >= 12 else fallback_setting


def _sanitize_physical_action(
    raw_action: str | None,
    display_name: str,
    fallback_idx: int,
    cast_names: tuple[str, ...] = (),
) -> str:
    """Remove português, roupas conflitantes, props/móveis e nomes de outros personagens."""
    fallback = SPEAKER_EXPRESSIVE_GESTURES[fallback_idx % len(SPEAKER_EXPRESSIVE_GESTURES)]
    if not raw_action or not raw_action.strip():
        return fallback
    cleaned = _clean_sentence_fragment(raw_action)
    cleaned = re.sub(rf"^{re.escape(display_name)}\s+", "", cleaned, flags=re.IGNORECASE)
    if not cleaned or len(cleaned) < 8:
        return fallback
    if _NON_ENGLISH_ACTION_RE.search(cleaned) or _CONFLICTING_ACTION_TERMS_RE.search(cleaned):
        return fallback
    for name in cast_names:
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", cleaned, flags=re.IGNORECASE):
            return fallback
    return cleaned[0].lower() + cleaned[1:] if len(cleaned) > 1 else cleaned.lower()


def _build_pt_br_pronunciation_note(text: str) -> str:
    """Adiciona dica fonética positiva para jargões em inglês e siglas em `pt-BR`."""
    cues: list[str] = []
    for acronym, phonetic in PT_BR_ACRONYM_PRONUNCIATIONS.items():
        if re.search(rf"(?<!\w){re.escape(acronym)}(?!\w)", text, flags=re.IGNORECASE):
            cues.append(f"{acronym} as {phonetic}")
    base = " Use natural Brazilian pronunciation for English tech/business loanwords and acronyms."
    if cues:
        return f"{base} Pronounce {', '.join(cues)}."
    return base


def _detect_reference_ingredients(
    speaker: SpeakerId,
    listener: SpeakerId | None,
    scene_setting: str,
    narrative_mode: str,
    bible: dict[SpeakerId, VeoCharacterProfile],
) -> list[SpeakerId]:
    """Retorna até 2 personagens em ordem de prioridade `[falante, ouvinte]`."""
    if narrative_mode == "shared_location":
        if listener is not None and listener != speaker:
            return [speaker, listener]
        fallback_peer = next(peer for peer in ALL_CAST if peer != speaker)
        return [speaker, fallback_peer]

    ingredients: list[SpeakerId] = [speaker]
    setting_lower = scene_setting.lower()
    for peer_id in ALL_CAST:
        if peer_id == speaker:
            continue
        peer_name = bible[peer_id].display_name.lower()
        if peer_name in setting_lower or peer_id in setting_lower:
            ingredients.append(peer_id)
            break
    return ingredients


def _pick_listener(
    script: EpisodeScriptSchema,
    turn_idx: int,
    bible: dict[SpeakerId, VeoCharacterProfile] | None = None,
    locale_key: str = "pt-BR",
) -> SpeakerId | None:
    """Escolhe ouvinte por nome/apelido na fala, ação física, turno anterior ou próximo."""
    turn = script.turns[turn_idx]
    speaker = turn.speaker
    if bible is not None:
        text = turn.text
        nicknames_by_peer = PEER_ROAST_NICKNAMES.get(locale_key, {})
        earliest_match: tuple[int, SpeakerId] | None = None
        for peer_id in ALL_CAST:
            if peer_id == speaker:
                continue
            candidates = (bible[peer_id].display_name, *nicknames_by_peer.get(peer_id, ()))
            for candidate in candidates:
                match = re.search(
                    rf"(?<!\w){re.escape(candidate)}(?!\w)",
                    text,
                    flags=re.IGNORECASE,
                )
                if match is not None and (
                    earliest_match is None or match.start() < earliest_match[0]
                ):
                    earliest_match = (match.start(), peer_id)
        if earliest_match is not None:
            return earliest_match[1]

        if turn.physical_action:
            action_match: tuple[int, SpeakerId] | None = None
            for peer_id in ALL_CAST:
                if peer_id == speaker:
                    continue
                peer_name = bible[peer_id].display_name
                match = re.search(
                    rf"(?<!\w){re.escape(peer_name)}(?!\w)",
                    turn.physical_action,
                    flags=re.IGNORECASE,
                )
                if match is not None and (
                    action_match is None or match.start() < action_match[0]
                ):
                    action_match = (match.start(), peer_id)
            if action_match is not None:
                return action_match[1]

    if turn_idx - 1 >= 0:
        prev_speaker = script.turns[turn_idx - 1].speaker
        if prev_speaker != speaker:
            return prev_speaker
    if turn_idx + 1 < len(script.turns):
        next_speaker = script.turns[turn_idx + 1].speaker
        if next_speaker != speaker:
            return next_speaker
    return None


def compile_location_plate_prompt(
    script: EpisodeScriptSchema,
    locale: str = "pt-BR",
) -> str:
    """Compila o prompt do Passo 0 (Location Plate vazio 9:16) para o Ingrediente 3."""
    locale_key = "pt-BR" if locale.lower().startswith("pt") else "en-US"
    raw_anchor = next(
        (turn.scene_setting.strip() for turn in script.turns if turn.scene_setting),
        DEFAULT_SHARED_LOCATIONS[locale_key],
    )
    shared_anchor_setting = _sanitize_scene_setting(
        raw_anchor,
        DEFAULT_SHARED_LOCATIONS[locale_key],
    )
    return (
        "9:16 vertical Pixar-style 3D animated film background location plate, "
        "eye-level medium wide angle, completely empty scene with NO people and NO "
        f"characters. Setting: {shared_anchor_setting}. Bright consistent lighting, "
        "plain bare ceiling with recessed lights, clean composition with soft depth "
        "of field, rich realistic everyday textures, no text, no signs, no watermarks."
    )


def compile_veo_shots(
    script: EpisodeScriptSchema,
    locale: str = "pt-BR",
) -> list[VeoShotSchema]:
    """Compila falas em prompts `9:16` enxutos (fórmula oficial Veo 3.1, <= 2 pessoas)."""
    language_label, bible = _resolve_locale_bible(locale)
    locale_key = "pt-BR" if locale.lower().startswith("pt") else "en-US"
    narrative_mode = script.narrative_mode or "shared_location"
    raw_anchor = next(
        (turn.scene_setting.strip() for turn in script.turns if turn.scene_setting),
        DEFAULT_SHARED_LOCATIONS[locale_key],
    )
    locked_shared_setting = _sanitize_scene_setting(
        raw_anchor,
        DEFAULT_SHARED_LOCATIONS[locale_key],
    )
    turn_count = max(1, len(script.turns))
    # Garante >= 64s no total (acima da trava de monetização de 60s do TikTok).
    base_duration_s = min(11, max(8, math.ceil(64 / turn_count)))
    last_idx = len(script.turns) - 1

    compiled: list[VeoShotSchema] = []
    for idx, turn in enumerate(script.turns):
        profile = bible[turn.speaker]
        if narrative_mode == "shared_location":
            # Trava o mesmo cenário em todas as tomadas (evita drift entre cortes).
            scene_setting = locked_shared_setting
        else:
            scene_setting = _sanitize_scene_setting(
                turn.scene_setting,
                profile.default_setting,
            )

        physical_action = _sanitize_physical_action(
            turn.physical_action,
            profile.display_name,
            idx,
            cast_names=tuple(p.display_name for p in bible.values()),
        )

        if idx == 0:
            transition_type: VeoTransitionType = "jump_cut"
        elif narrative_mode == "shared_location":
            transition_type = "reverse_angle"
        else:
            transition_type = "jump_cut"

        listener_candidate = _pick_listener(
            script,
            idx,
            bible=bible,
            locale_key=locale_key,
        )
        ingredients = _detect_reference_ingredients(
            speaker=turn.speaker,
            listener=listener_candidate,
            scene_setting=scene_setting,
            narrative_mode=narrative_mode,
            bible=bible,
        )

        has_listener = len(ingredients) > 1
        framing = (
            "Static tripod 9:16 Pixar-style 3D waist-up medium two-shot, shallow depth of field."
            if has_listener
            else "Static tripod 9:16 Pixar-style 3D waist-up medium close-up, shallow depth of "
            "field."
        )
        listener: VeoCharacterProfile | None = None
        if has_listener:
            listener = bible[ingredients[1]]
            posture = SILENT_LISTENER_POSTURES[idx % len(SILENT_LISTENER_POSTURES)]
            blocking = (
                f"On the left, {profile.display_name} (reference image 1, "
                f"{profile.short_visual_anchor}) speaks directly to {listener.display_name} "
                f"({physical_action}). "
                f"On the right, {listener.display_name} (reference image 2, "
                f"{listener.short_visual_anchor}) stays completely silent with lips closed "
                f"({posture})."
            )
        else:
            blocking = (
                f"On the left, {profile.display_name} ({profile.visual_traits}) {physical_action}."
            )

        if narrative_mode == "shared_location":
            context = (
                "Setting: Both characters are placed inside the exact empty environment "
                "shown in the attached background reference image (reference image 3), "
                "matching its exact layout, walls, furniture, warm consistent lighting, "
                "and camera height with a completely static background and clean top "
                "headroom."
            )
        else:
            context = (
                f"Inside {scene_setting}, under steady recessed lights on a plain bare ceiling."
            )

        # Nunca injeta texto em português de `cliffhanger_hook`/`loop_bridge` antes de `Dialogue:`.
        loop_note = ""
        if idx == 0 and script.loop_bridge:
            loop_note = (
                " Opening beat launches mid-action to loop seamlessly from the ending."
            )
        elif idx == last_idx:
            if script.part_number == 2:
                loop_note = (
                    " Final comedy beat holds a sharp deadpan reaction pause for the cut."
                )
            elif script.cliffhanger_hook:
                loop_note = (
                    " Cliffhanger beat for Part 2: holds a sharp comedic pause for the cut."
                )
            elif script.loop_bridge:
                loop_note = (
                    " Final breath holds a quick beat to loop smoothly into the opening."
                )

        pronunciation_note = (
            _build_pt_br_pronunciation_note(turn.text) if locale_key == "pt-BR" else ""
        )
        if has_listener and listener is not None:
            listener_anchor = listener.short_visual_anchor
            listener_label = listener_anchor[0].upper() + listener_anchor[1:]
            audio_block = (
                f"Dialogue: ONLY {profile.short_visual_anchor} (reference image 1, on the left, "
                f"{profile.display_name}) speaks clear {language_label} "
                f'({profile.vocal_signature}): "{turn.text.strip()}". '
                f"Silent listener: {listener_label} (reference image 2, on the right, "
                f"{listener.display_name}) does NOT speak, keeps their mouth closed and stays "
                f"silent the entire clip.{pronunciation_note} "
                "SFX: subtle realistic room sound. "
                "Ambient noise: soft natural room tone. "
                "No background music, no subtitles, no text, no watermarks."
            )
        else:
            audio_block = (
                f"Dialogue: ONLY {profile.short_visual_anchor} ({profile.display_name}) speaks "
                f'clear {language_label} ({profile.vocal_signature}): "{turn.text.strip()}".'
                f"{pronunciation_note} "
                "SFX: subtle realistic room sound. "
                "Ambient noise: soft natural room tone. "
                "No background music, no subtitles, no text, no watermarks."
            )

        veo_prompt = f"{framing} {blocking} {context}{loop_note} {audio_block}"

        compiled.append(
            VeoShotSchema(
                shot_index=idx,
                turn_index=turn.index,
                speaker=turn.speaker,
                duration_seconds=base_duration_s,
                aspect_ratio="9:16",
                transition_type=transition_type,
                reference_ingredients=ingredients,
                scene_setting=scene_setting[:280],
                physical_action=physical_action[:280],
                spoken_dialogue=turn.text.strip()[:240],
                veo_prompt=veo_prompt[:2000],
            )
        )

    return compiled
