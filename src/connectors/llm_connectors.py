"""Connectors HTTP de LLM (Gemini AI Studio e provedores OpenAI-compatible).

Regra de ouro QI Tech: nenhum `if` de regra de negócio e nenhum acesso ao banco
vivem aqui. Cada connector apenas impõe `TIMEOUT`, envia a requisição HTTP e
normaliza o payload retornado em `LLMResponse`.
"""

import httpx2

from src.errors import ProviderCallError
from src.ports import LLMResponse

DEFAULT_HTTP_TIMEOUT = httpx2.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0)

class GeminiLLMConnector:
    """Connector REST para a API gratuita do Google AI Studio (Gemini)."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        model_id: str = "gemini-2.5-flash",
        timeout: httpx2.Timeout = DEFAULT_HTTP_TIMEOUT,
    ) -> None:
        """Configura chave Google AI Studio, modelo Gemini e timeout HTTP."""
        self.provider_name = "gemini"
        self.api_key = api_key
        self.model_id = model_id
        self.timeout = timeout

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        """Invoca `generateContent` exigindo resposta `application/json`."""
        endpoint_url = f"{self.BASE_URL}/models/{self.model_id}:generateContent"
        request_body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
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
            status_code = http_error.response.status_code
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"HTTP {status_code}: {http_error.response.text[:200]}",
                status_code=status_code,
                is_rate_limit=(status_code == 429),
            ) from http_error
        except httpx2.HTTPError as transport_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=str(transport_error),
            ) from transport_error

        payload = response.json()
        try:
            content_text = payload["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as parse_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Unexpected Gemini response payload structure.",
            ) from parse_error

        usage = payload.get("usageMetadata", {})
        return LLMResponse(
            content=content_text,
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)),
            cost_micros=0,
        )

class OpenAICompatibleLLMConnector:
    """Connector REST para provedores OpenAI-compatible (Groq, OpenRouter, etc.)."""

    def __init__(
        self,
        provider_name: str,
        base_url: str,
        api_key: str,
        model_id: str,
        extra_headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout = DEFAULT_HTTP_TIMEOUT,
    ) -> None:
        """Configura provedor compatível com OpenAI Chat Completions."""
        self.provider_name = provider_name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.extra_headers = extra_headers or {}
        self.timeout = timeout

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        """Invoca `/chat/completions` exigindo `response_format: json_object`."""
        endpoint_url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }
        request_body = {
            "model": self.model_id,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            response = httpx2.post(
                endpoint_url,
                headers=headers,
                json=request_body,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx2.HTTPStatusError as http_error:
            status_code = http_error.response.status_code
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"HTTP {status_code}: {http_error.response.text[:200]}",
                status_code=status_code,
                is_rate_limit=(status_code == 429),
            ) from http_error
        except httpx2.HTTPError as transport_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=str(transport_error),
            ) from transport_error

        payload = response.json()
        try:
            content_text = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as parse_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message="Unexpected OpenAI-compatible response payload structure.",
            ) from parse_error

        usage = payload.get("usage", {})
        return LLMResponse(
            content=content_text,
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            cost_micros=0,
        )