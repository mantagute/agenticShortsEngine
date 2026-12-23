"""Testes do `CuratorController`: filtragem pré-LLM e branching `pt-BR`/`en-US`."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from src.connectors.rss_connector import RawFeedItem
from src.controllers.curator_controller import CuratorController
from src.controllers.provider_chain import LLMProviderChain
from src.database import Context, SessionLocal, request_context_var
from src.ports import LLMResponse
from src.repositories.provider_repository import ProviderRepository
from src.utils.config_loader import CircuitBreakerConfig, FinOpsConfig


class FakeCuratorLLM:
    """Simula a escolha estruturada do Agente Curador."""

    def __init__(self, chosen_title: str) -> None:
        self.provider_name = f"fake_curator_{uuid4().hex[:8]}"
        self.model_id = "fake-curator-v1"
        self.chosen_title = chosen_title

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
    ) -> LLMResponse:
        choice = {
            "candidate_index": 0,
            "title": self.chosen_title,
            "summary": "Vaga viralizou apos exigir presenca aos sabados sem hora extra.",
            "verified_facts": ["Descricao da vaga publicada no site oficial da startup."],
            "brand_safety_score": 0.94,
            "friction_score": 0.96,
            "global_appeal": True,
        }
        return LLMResponse(
            content=json.dumps(choice),
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=120,
            output_tokens=90,
            cost_micros=0,
        )


def test_curator_creates_qualified_topic_and_spawns_both_locale_episodes() -> None:
    """Valida criação atômica de 1 `Topic` qualificado + 2 episódios (`pt-BR` e `en-US`)."""
    unique_url = f"https://exemplo.com/noticia-{uuid4().hex}"
    unique_title = f"Empresa {uuid4().hex} anuncia regra {uuid4().hex} para {uuid4().hex}"
    candidates = [
        RawFeedItem(
            source_name="tech_rss",
            title=unique_title,
            summary="Vaga viralizou apos exigir presenca aos sabados sem hora extra.",
            url=unique_url,
            published_at=datetime.now(UTC),
        )
    ]

    database_session = SessionLocal()
    context = Context(request_id="test-curator", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        chain = LLMProviderChain(
            providers=[FakeCuratorLLM(unique_title)],
            provider_repository=ProviderRepository(context),
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=15,
            ),
        )
        curator = CuratorController(llm_chain=chain)
        result = curator.curate_and_spawn_episodes(candidates)

        assert result["topic"]["status"] == "QUALIFIED"
        assert len(result["episodes"]) == 2
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_interleave_by_source_balances_business_finance_and_tech() -> None:
    """Garante alternância round-robin entre fontes de negócios, finanças e tech."""
    now = datetime.now(UTC)
    items = [
        RawFeedItem(
            source_name="bbc_business",
            title="Biz 1",
            summary="Summary biz 1",
            url="https://example.com/biz-1",
            published_at=now,
        ),
        RawFeedItem(
            source_name="bbc_business",
            title="Biz 2",
            summary="Summary biz 2",
            url="https://example.com/biz-2",
            published_at=now,
        ),
        RawFeedItem(
            source_name="yahoo_finance",
            title="Fin 1",
            summary="Summary fin 1",
            url="https://example.com/fin-1",
            published_at=now,
        ),
        RawFeedItem(
            source_name="yahoo_finance",
            title="Fin 2",
            summary="Summary fin 2",
            url="https://example.com/fin-2",
            published_at=now,
        ),
        RawFeedItem(
            source_name="techcrunch",
            title="Tech 1",
            summary="Summary tech 1",
            url="https://example.com/tech-1",
            published_at=now,
        ),
    ]

    interleaved = CuratorController._interleave_by_source(items)
    assert [item.title for item in interleaved] == [
        "Biz 1",
        "Fin 1",
        "Tech 1",
        "Biz 2",
        "Fin 2",
    ]