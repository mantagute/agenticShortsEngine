"""Testes unitários offline para `OpenAICompatibleLLMConnector` (Groq/OpenRouter)."""

import json
from typing import Any

import httpx2
import pytest

from src.connectors.llm_connectors import OpenAICompatibleLLMConnector


def test_groq_gpt_oss_sets_reasoning_effort_and_retries_without_response_format_on_json_validate_failed(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante `reasoning_effort=low`, `max_completion_tokens` e fallback sem `response_format`."""
    captured_bodies: list[dict[str, Any]] = []

    def fake_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: Any) -> Any:
        captured_bodies.append(dict(json))
        request = httpx2.Request("POST", url)
        if len(captured_bodies) == 1:
            return httpx2.Response(
                status_code=400,
                request=request,
                text=(
                    '{"error":{"message":"Failed to validate JSON.",'
                    '"code":"json_validate_failed","failed_generation":""}}'
                ),
            )
        return httpx2.Response(
            status_code=200,
            request=request,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"ok": true}\n```',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            },
        )

    monkeypatch.setattr(httpx2, "post", fake_post)

    connector = OpenAICompatibleLLMConnector(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model_id="openai/gpt-oss-120b",
    )
    result = connector.generate_json(
        system_prompt="Return JSON.",
        user_prompt="Hello",
        temperature=0.4,
    )

    assert len(captured_bodies) == 2
    assert captured_bodies[0]["reasoning_effort"] == "low"
    assert captured_bodies[0]["max_completion_tokens"] == 4096
    assert captured_bodies[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in captured_bodies[1]
    assert captured_bodies[1]["reasoning_effort"] == "low"
    assert captured_bodies[1]["max_completion_tokens"] == 4096
    assert json.loads(result.content) == {"ok": True}
    assert result.input_tokens == 12
    assert result.output_tokens == 8
