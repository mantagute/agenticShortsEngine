"""Pack de sound design local (SFX + BGM) com síntese procedural determinística.

Prefere arquivos fornecidos pelo usuário em `assets/audio/sfx/` ou
`assets/audio/bgm/` (`.wav`/`.mp3`) e, quando ausentes, sintetiza e cacheia
WAVs PCM 48kHz 16-bit mono quentes e discretos em Python puro (zero deps extras).
"""

import math
import random
import re
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 48_000
MAX_PCM_16 = 32_767.0
CUSTOM_EXTENSIONS = (".wav", ".mp3")

SUPPORTED_SFX = ("vine_boom", "record_scratch", "sigh", "coffee_sip", "card_whoosh")

# Progressões de acordes (frequências em Hz) para loops musicais de 12,8s (4 acordes x 3,2s).
# Todas soam como piano elétrico Rhodes suave + contrabaixo abafado de estúdio.
BGM_PRESETS: dict[str, dict[str, object]] = {
    "studio_groove": {
        "chords": (
            (220.00, 261.63, 329.63, 392.00),  # Am7
            (174.61, 220.00, 261.63, 329.63),  # Fmaj7
            (196.00, 246.94, 293.66, 392.00),  # G6
            (164.81, 196.00, 246.94, 293.66),  # Em7
        ),
        "bass": (110.00, 87.31, 98.00, 82.41),
        "tremolo_hz": 3.2,
    },
    "tense_comedic": {
        "chords": (
            (220.00, 261.63, 329.63, 392.00),  # Am7
            (196.00, 246.94, 293.66, 349.23),  # G7
            (174.61, 220.00, 261.63, 329.63),  # Fmaj7
            (164.81, 207.65, 246.94, 329.63),  # E7
        ),
        "bass": (110.00, 98.00, 87.31, 82.41),
        "tremolo_hz": 4.0,
    },
    "upbeat_satire": {
        "chords": (
            (261.63, 329.63, 392.00, 493.88),  # Cmaj7
            (220.00, 261.63, 329.63, 392.00),  # Am7
            (293.66, 349.23, 440.00, 523.25),  # Dm7
            (196.00, 246.94, 293.66, 349.23),  # G7
        ),
        "bass": (130.81, 110.00, 146.83, 98.00),
        "tremolo_hz": 3.8,
    },
}


def _normalize_slug(raw_name: str, fallback: str) -> str:
    """Normaliza nome de humor/SFX em slug seguro para nomes de arquivo."""
    slug = re.sub(r"[^a-z0-9_]+", "_", raw_name.strip().lower()).strip("_")
    return slug or fallback


def _pick_bgm_preset(bgm_mood: str) -> str:
    """Mapeia descrições livres de `bgm_mood` para um dos presets musicais."""
    lowered = bgm_mood.lower()
    if any(word in lowered for word in ("tense", "drama", "dark", "suspense", "iron")):
        return "tense_comedic"
    if any(word in lowered for word in ("upbeat", "quirky", "playful", "funny", "bright", "light")):
        return "upbeat_satire"
    return "studio_groove"


def _apply_lowpass(samples: list[float], alpha: float) -> list[float]:
    """Aplica filtro passa-baixa de 1 polo para arredondar transientes e harmônicos."""
    if not samples:
        return samples
    out = [0.0] * len(samples)
    state = 0.0
    for idx, value in enumerate(samples):
        state += alpha * (value - state)
        out[idx] = state
    return out


