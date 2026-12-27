"""Testes da Sala de Roteiro Agêntica (3 passos + Validation-Guided Retry)."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from src.controllers.provider_chain import LLMProviderChain
from src.controllers.writers_room import PROMPT_VERSION, WritersRoomController
from src.database import Context, SessionLocal, request_context_var
from src.models.topic_status import TopicStatus
from src.ports import LLMResponse
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.memory_repository import MemoryRepository
from src.repositories.provider_repository import ProviderRepository
from src.repositories.topic_repository import TopicRepository
from src.utils.config_loader import CircuitBreakerConfig, FinOpsConfig


def _build_script_json(last_turn_text: str) -> str:
    """Gera JSON de roteiro válido permitindo customizar o último turno."""
    turns_spec = [
        (
            "intelectual",
            "desprezo",
            0,
            "E fascinante ver a massa em panico com automacao corporativa "
            "quando ela apenas otimiza entregas medianas no mercado atual.",
        ),
        (
            "ira",
            "indignado",
            180,
            "Fala isso porque voce nunca teve que pagar aluguel atrasado "
            "depois de levar corte surpresa numa reuniao de cinco minutos.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Gente se o robo pagar meu boleto e responder email chato "
            "por mim eu ate compro pilha alcalina de marca.",
        ),
        (
            "intelectual",
            "desprezo",
            150,
            "Tipica mentalidade de escassez quem domina prompt e cafe "
            "superfaturado sempre escala margem acima da media do setor inteiro.",
        ),
        (
            "ira",
            "indignado",
            200,
            "Voce literalmente pagou trinta reais num copo de agua morna "
            "com espuma e quer dar aula de economia domestica aqui.",
        ),
        (
            "caotico",
            "chocado",
            140,
            "Espera ai voce realmente pagou trinta reais nesse cafe "
            "enquanto a gente divide porcao de batata murcha nessa mesa.",
        ),
        ("intelectual", "chocado", 160, last_turn_text),
    ]
    payload = {
        "headline_card": "Empresa corta vagas junior por causa de IA",
        "bgm_mood": "tense_comedic",
        "turns": [
            {
                "index": idx,
                "speaker": speaker,
                "emotion": emotion,
                "tts_style": "satirico",
                "text": text,
                "interrupt_prev_ms": interrupt_ms,
            }
            for idx, (speaker, emotion, interrupt_ms, text) in enumerate(turns_spec)
        ],
        "catchphrases_used": ["cafe de trinta reais"],
        "callback_ref": "incidente do cafe superfaturado",
    }
    return json.dumps(payload, ensure_ascii=False)


class SequencedFakeLLMProvider:
    """Devolve respostas sequenciais simulando Beat -> Draft -> Crítico com retry."""

    def __init__(self, provider_name: str, responses: list[str]) -> None:
        self.provider_name = provider_name
        self.model_id = "fake-writers-model"
        self.responses = responses
        self.prompts_received: list[str] = []

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        self.prompts_received.append(user_prompt)
        content = self.responses[len(self.prompts_received) - 1]
        return LLMResponse(
            content=content,
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=150,
            output_tokens=120,
            cost_micros=0,
        )


def test_writers_room_self_corrects_forbidden_cliche_and_persists_memory() -> None:
    """Valida os 3 passos, auto-correção via feedback e gravação em `episode_memory`."""
    cliche_ending = (
        "No final das contas esse grao microlote da montanha custou caro "
        "e eu esqueci minha carteira no carro espera."
    )
    clean_ending = (
        "Nao e cafe comum e um grao microlote colhido manualmente na montanha "
        "e eu esqueci a carteira no carro espera."
    )
    fake_llm = SequencedFakeLLMProvider(
        provider_name=f"fake_llm_{uuid4().hex[:8]}",
        responses=[
            '{"headline_card": "IA corta vagas", "beats": ["b1", "b2"]}',
            '{"draft": "dialogo inicial"}',
            _build_script_json(cliche_ending),
            _build_script_json(clean_ending),
        ],
    )

    database_session = SessionLocal()
    context = Context(request_id="test-writers-room", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic_repo = TopicRepository(context)
        topic = topic_repo.create(
            topic_data={
                "title": "Empresa substitui vagas junior por agentes de IA",
                "summary": "Anuncio gerou debate intenso sobre carreira em tecnologia.",
                "source_urls": ["https://exemplo.com/ia-vagas"],
                "verified_facts": ["Anuncio feito na conferencia anual da empresa."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.90,
                "global_appeal": True,
                "dedup_fingerprint": sha256(str(uuid4()).encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        episode_repo = EpisodeRepository(context)
        episode = episode_repo.create(
            topic_id=topic.id,
            locale="pt-BR",
            actor="pytest",
        )
        database_session.commit()

        chain = LLMProviderChain(
            providers=[fake_llm],
            provider_repository=ProviderRepository(context),
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=15,
            ),
        )

        writers_room = WritersRoomController(llm_chain=chain)
        result = writers_room.generate_for_episode(episode.episode_key)

        assert len(fake_llm.prompts_received) == 4
        assert "Forbidden clichés found" in fake_llm.prompts_received[3]
        assert result["status"] == "SCRIPTED"
        assert result["prompt_version"] == PROMPT_VERSION
        assert result["llm_model_id"] == "fake-writers-model"
        assert len(result["script_json"]["turns"]) == 7

        memories = MemoryRepository(context).get_recent_by_locale("pt-BR", limit=5)
        assert any(mem.episode_id == episode.id for mem in memories)
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_writers_room_validator_rejects_long_headline_and_ptbr_calque() -> None:
    """Rejeita manchete > 76 chars e calques literais em inglês no modo `pt-BR`."""
    clean_ending = (
        "Nao e cafe comum e um grao microlote colhido manualmente na montanha "
        "e eu esqueci a carteira no carro espera."
    )
    allowed = {
        "intelectual": ["neutro", "falando", "desprezo", "chocado"],
        "ira": ["neutro", "falando", "indignado", "chocado"],
        "caotico": ["neutro", "falando", "chocado", "desprezo"],
    }

    long_headline_payload = json.loads(_build_script_json(clean_ending))
    long_headline_payload["headline_card"] = (
        "Supermercados vendem vegetais de Natal por um centavo e agricultores "
        "entram em colapso financeiro imediato"
    )
    long_err = WritersRoomController._validate_candidate(
        raw_json=json.dumps(long_headline_payload, ensure_ascii=False),
        forbidden_cliches=[],
        allowed_emotions=allowed,
        locale="pt-BR",
    )
    assert isinstance(long_err, str)
    assert "max 76" in long_err

    calque_payload = json.loads(_build_script_json(clean_ending))
    calque_payload["headline_card"] = "Mercado vende vegetais festivos por um centavo"
    calque_err = WritersRoomController._validate_candidate(
        raw_json=json.dumps(calque_payload, ensure_ascii=False),
        forbidden_cliches=[],
        allowed_emotions=allowed,
        locale="pt-BR",
    )
    assert isinstance(calque_err, str)
    assert "vegetais festivos" in calque_err


def test_writers_room_validator_rejects_portuguese_leak_in_en_us_cta() -> None:
    """Rejeita vazamento de português em `engagement_cta` no locale `en-US`."""
    clean_ending = (
        "Not just coffee, it is micro-lot bean roasted on a mountain "
        "and I forgot my wallet in the car."
    )
    allowed = {
        "intelectual": ["neutro", "falando", "desprezo", "chocado"],
        "ira": ["neutro", "falando", "indignado", "chocado"],
        "caotico": ["neutro", "falando", "chocado", "desprezo"],
    }

    leaked_payload = json.loads(_build_script_json(clean_ending))
    leaked_payload["youtube_title"] = "UK Owed 27B in Taxes and Brad Calls It Cash Flow"
    leaked_payload["engagement_cta"] = (
        "Is dodging the tax man just a liquidity pivot? Comenta aí! 👇"
    )
    leak_err = WritersRoomController._validate_candidate(
        raw_json=json.dumps(leaked_payload, ensure_ascii=False),
        forbidden_cliches=[],
        allowed_emotions=allowed,
        locale="en-US",
    )
    assert isinstance(leak_err, str)
    assert "comenta aí" in leak_err

    clean_payload = json.loads(_build_script_json(clean_ending))
    clean_payload["youtube_title"] = "UK Owed 27B in Taxes and Brad Calls It Cash Flow"
    clean_payload["engagement_cta"] = (
        "Is dodging the tax man just a liquidity pivot? Drop a comment!"
    )
    validated = WritersRoomController._validate_candidate(
        raw_json=json.dumps(clean_payload, ensure_ascii=False),
        forbidden_cliches=[],
        allowed_emotions=allowed,
        locale="en-US",
    )
    assert not isinstance(validated, str)
    assert validated.engagement_cta == (
        "Is dodging the tax man just a liquidity pivot? Drop a comment!"
    )