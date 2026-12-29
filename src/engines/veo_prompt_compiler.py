"""Compilador determinístico de prompts Veo 3 / Google Flow (9:16, 60s+).

Traduz um `EpisodeScriptSchema` em uma lista ordenada de tomadas `VeoShotSchema`
com bíblia visual e vocal consistente para os personagens (`Enzo/Sol/Carlão` ou
`Brad/River/Steve`), mundos vivos (cliente, manifestação, obra, cafeteria) e
trava rígida de áudio (`No background music` — apenas diálogo + SFX ambientes).
"""

import math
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


@dataclass(frozen=True)
class VeoCharacterProfile:
    """Assinatura visual, vocal e de mundo físico de cada persona no Veo 3."""

    display_name: str
    visual_traits: str
    vocal_signature: str
    default_setting: str
    default_action: str


VEO_CHARACTER_BIBLE: dict[str, dict[SpeakerId, VeoCharacterProfile]] = {
    "pt-BR": {
        "intelectual": VeoCharacterProfile(
            display_name="Enzo",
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
                "gesturing smoothly with an iced matcha cup while pitching slides on a "
                "tablet to the puzzled client"
            ),
        ),
        "ira": VeoCharacterProfile(
            display_name="Sol",
            visual_traits=(
                "Pixar-style 3D young Brazilian critic with wavy dark hair and subtle red "
                "highlights, light stubble, black turtleneck under a charcoal corduroy "
                "jacket with red circle and gold triangle pins, canvas tote strap"
            ),
            vocal_signature=(
                "sharp, energetic, fast-paced Brazilian voice dripping with dry irony"
            ),
            default_setting=(
                "Sunlit downtown São Paulo street corner and quiet sidewalk cafe facade "
                "in soft bokeh, warm city light and clean top headroom"
            ),
            default_action=(
                "holding a wrinkled paper receipt and gesturing sharply toward the camera "
                "amidst the lively crowd"
            ),
        ),
        "caotico": VeoCharacterProfile(
            display_name="Carlão",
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
                "resting a yellow hard hat on the table and leaning forward with a deadpan "
                "half-shrug while checking his cracked phone"
            ),
        ),
    },
    "en-US": {
        "intelectual": VeoCharacterProfile(
            display_name="Brad",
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
                "with a skeptical client across the table"
            ),
            default_action=(
                "leaning confidently on the glass desk with an iced matcha while tapping an "
                "upward chart on a sleek tablet"
            ),
        ),
        "ira": VeoCharacterProfile(
            display_name="River",
            visual_traits=(
                "Pixar-style 3D young American critic with wavy dark hair and subtle red "
                "highlights, light stubble, black turtleneck under a charcoal corduroy "
                "jacket with red circle and gold triangle pins, canvas tote strap"
            ),
            vocal_signature=(
                "sharp, brisk, sarcastic young American voice with deadpan conviction"
            ),
            default_setting=(
                "Lively Brooklyn urban street corner outside a neighborhood grocery store "
                "in soft depth-of-field bokeh, clean top headroom"
            ),
            default_action=(
                "waving a comically long grocery receipt while addressing the camera over "
                "ambient city movement"
            ),
        ),
        "caotico": VeoCharacterProfile(
            display_name="Steve",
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
                "folding table with a coffee cup and toolbox"
            ),
            default_action=(
                "setting down a hard hat and giving a deadpan shrug while squinting at a "
                "bill on his cracked smartphone"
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


def _pick_listener(script: EpisodeScriptSchema, turn_idx: int) -> SpeakerId | None:
    """Seleciona o parceiro de cena (próximo falante ou anterior) para o two-shot."""
    speaker = script.turns[turn_idx].speaker
    if turn_idx + 1 < len(script.turns):
        next_speaker = script.turns[turn_idx + 1].speaker
        if next_speaker != speaker:
            return next_speaker
    if turn_idx - 1 >= 0:
        prev_speaker = script.turns[turn_idx - 1].speaker
        if prev_speaker != speaker:
            return prev_speaker
    return None


def compile_location_plate_prompt(
    script: EpisodeScriptSchema,
    locale: str = "pt-BR",
) -> str:
    """Compila o prompt do Passo 0 (Location Plate vazio 9:16) para o Ingrediente 3."""
    locale_key = "pt-BR" if locale.lower().startswith("pt") else "en-US"
    shared_anchor_setting = next(
        (turn.scene_setting.strip() for turn in script.turns if turn.scene_setting),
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
    shared_anchor_setting = next(
        (turn.scene_setting.strip() for turn in script.turns if turn.scene_setting),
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
            scene_setting = (turn.scene_setting or shared_anchor_setting).strip()
        else:
            scene_setting = (turn.scene_setting or profile.default_setting).strip()
        physical_action = (turn.physical_action or profile.default_action).strip()

        if idx == 0:
            transition_type: VeoTransitionType = "jump_cut"
        elif narrative_mode == "shared_location":
            transition_type = "reverse_angle"
        else:
            transition_type = "jump_cut"

        listener_candidate = _pick_listener(script, idx)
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
        blocking = (
            f"On the left, {profile.display_name} ({profile.visual_traits}) {physical_action}."
        )
        if has_listener:
            listener = bible[ingredients[1]]
            posture = SILENT_LISTENER_POSTURES[idx % len(SILENT_LISTENER_POSTURES)]
            blocking += (
                f" On the right, {listener.display_name} ({listener.visual_traits}) {posture}."
            )

        context = (
            f"Inside {scene_setting} under bright recessed lights on a plain bare ceiling."
        )

        loop_note = ""
        if idx == 0 and script.loop_bridge:
            loop_note = (
                " Opening beat launches mid-action to loop seamlessly from the ending."
            )
        elif idx == last_idx:
            if script.cliffhanger_hook:
                loop_note = f" Cliffhanger beat for Part 2: {script.cliffhanger_hook.strip()}."
            elif script.loop_bridge:
                loop_note = f" Final breath leads into: {script.loop_bridge.strip()}."

        silent_lock = " The character on the right stays silent." if has_listener else ""
        audio_block = (
            f"Dialogue: The character on the left ({profile.display_name}) speaks clear "
            f'{language_label} ({profile.vocal_signature}): "{turn.text.strip()}"'
            f"{silent_lock} "
            "SFX: subtle realistic physical prop sound. "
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
