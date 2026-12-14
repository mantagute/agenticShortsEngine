"""Connector de síntese expressiva via Gemini Native TTS (Google AI Studio).

Suporta atuação por direção em linguagem natural (`tts_style`) e code-switching
nativo entre português brasileiro e termos em inglês, operando na cascata
gratuita `gemini-3.8-flash-tts -> gemini-3.8-flash-lite-tts -> gemini-2.5-flash-preview-tts`.
"""

import base64
import wave
from pathlib import Path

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


class GeminiTTSConnector:
    """Connector primário gratuito usando Gemini Native TTS com atuação por estilo."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        model_id: str = "gemini-3.8-flash-tts",
        voice_map: dict[str, str] | None = None,
        timeout: httpx2.Timeout = TTS_HTTP_TIMEOUT,
    ) -> None:
        self.provider_name = f"gemini_tts:{model_id}"
        self.api_key = api_key
        self.model_id = model_id
        self.voice_map = voice_map or GEMINI_VOICE_MAP
        self.timeout = timeout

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
        language_hint = LOCALE_ACTING_HINTS.get(locale, locale)
        prompt_text = (
            f"Speak in {language_hint}, using this acting direction ({tts_style}). "
            f"Say ONLY the exact dialogue below, nothing else:\n{text}"
        )

        endpoint_url = f"{self.BASE_URL}/models/{self.model_id}:generateContent"
        request_body = {
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice_name},
                    }
                },
            },
        }

        try:
            response = httpx2.post(
                endpoint_url,
                params={"key": self.api_key},
                json=request_body,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx2.HTTPStatusError as http_error:
            code = http_error.response.status_code
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"HTTP {code}: {http_error.response.text[:200]}",
                status_code=code,
                is_rate_limit=(code == 429),
            ) from http_error
        except httpx2.HTTPError as transport_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=str(transport_error),
            ) from transport_error

        payload = response.json()
        try:
            b64_pcm = payload["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
            pcm_bytes = base64.b64decode(b64_pcm)
        except (KeyError, IndexError, TypeError, ValueError) as parse_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Unexpected Gemini TTS audio payload structure.",
            ) from parse_error

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(GEMINI_PCM_SAMPLE_RATE)
            wav_file.writeframes(pcm_bytes)

        return SynthesizedTurnAudio(
            raw_audio_path=output_path,
            provider_name=self.provider_name,
            voice_id=voice_name,
            characters_consumed=len(text),
            cost_micros=0,
        )
