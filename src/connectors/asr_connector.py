"""Connector gratuito de alinhamento palavra-a-palavra via Groq Whisper."""

from pathlib import Path

import httpx2

from src.engines.alignment_engine import reconcile_words_with_script
from src.errors import ProviderCallError
from src.ports.asr_port import AlignedWord, TurnAlignment

ASR_HTTP_TIMEOUT = httpx2.Timeout(connect=5.0, read=30.0, write=15.0, pool=5.0)
GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

class GroqWhisperASRConnector:
    """Transcreve e alinha 1 turno isolado via `whisper-large-v3-turbo` no Groq."""

    def __init__(
        self,
        api_key: str,
        model_id: str = "whisper-large-v3-turbo",
        timeout: httpx2.Timeout = ASR_HTTP_TIMEOUT,
    ) -> None:
        """Configura chave Groq, modelo Whisper e timeout HTTP."""
        self.provider_name = "groq_whisper"
        self.api_key = api_key
        self.model_id = model_id
        self.timeout = timeout

    def align_turn(
        self,
        wav_path: Path,
        expected_text: str,
        locale: str,
        duration_ms: int,
    ) -> TurnAlignment:
        """Envia o WAV isolado ao Groq e extrai timestamps palavra-a-palavra."""
        language_code = locale.split("-")[0].lower()
        headers = {"Authorization": f"Bearer {self.api_key}"}

        try:
            with wav_path.open("rb") as audio_file:
                response = httpx2.post(
                    GROQ_TRANSCRIPTION_URL,
                    headers=headers,
                    data={
                        "model": self.model_id,
                        "language": language_code,
                        "prompt": expected_text,
                        "response_format": "verbose_json",
                        "timestamp_granularities[]": "word",
                    },
                    files={"file": (wav_path.name, audio_file, "audio/wav")},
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
        raw_words = payload.get("words") or []
        if not raw_words:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Groq Whisper returned empty word-level timestamps.",
            )

        aligned_words = [
            AlignedWord(
                word=str(item["word"]).strip(),
                start_ms=max(0, round(float(item["start"]) * 1000)),
                end_ms=max(1, round(float(item["end"]) * 1000)),
            )
            for item in raw_words
            if str(item.get("word", "")).strip()
        ]
        reconciled_words = reconcile_words_with_script(
            asr_words=aligned_words,
            expected_text=expected_text,
            duration_ms=duration_ms,
        )
        return TurnAlignment(
            words=reconciled_words,
            provider_name=self.provider_name,
            cost_micros=0,
        )