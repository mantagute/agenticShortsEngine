"""Factory das cadeias gratuitas de TTS e ASR a partir das variáveis de ambiente."""

from src.config import get_settings
from src.connectors.asr_connector import GroqWhisperASRConnector
from src.connectors.tts_connector import GeminiTTSConnector
from src.engines.alignment_engine import ProportionalASREngine
from src.ports.asr_port import ASRProvider
from src.ports.tts_port import TTSProvider

FREE_GEMINI_TTS_CASCADE: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
)


def build_audio_providers() -> tuple[list[TTSProvider], list[ASRProvider]]:
    """Monta as cadeias de fallback gratuitas de TTS e ASR a partir do `.env`."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY precisa estar configurada no .env.")

    tts_chain: list[TTSProvider] = [
        GeminiTTSConnector(api_key=settings.gemini_api_key, model_id=model_id)
        for model_id in FREE_GEMINI_TTS_CASCADE
    ]

    asr_chain: list[ASRProvider] = []
    if settings.groq_api_key:
        asr_chain.append(GroqWhisperASRConnector(api_key=settings.groq_api_key))
    asr_chain.append(ProportionalASREngine())

    return tts_chain, asr_chain
