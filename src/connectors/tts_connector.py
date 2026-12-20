"""Connector de síntese expressiva via Gemini Native TTS (Google AI Studio).

Suporta atuação por direção em linguagem natural (`tts_style`) e code-switching
nativo entre português brasileiro e termos em inglês, operando na cascata
gratuita `gemini-3.8-flash-tts -> gemini-3.8-flash-lite-tts -> gemini-2.5-flash-preview-tts`.
"""

import base64
import json
import re
import time
import wave
from pathlib import Path
from typing import Any

import httpx2

from src.errors import ProviderCallError
from src.ports.tts_port import SynthesizedTurnAudio

TTS_HTTP_TIMEOUT = httpx2.Timeout(connect=5.0, read=45.0, write=10.0, pool=5.0)
GEMINI_PCM_SAMPLE_RATE = 24000

GEMINI_VOICE_MAP: dict[str, str] = {
    "intelectual": "Charon",
    "ira": "Fenrir",
    "caotico": "Puck",
}

LOCALE_ACTING_HINTS: dict[str, str] = {
    "pt-BR": "português brasileiro natural e coloquial (pronuncie termos em inglês naturalmente)",
    "en-US": "natural conversational American English",
}

MAX_RPM_RETRY_WAIT_SECONDS = 65.0
RETRY_DELAY_PATTERN = re.compile(r"(\d+(?:\.\d+)?)s")


def _extract_rpm_retry_delay_seconds(error_body: str) -> float | None:
    """Retorna segundos a aguardar em 429 RPM, ou `None` se for cota diária (RPD)."""
    lowered_body = error_body.lower()
    if "perday" in lowered_body or "per_day" in lowered_body:
        return None

    try:
        parsed = json.loads(error_body)
        details = parsed.get("error", {}).get("details", [])
    except (ValueError, AttributeError):
        details = []

    for detail in details:
        if not isinstance(detail, dict):
            continue
        for violation in detail.get("violations", []):
            quota_id = str(violation.get("quotaId", "")).lower()
            if "perday" in quota_id or "per_day" in quota_id:
                return None

    for detail in details:
        if isinstance(detail, dict) and "retryDelay" in detail:
            match = RETRY_DELAY_PATTERN.search(str(detail["retryDelay"]))
            if match:
                delay_seconds = float(match.group(1))
                if delay_seconds <= MAX_RPM_RETRY_WAIT_SECONDS:
                    return delay_seconds + 1.5

    if "perminute" in lowered_body or "per_minute" in lowered_body:
        return 21.0
    return None


def _supports_speech_metadata(model_id: str) -> bool:
    """Indica se o modelo Gemini TTS aceita `speechMetadata` separado de `text`."""
    return "3.8" in model_id.lower()


def _is_riff_wav(audio_bytes: bytes) -> bool:
    """Detecta se os bytes retornados já constituem um container `RIFF...WAVE`."""
    return len(audio_bytes) >= 12 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE"


def _build_request_part(
    model_id: str,
    text: str,
    locale: str,
    tts_style: str,
) -> dict[str, Any]:
    """Monta a part de requisição evitando vazamento de instruções no áudio.

    Modelos `gemini-3.8-*-tts` tratam `text` como fala estritamente literal e
    recebem direção de atuação em `speechMetadata.style`. Modelos legados
    (`2.5`/`3.1`) recebem um prefixo curto no próprio idioma do diálogo.
    """
    style = tts_style.strip()
    language_hint = LOCALE_ACTING_HINTS.get(locale, locale)

    if _supports_speech_metadata(model_id):
        style_directive = f"{language_hint}; {style}" if style else language_hint
        return {
            "text": text,
            "speechMetadata": {"style": style_directive},
        }

    if not style:
        return {"text": text}
    if locale.lower().startswith("pt"):
        return {"text": f"Fale ({style}): {text}"}
    return {"text": f"Say ({style}): {text}"}


class GeminiTTSConnector:
    """Connector primário gratuito usando Gemini Native TTS com atuação por estilo."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        model_id: str = "gemini-3.8-flash-tts",
        voice_map: dict[str, str] | None = None,
        timeout: httpx2.Timeout = TTS_HTTP_TIMEOUT,
        max_rpm_retries: int = 2,
    ) -> None:
        """Configura modelo Gemini TTS, mapa de vozes, timeout e retries RPM."""
        self.provider_name = f"gemini_tts:{model_id}"
        self.api_key = api_key
        self.model_id = model_id
        self.voice_map = voice_map or GEMINI_VOICE_MAP
        self.timeout = timeout
        self.max_rpm_retries = max(0, max_rpm_retries)

    def resolve_voice_id(self, speaker: str) -> str:
        """Retorna a voz pré-construída do Gemini mapeada para `speaker`."""
        voice_name = self.voice_map.get(speaker)
        if voice_name is None:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"No Gemini TTS voice mapped for speaker='{speaker}'.",
            )
        return voice_name

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_style: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        """Gera áudio atuado via Gemini TTS e grava WAV PCM 24kHz em `output_path`."""
        voice_name = self.resolve_voice_id(speaker)
        request_part = _build_request_part(
            model_id=self.model_id,
            text=text,
            locale=locale,
            tts_style=tts_style,
        )

        endpoint_url = f"{self.BASE_URL}/models/{self.model_id}:generateContent"
        request_body = {
            "contents": [{"parts": [request_part]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice_name},
                    }
                },
            },
        }

        response: httpx2.Response | None = None
        for attempt in range(self.max_rpm_retries + 1):
            try:
                response = httpx2.post(
                    endpoint_url,
                    params={"key": self.api_key},
                    json=request_body,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                break
            except httpx2.HTTPStatusError as http_error:
                code = http_error.response.status_code
                error_body = http_error.response.text
                if code == 429 and attempt < self.max_rpm_retries:
                    retry_wait = _extract_rpm_retry_delay_seconds(error_body)
                    if retry_wait is not None:
                        time.sleep(retry_wait)
                        continue
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {code}: {error_body[:600]}",
                    status_code=code,
                    is_rate_limit=(code == 429),
                ) from http_error
            except httpx2.HTTPError as transport_error:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=str(transport_error),
                ) from transport_error

        assert response is not None

        payload = response.json()
        try:
            inline_data = payload["candidates"][0]["content"]["parts"][0]["inlineData"]
            b64_audio = inline_data["data"]
            mime_type = str(inline_data.get("mimeType", "")).lower()
            audio_bytes = base64.b64decode(b64_audio)
        except (KeyError, IndexError, TypeError, ValueError) as parse_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Unexpected Gemini TTS audio payload structure.",
            ) from parse_error

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if _is_riff_wav(audio_bytes) or "wav" in mime_type:
            # Preserva container RIFF original para que o FFmpeg ignore chunks finais (C2PA/IPTC).
            output_path.write_bytes(audio_bytes)
        else:
            with wave.open(str(output_path), "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(GEMINI_PCM_SAMPLE_RATE)
                wav_file.writeframes(audio_bytes)

        return SynthesizedTurnAudio(
            raw_audio_path=output_path,
            provider_name=self.provider_name,
            voice_id=voice_name,
            characters_consumed=len(text),
            cost_micros=0,
        )
