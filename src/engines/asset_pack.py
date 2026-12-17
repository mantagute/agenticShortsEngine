"""Gerenciador e validador do Asset Pack 3D (5 emoções × 3 estados de boca).

Define o layout determinístico em disco (`assets/sprites_3d/<speaker>/<emotion>_<mouth>.png`).
Quando os renders 3D definitivos ainda não foram colocados na pasta, permite gerar
sprites placeholder estilizados via Pillow para validar o pipeline de ponta a ponta.
"""

from pathlib import Path

from PIL import Image, ImageDraw

from src.ports.visual_port import MouthState
from src.schemas.script_schema import EmotionId, SpeakerId

PACK_SPEAKERS: tuple[SpeakerId, ...] = ("intelectual", "ira", "caotico")
PACK_EMOTIONS: tuple[EmotionId, ...] = (
    "neutro",
    "falando",
    "indignado",
    "desprezo",
    "chocado",
)
PACK_MOUTH_STATES: tuple[MouthState, ...] = ("closed", "half", "open")

SPRITE_CANVAS_SIZE = (720, 720)
SPEAKER_PALETTE: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "intelectual": ((245, 197, 66), (34, 42, 62)),   # Dourado + blazer azul escuro
    "ira": ((235, 77, 75), (64, 24, 28)),            # Vermelho + fundo tenso
    "caotico": ((85, 239, 196), (26, 54, 48)),       # Verde-neon + fundo escuro
}

class CharacterAssetPack:
    """Resolve e valida todos os sprites do elenco sob um diretório raiz."""

    def __init__(self, assets_root: Path = Path("assets/sprites_3d")) -> None:
        """Aponta o gerenciador para o diretório base dos sprites 3D."""
        self.assets_root = assets_root

    def sprite_path(
        self,
        speaker: SpeakerId,
        emotion: EmotionId,
        mouth_state: MouthState,
    ) -> Path:
        """Retorna o caminho determinístico de um sprite específico."""
        return self.assets_root / speaker / f"{emotion}_{mouth_state}.png"

    def find_missing_sprites(self) -> list[Path]:
        """Lista quaisquer dos 45 arquivos obrigatórios ausentes em disco."""
        missing: list[Path] = []
        for speaker in PACK_SPEAKERS:
            for emotion in PACK_EMOTIONS:
                for mouth_state in PACK_MOUTH_STATES:
                    candidate = self.sprite_path(speaker, emotion, mouth_state)
                    if not candidate.exists():
                        missing.append(candidate)
        return missing

    def ensure_placeholder_pack(self) -> int:
        """Gera sprites placeholder RGBA limpos apenas para arquivos ausentes."""
        created_count = 0
        for speaker in PACK_SPEAKERS:
            for emotion in PACK_EMOTIONS:
                for mouth_state in PACK_MOUTH_STATES:
                    target = self.sprite_path(speaker, emotion, mouth_state)
                    if target.exists():
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    image = _draw_placeholder_sprite(speaker, emotion, mouth_state)
                    image.save(target, format="PNG")
                    created_count += 1
        return created_count

def _draw_placeholder_sprite(
    speaker: SpeakerId,
    emotion: EmotionId,
    mouth_state: MouthState,
) -> Image.Image:
    """Desenha um busto estilizado transparente (RGBA) com emoção e boca visíveis."""
    accent_color, body_color = SPEAKER_PALETTE[speaker]
    image = Image.new("RGBA", SPRITE_CANVAS_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Ombros / busto
    draw.rounded_rectangle(
        (140, 470, 580, 710),
        radius=110,
        fill=(*body_color, 255),
        outline=(*accent_color, 255),
        width=8,
    )
    # Cabeça com contorno na cor da persona
    draw.ellipse(
        (190, 120, 530, 480),
        fill=(242, 224, 206, 255),
        outline=(*accent_color, 255),
        width=10,
    )
    # Olhos
    eye_radius = 24 if emotion == "chocado" else 18
    for eye_x in (295, 425):
        draw.ellipse(
            (eye_x - eye_radius, 255 - eye_radius, eye_x + eye_radius, 255 + eye_radius),
            fill=(24, 26, 32, 255),
        )
    # Sobrancelhas expressivas por emoção
    if emotion == "indignado":
        draw.line((260, 210, 330, 232), fill=(24, 26, 32, 255), width=10)
        draw.line((460, 210, 390, 232), fill=(24, 26, 32, 255), width=10)
    elif emotion == "desprezo":
        draw.line((265, 225, 325, 225), fill=(24, 26, 32, 255), width=9)
        draw.line((395, 215, 455, 228), fill=(24, 26, 32, 255), width=9)
    elif emotion == "chocado":
        draw.arc((260, 195, 330, 235), start=180, end=360, fill=(24, 26, 32, 255), width=8)
        draw.arc((390, 195, 460, 235), start=180, end=360, fill=(24, 26, 32, 255), width=8)
    else:
        draw.line((265, 220, 325, 220), fill=(24, 26, 32, 255), width=8)
        draw.line((395, 220, 455, 220), fill=(24, 26, 32, 255), width=8)

    # Boca guiada pelo envelope RMS (3 estados)
    if mouth_state == "closed":
        draw.line((315, 385, 405, 385), fill=(48, 24, 28, 255), width=10)
    elif mouth_state == "half":
        draw.ellipse(
            (320, 365, 400, 405),
            fill=(160, 45, 55, 255),
            outline=(48, 24, 28, 255),
            width=6,
        )
    else:
        draw.ellipse(
            (310, 350, 410, 425),
            fill=(185, 38, 48, 255),
            outline=(48, 24, 28, 255),
            width=6,
        )

    # Crachá identificador no peito
    draw.rounded_rectangle(
        (220, 560, 500, 625),
        radius=18,
        fill=(*accent_color, 255),
    )
    draw.text((260, 582), f"{speaker.upper()} | {emotion}", fill=(18, 20, 26, 255))
    return image