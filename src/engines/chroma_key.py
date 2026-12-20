"""Processador VFX de chroma-key verde (`#00FF00`) e despill para sprites 3D.

Converte retratos brutos gerados no Gemini Pro / Nano Banana Pro (`.jpeg`/`.png`)
em sprites RGBA transparentes (`720x720`) prontos para o Remotion, preservando os
originais em `assets/sprites_3d_raw/` e completando os 45 slots do elenco via
aliases coerentes por persona.
"""

import json
import shutil
from pathlib import Path

from PIL import Image

from src.engines.asset_pack import PACK_SPEAKERS, SPRITE_CANVAS_SIZE, CharacterAssetPack

DEFAULT_RAW_ROOT = Path("assets/sprites_3d_raw")
DEFAULT_OUTPUT_ROOT = Path("assets/sprites_3d")
SUPERSAMPLE_SIZE = (1024, 1024)
RAW_IMAGE_EXTENSIONS = (".jpeg", ".jpg", ".png")

COMMON_ALIASES: tuple[tuple[str, str], ...] = (
    ("falando_closed.png", "neutro_closed.png"),
    ("neutro_half.png", "falando_half.png"),
    ("neutro_open.png", "falando_open.png"),
)

SPEAKER_EMOTION_ALIASES: dict[str, tuple[tuple[str, str], ...]] = {
    "intelectual": (
        ("indignado_closed.png", "desprezo_closed.png"),
        ("indignado_half.png", "desprezo_half.png"),
        ("indignado_open.png", "desprezo_open.png"),
    ),
    "caotico": (
        ("indignado_closed.png", "desprezo_closed.png"),
        ("indignado_half.png", "desprezo_half.png"),
        ("indignado_open.png", "desprezo_open.png"),
    ),
    "ira": (
        ("desprezo_closed.png", "indignado_closed.png"),
        ("desprezo_half.png", "indignado_half.png"),
        ("desprezo_open.png", "indignado_open.png"),
    ),
}


def remove_green_screen_to_rgba(
    image: Image.Image,
    target_size: tuple[int, int] = SPRITE_CANVAS_SIZE,
    low_threshold: int = 30,
    high_threshold: int = 95,
) -> Image.Image:
    """Remove fundo verde por dominância de canal aplicando despill nas bordas.

    Usa supersampling (`1024x1024 -> target_size`) com rampa suave de alfa entre
    `low_threshold` e `high_threshold` para evitar bordas serrilhadas no cabelo.
    """
    if high_threshold <= low_threshold:
        raise ValueError("high_threshold must be greater than low_threshold.")

    rgb_image = image.convert("RGB")
    if rgb_image.size != SUPERSAMPLE_SIZE:
        rgb_image = rgb_image.resize(SUPERSAMPLE_SIZE, Image.Resampling.LANCZOS)

    source_bytes = rgb_image.tobytes()
    output_bytes = bytearray(len(source_bytes) // 3 * 4)
    threshold_span = float(high_threshold - low_threshold)

    out_cursor = 0
    for in_cursor in range(0, len(source_bytes), 3):
        red = source_bytes[in_cursor]
        green = source_bytes[in_cursor + 1]
        blue = source_bytes[in_cursor + 2]

        max_rb = red if red >= blue else blue
        green_excess = green - max_rb

        if green_excess >= high_threshold:
            alpha = 0
        elif green_excess <= low_threshold:
            alpha = 255
        else:
            ratio = 1.0 - (green_excess - low_threshold) / threshold_span
            alpha = max(0, min(255, int(255.0 * ratio)))

        if alpha > 0 and green > max_rb:
            # Despill cinematográfico: neutraliza reflexo verde sem afetar pele/azul.
            green = max_rb

        output_bytes[out_cursor] = red
        output_bytes[out_cursor + 1] = green
        output_bytes[out_cursor + 2] = blue
        output_bytes[out_cursor + 3] = alpha
        out_cursor += 4

    rgba_image = Image.frombytes("RGBA", rgb_image.size, bytes(output_bytes))
    if rgba_image.size != target_size:
        rgba_image = rgba_image.resize(target_size, Image.Resampling.LANCZOS)
    return rgba_image


def migrate_raw_sprites(
    sprites_root: Path = DEFAULT_OUTPUT_ROOT,
    raw_root: Path = DEFAULT_RAW_ROOT,
) -> int:
    """Move arquivos `.jpeg`/`.jpg` de `sprites_root` para o backup `raw_root`."""
    moved_count = 0
    for speaker in PACK_SPEAKERS:
        source_dir = sprites_root / speaker
        if not source_dir.exists():
            continue
        target_dir = raw_root / speaker
        for candidate in sorted(source_dir.iterdir()):
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in (".jpeg", ".jpg"):
                continue
            target_dir.mkdir(parents=True, exist_ok=True)
            destination = target_dir / candidate.name
            if destination.exists():
                destination.unlink()
            shutil.move(str(candidate), str(destination))
            moved_count += 1
    return moved_count


def build_sprite_pack_from_raw(
    raw_root: Path = DEFAULT_RAW_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
) -> dict[str, int]:
    """Processa todos os sprites brutos em RGBA `720x720` e completa aliases 45/45."""
    migrated = migrate_raw_sprites(sprites_root=output_root, raw_root=raw_root)
    converted = 0
    aliases_created = 0

    for speaker in PACK_SPEAKERS:
        raw_dir = raw_root / speaker
        if not raw_dir.exists():
            continue
        out_dir = output_root / speaker
        out_dir.mkdir(parents=True, exist_ok=True)

        for raw_file in sorted(raw_dir.iterdir()):
            if not raw_file.is_file():
                continue
            if raw_file.suffix.lower() not in RAW_IMAGE_EXTENSIONS:
                continue
            target_png = out_dir / f"{raw_file.stem}.png"
            with Image.open(raw_file) as source_image:
                cleaned = remove_green_screen_to_rgba(source_image)
                cleaned.save(target_png, format="PNG")
            converted += 1

        alias_pairs = COMMON_ALIASES + SPEAKER_EMOTION_ALIASES.get(speaker, ())
        for target_name, source_name in alias_pairs:
            target_path = out_dir / target_name
            source_path = out_dir / source_name
            if not target_path.exists() and source_path.exists():
                shutil.copy2(source_path, target_path)
                aliases_created += 1

    missing_after = len(CharacterAssetPack(assets_root=output_root).find_missing_sprites())
    return {
        "migrated": migrated,
        "converted": converted,
        "aliases_created": aliases_created,
        "missing_after": missing_after,
    }


if __name__ == "__main__":
    summary = build_sprite_pack_from_raw()
    print(json.dumps(summary, indent=2))
