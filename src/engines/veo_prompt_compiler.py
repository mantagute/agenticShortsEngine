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
    scene_setting: str,
    narrative_mode: str,
    bible: dict[SpeakerId, VeoCharacterProfile],
) -> list[SpeakerId]:
    """Determina quais personagens precisam ser anexados como `Ingredients` no Flow."""
    if narrative_mode == "shared_location":
        return list(ALL_CAST)

    ingredients: list[SpeakerId] = [speaker]
    setting_lower = scene_setting.lower()
    for peer_id in ALL_CAST:
        if peer_id == speaker:
            continue
        peer_name = bible[peer_id].display_name.lower()
        if peer_name in setting_lower or peer_id in setting_lower:
            ingredients.append(peer_id)
    return ingredients


def compile_veo_shots(
    script: EpisodeScriptSchema,
    locale: str = "pt-BR",
) -> list[VeoShotSchema]:
    """Compila todas as falas de `script` em tomadas `9:16` prontas para Veo 3 / Flow."""
    language_label, bible = _resolve_locale_bible(locale)
    narrative_mode = script.narrative_mode or "parallel_worlds"
    turn_count = max(1, len(script.turns))
    # Garante >= 64s no total (acima da trava de monetização de 60s do TikTok).
    base_duration_s = min(11, max(8, math.ceil(64 / turn_count)))
    last_idx = len(script.turns) - 1

    compiled: list[VeoShotSchema] = []
    for idx, turn in enumerate(script.turns):
        profile = bible[turn.speaker]
        scene_setting = (turn.scene_setting or profile.default_setting).strip()
        physical_action = (turn.physical_action or profile.default_action).strip()
        camera_direction = EMOTION_CAMERA_DIRECTION.get(
            turn.emotion,
            EMOTION_CAMERA_DIRECTION["falando"],
        )

        if idx == 0:
            transition_type: VeoTransitionType = "jump_cut"
        elif narrative_mode == "shared_location":
            transition_type = "reverse_angle"
        else:
            transition_type = "jump_cut"

        ingredients = _detect_reference_ingredients(
            speaker=turn.speaker,
            scene_setting=scene_setting,
            narrative_mode=narrative_mode,
            bible=bible,
        )

        peer_notes = ""
        if len(ingredients) > 1:
            others = ", ".join(
                bible[pid].display_name for pid in ingredients if pid != turn.speaker
            )
            peer_notes = (
                f" Keep {others} naturally visible or softly blurred nearby in the same "
                "location for sitcom continuity."
            )

        loop_note = ""
        if idx == 0 and script.loop_bridge:
            loop_note = (
                " Opening frame launches immediately mid-action with high energy so it "
                "connects seamlessly from the final frame's infinite loop."
            )
        elif idx == last_idx:
            extras: list[str] = []
            if script.cliffhanger_hook:
                extras.append(f"Cliffhanger beat for Part 2: {script.cliffhanger_hook.strip()}.")
            if script.loop_bridge:
                extras.append(
                    f"End right on a sharp suspenseful breath leading into: "
                    f"{script.loop_bridge.strip()}."
                )
            if extras:
                loop_note = " " + " ".join(extras)

        veo_prompt = (
            f"9:16 vertical Pixar-style 3D animated short film shot ({base_duration_s}s). "
            f"Main character ({profile.display_name}): {profile.visual_traits}. "
            f"Setting: {scene_setting}.{peer_notes} "
            "Clean uncluttered background with soft depth-of-field bokeh (no staring "
            "background extras, no floating ceiling signs in the top frame, no floating "
            "price tags, no floating labels or text callouts near props, keep top "
            "headroom clean). "
            f"Action: {physical_action}. Use a tangible physical prop in the character's "
            "hand or immediate foreground to illustrate the topic clearly. "
            f"Camera: {camera_direction}, rich cinematic lighting, shallow depth of field, "
            "natural facial expressions and lip-sync, mouth unobstructed."
            f"{loop_note} "
            f'{profile.display_name} speaks ({profile.vocal_signature}) saying exactly: '
            f'"{turn.text.strip()}" '
            f"Audio: ONLY the main character's crisp spoken dialogue in {language_label} "
            "with subtle realistic ambient room/street tone. NO background music, "
            "NO crowd gasps, NO off-screen voices, no text overlays, no subtitles, "
            "no watermarks."
        )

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