def _write_normalized_wav(output_path: Path, samples: list[float], peak: float = 0.85) -> Path:
    """Normaliza float samples em `[-peak, peak]` e grava WAV PCM 48kHz 16-bit mono."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    max_abs = max((abs(value) for value in samples), default=0.0)
    scale = (peak / max_abs) if max_abs > 1e-6 else 0.0

    pcm_data = bytearray(len(samples) * 2)
    pack_into = struct.pack_into
    for idx, value in enumerate(samples):
        clamped = max(-1.0, min(1.0, value * scale))
        pack_into("<h", pcm_data, idx * 2, round(clamped * MAX_PCM_16))

    with wave.open(str(output_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(pcm_data)
    return output_path


def _synthesize_vine_boom() -> list[float]:
    """Sub-bass cinematográfico curto (`95Hz -> 34Hz`) com punch suave."""
    duration_s = 1.15
    total = int(SAMPLE_RATE * duration_s)
    phase = 0.0
    samples = [0.0] * total
    for idx in range(total):
        t = idx / SAMPLE_RATE
        freq = 34.0 + 61.0 * math.exp(-t * 9.5)
        phase += (2.0 * math.pi * freq) / SAMPLE_RATE
        env = min(1.0, t / 0.012) * math.exp(-t * 3.1)
        punch = math.exp(-t * 34.0) * math.sin(2.0 * math.pi * 130.0 * t) * 0.25
        body = math.sin(phase) + 0.22 * math.sin(phase * 2.0)
        samples[idx] = math.tanh((body + punch) * env * 1.15)
    return _apply_lowpass(samples, alpha=0.14)


def _synthesize_record_scratch() -> list[float]:
    """Chirp rápido estilo agulha de vinil voltando com burst filtrado."""
    duration_s = 0.42
    total = int(SAMPLE_RATE * duration_s)
    rng = random.Random(42)
    phase = 0.0
    samples = [0.0] * total
    for idx in range(total):
        t = idx / SAMPLE_RATE
        norm_t = t / duration_s
        if norm_t < 0.45:
            freq = 1600.0 - 1150.0 * (norm_t / 0.45)
        else:
            freq = 450.0 + 1450.0 * ((norm_t - 0.45) / 0.55)
        phase += (2.0 * math.pi * freq) / SAMPLE_RATE
        env = math.sin(math.pi * norm_t) ** 0.75
        tone = math.sin(phase) * 0.55 + math.sin(phase * 1.73) * 0.2
        texture = (rng.random() * 2.0 - 1.0) * 0.18
        samples[idx] = (tone + texture) * env
    return _apply_lowpass(samples, alpha=0.35)


def _synthesize_sigh() -> list[float]:
    """Sopro suave filtrado simulando suspiro discreto de reação."""
    duration_s = 0.68
    total = int(SAMPLE_RATE * duration_s)
    rng = random.Random(7)
    samples = [0.0] * total
    lp_fast = 0.0
    lp_slow = 0.0
    for idx in range(total):
        t = idx / SAMPLE_RATE
        norm_t = t / duration_s
        noise = rng.random() * 2.0 - 1.0
        cutoff = 0.16 - 0.10 * norm_t
        lp_fast += cutoff * (noise - lp_fast)
        lp_slow += 0.015 * (noise - lp_slow)
        env = min(1.0, t / 0.08) * ((1.0 - norm_t) ** 1.4)
        samples[idx] = (lp_fast - lp_slow) * env
    return samples


def _synthesize_coffee_sip() -> list[float]:
    """Tilintar cerâmico suave seguido de gole sutil."""
    duration_s = 0.48
    total = int(SAMPLE_RATE * duration_s)
    rng = random.Random(19)
    samples = [0.0] * total
    for idx in range(total):
        t = idx / SAMPLE_RATE
        clink_env = math.exp(-t * 28.0)
        clink = (
            math.sin(2.0 * math.pi * 2480.0 * t) * 0.5
            + math.sin(2.0 * math.pi * 3710.0 * t) * 0.25
        ) * clink_env
        sip = 0.0
        if t >= 0.11:
            st = t - 0.11
            sip_env = min(1.0, st / 0.04) * math.exp(-st * 7.5)
            sip = (rng.random() * 2.0 - 1.0) * sip_env * 0.22
        samples[idx] = clink * 0.7 + sip
    return _apply_lowpass(samples, alpha=0.38)


def _synthesize_card_whoosh() -> list[float]:
    """Whoosh macio de transição quando o recorte de notícia minimiza."""
    duration_s = 0.38
    total = int(SAMPLE_RATE * duration_s)
    rng = random.Random(99)
    samples = [0.0] * total
    lp = 0.0
    for idx in range(total):
        t = idx / SAMPLE_RATE
        norm_t = t / duration_s
        noise = rng.random() * 2.0 - 1.0
        sweep = 0.03 + 0.18 * math.sin(math.pi * norm_t)
        lp += sweep * (noise - lp)
        env = math.sin(math.pi * norm_t) ** 1.6
        samples[idx] = lp * env
    return samples


def _synthesize_bgm_loop(preset_key: str) -> list[float]:
    """Gera loop musical quente de 12,8s (Rhodes suave + contrabaixo + pulso leve)."""
    preset = BGM_PRESETS.get(preset_key, BGM_PRESETS["studio_groove"])
    chords: tuple[tuple[float, ...], ...] = preset["chords"]  # type: ignore[assignment]
    bass_notes: tuple[float, ...] = preset["bass"]  # type: ignore[assignment]
    tremolo_hz = float(preset["tremolo_hz"])  # type: ignore[arg-type]

    chord_dur_s = 3.2
    beat_dur_s = 0.8
    total_dur_s = chord_dur_s * len(chords)  # 12.8s seamless loop
    total_samples = int(SAMPLE_RATE * total_dur_s)
    chord_samples = int(SAMPLE_RATE * chord_dur_s)
    beat_samples = int(SAMPLE_RATE * beat_dur_s)

    samples = [0.0] * total_samples
    two_pi_over_sr = (2.0 * math.pi) / SAMPLE_RATE
    rng = random.Random(101)
    sin = math.sin
    exp = math.exp

    for chord_idx, (chord_freqs, bass_freq) in enumerate(zip(chords, bass_notes, strict=True)):
        start_sample = chord_idx * chord_samples
        # Pequena cauda de release (+0.6s) dobrada no buffer para loop contínuo sem corte.
        render_len = int(SAMPLE_RATE * (chord_dur_s + 0.6))
        for local_idx in range(render_len):
            t = local_idx / SAMPLE_RATE
            abs_idx = (start_sample + local_idx) % total_samples

            # Envelope suave de piano elétrico Rhodes com leve fade-out na transição.
            attack = min(1.0, t / 0.035)
            decay = exp(-t * 0.65)
            tail_fade = 1.0 if t <= chord_dur_s else max(0.0, 1.0 - (t - chord_dur_s) / 0.6)
            tremolo = 0.90 + 0.10 * sin(2.0 * math.pi * tremolo_hz * t)
            rhodes_env = attack * decay * tail_fade * tremolo * 0.14

            chord_val = 0.0
            for freq in chord_freqs:
                angle = two_pi_over_sr * freq * local_idx
                chord_val += sin(angle) + 0.16 * sin(angle * 2.0) + 0.04 * sin(angle * 3.0)

            samples[abs_idx] += chord_val * rhodes_env

            # Contrabaixo acústico abafado marcando tempo 1 e tempo 3 do compasso.
            if local_idx < chord_samples:
                beat_local = (local_idx % (beat_samples * 2)) / SAMPLE_RATE
                bass_env = min(1.0, beat_local / 0.025) * exp(-beat_local * 2.2) * 0.24
                b_angle = two_pi_over_sr * bass_freq * local_idx
                samples[abs_idx] += (sin(b_angle) + 0.14 * sin(b_angle * 2.0)) * bass_env

                # Pulso de escovinha/shaker muito sutil no contra-tempo.
                beat_pos = (local_idx % beat_samples) / SAMPLE_RATE
                if 0.39 <= beat_pos <= 0.44:
                    sh_t = beat_pos - 0.39
                    sh_env = math.sin(math.pi * (sh_t / 0.05)) ** 2 * 0.025
                    samples[abs_idx] += (rng.random() * 2.0 - 1.0) * sh_env

    # Passa-baixa suave mantém a trilha atrás das frequências de inteligibilidade da voz.
    return _apply_lowpass(samples, alpha=0.11)


class SoundDesignPack:
    """Resolve arquivos de SFX e BGM locais, gerando WAVs procedurais sob demanda."""

    def __init__(
        self,
        assets_root: Path = Path("assets/audio"),
        cache_root: Path = Path("storage/audio_cache"),
    ) -> None:
        """Lê overrides em `assets_root` (`:ro`-safe) e cacheia WAVs gerados em `cache_root`."""
        self.assets_root = assets_root
        self.cache_root = cache_root

    def _find_custom_file(self, category: str, slug: str) -> Path | None:
        """Procura arquivo customizado (`.wav` ou `.mp3`) fornecido pelo usuário."""
        base_dir = self.assets_root / category
        for ext in CUSTOM_EXTENSIONS:
            candidate = base_dir / f"{slug}{ext}"
            if candidate.exists() and not candidate.name.startswith("_gen_"):
                return candidate
        return None

    def resolve_sfx(self, sfx_id: str) -> Path:
        """Retorna caminho para o SFX solicitado (customizado ou sintetizado)."""
        slug = _normalize_slug(sfx_id, fallback="vine_boom")
        custom = self._find_custom_file("sfx", slug)
        if custom is not None:
            return custom

        cached = self.cache_root / "sfx" / f"_gen_{slug}.wav"
        if cached.exists():
            return cached

        generators = {
            "vine_boom": _synthesize_vine_boom,
            "record_scratch": _synthesize_record_scratch,
            "sigh": _synthesize_sigh,
            "coffee_sip": _synthesize_coffee_sip,
            "card_whoosh": _synthesize_card_whoosh,
        }
        builder = generators.get(slug, _synthesize_vine_boom)
        samples = builder()
        peak = 0.78 if slug == "vine_boom" else 0.72
        return _write_normalized_wav(cached, samples, peak=peak)

    def resolve_bgm(self, bgm_mood: str) -> Path:
        """Retorna loop BGM quente para o humor informado (customizado ou sintetizado)."""
        mood_slug = _normalize_slug(bgm_mood, fallback="studio_groove")
        custom = self._find_custom_file("bgm", mood_slug)
        if custom is not None:
            return custom

        preset_key = _pick_bgm_preset(bgm_mood)
        custom_preset = self._find_custom_file("bgm", preset_key)
        if custom_preset is not None:
            return custom_preset

        cached = self.cache_root / "bgm" / f"_gen_{preset_key}.wav"
        if cached.exists():
            return cached

        samples = _synthesize_bgm_loop(preset_key)
        return _write_normalized_wav(cached, samples, peak=0.65)
