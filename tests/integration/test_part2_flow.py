"""Testes de integração ponta a ponta para o fluxo serializado PARTE 2 (Novela).

Exercita a pilha real (FastAPI + middlewares + Controllers + WritersRoom + VeoCompiler
+ Repositories + PostgreSQL 16 + fila Veo em disco), dublando apenas a fronteira
externa do provedor de LLM.
"""

import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import src.resources.episode as episode_resource_module
import src.resources.veo as veo_resource_module
from src.app import create_app
from src.config import get_settings
from src.constants import INTERNAL_TOKEN_HEADER
from src.controllers.pipeline_orchestrator import PipelineOrchestrator
from src.controllers.provider_chain import LLMProviderChain
from src.controllers.writers_room import PROMPT_VERSION_PART2, WritersRoomController
from src.database import Context, SessionLocal, request_context_var
from src.dtos.hitl_presenter import format_script_review_card
from src.engines.veo_job_queue import read_veo_job
from src.models.episode_status import EpisodeStatus
from src.ports import LLMResponse
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.provider_repository import ProviderRepository
from src.utils.config_loader import CircuitBreakerConfig, FinOpsConfig

client = TestClient(create_app())

PARENT_SCENE_SETTING = "Warm neighborhood Brazilian corner cafe with wooden tables"
PARENT_CLIFFHANGER = "Carlão promete trazer filtro de linha para alugar tomadas no cafe."


def _auth_headers() -> dict[str, str]:
    """Retorna header interno válido para chamar rotas protegidas da API."""
    return {INTERNAL_TOKEN_HEADER: get_settings().internal_token}


def _create_qualified_topic() -> str:
    """Cria uma pauta qualificada via `POST /topic` e retorna `topic_key`."""
    suffix = uuid4().hex[:8]
    payload = {
        "title": f"Cafeteria cobra por hora de notebook aberto {suffix}",
        "summary": "Cafeteria passa a cobrar taxa por hora para clientes com notebook.",
        "source_urls": [f"https://exemplo.com/cafe-taxa-{suffix}"],
        "verified_facts": ["Taxa de vinte reais por hora para usar notebook na mesa."],
        "published_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "max_age_hours": 36,
        "brand_safety_score": 0.95,
        "friction_score": 0.9,
        "global_appeal": True,
        "dedup_fingerprint": sha256(f"cafe-{suffix}".encode()).hexdigest(),
    }
    response = client.post("/topic", json=payload, headers=_auth_headers())
    assert response.status_code == 201
    return response.json()["topic_key"]


def _build_valid_script_dict(
    *,
    part_number: int = 1,
    cliffhanger_hook: str | None = PARENT_CLIFFHANGER,
    scene_setting: str = PARENT_SCENE_SETTING,
) -> dict[str, Any]:
    """Monta roteiro válido (135 palavras, 8 turnos alternados, sem parroting)."""
    if part_number == 1:
        headline = "Cafeteria cobra vinte reais por hora de notebook"
        turns_spec = [
            (
                "ira",
                "indignado",
                0,
                "Enzo, agora estão cobrando vinte reais por hora só pra abrir "
                "o notebook ali na cafeteria?",
            ),
            (
                "intelectual",
                "desprezo",
                160,
                "Não é abuso nenhum, Sol. Eles apenas precificam espaço ocioso "
                "com lógica inteligente de mercado urbano.",
            ),
            (
                "caotico",
                "falando",
                140,
                "Pois amanhã eu levo meu computador desligado e um filtro de "
                "linha gigante pra lucrar lá.",
            ),
            (
                "ira",
                "chocado",
                150,
                "O sujeito já pagou caro num expresso que esfriou e ainda "
                "fiscalizam energia da parede inteira.",
            ),
            (
                "intelectual",
                "falando",
                170,
                "A escassez filtra quem entrega valor real; quem reclama deveria "
                "aumentar o faturamento por hora sentada.",
            ),
            (
                "caotico",
                "desprezo",
                120,
                "Beleza, então se eu responder e-mail em pé perto do balcão "
                "ganho participação societária ou café?",
            ),
            (
                "ira",
                "indignado",
                180,
                "Daqui a pouco exigem cartão de ponto digital só para respirar "
                "perto da vitrine de pães.",
            ),
            (
                "caotico",
                "chocado",
                150,
                "Fechou, vou abrir minha própria assinatura de tomada compartilhada "
                "ali do lado amanhã logo cedo gente.",
            ),
        ]
    else:
        headline = "A gambiarra das tomadas do Carlão"
        turns_spec = [
            (
                "ira",
                "chocado",
                0,
                "Carlão, você trouxe mesmo um notebook sem bateria e um filtro "
                "de linha gigante aqui pra mesa?",
            ),
            (
                "caotico",
                "falando",
                150,
                "Trouxe sim, Sol, e já aluguei quatro tomadas pro pessoal da "
                "fila por dez reais no Pix.",
            ),
            (
                "intelectual",
                "desprezo",
                180,
                "Espera, você tá sublocando energia elétrica dessa cafeteria inteira "
                "sem sequer pedir um único expresso ao balcão?",
            ),
            (
                "caotico",
                "neutro",
                140,
                "Claro que pedi, Enzo, já estou no terceiro copo de água gelada "
                "grátis pra garantir nosso ponto.",
            ),
            (
                "ira",
                "indignado",
                160,
                "O gerente tá encarando nosso cabo laranja faz dez minutos lá "
                "atrás segurando uma vassoura bem firme!",
            ),
            (
                "intelectual",
                "falando",
                120,
                "Calma, eu resolvo rapidinho: basta colar uma marca bonita nisso e "
                "vender como coworking descentralizado de bairro.",
            ),
            (
                "caotico",
                "chocado",
                170,
                "Tarde demais, o chefe acabou de sentar conosco e pagou vinte "
                "contos pela última entrada livre.",
            ),
            (
                "ira",
                "chocado",
                190,
                "Pior que ele botou o telefone na carga e perguntou se emitimos "
                "desconto mensal para funcionário local.",
            ),
        ]

    return {
        "headline_card": headline,
        "youtube_title": "O plano absurdo das tomadas virou negócio real no café",
        "engagement_cta": "Você alugaria uma tomada nessa mesa? Comenta aí!",
        "bgm_mood": "tense_comedic",
        "narrative_mode": "shared_location",
        "part_number": part_number,
        "cliffhanger_hook": cliffhanger_hook,
        "loop_bridge": "Volta direto para a reação do gerente no balcão.",
        "turns": [
            {
                "index": idx,
                "speaker": speaker,
                "emotion": emotion,
                "tts_style": "satirico",
                "text": text,
                "interrupt_prev_ms": interrupt_ms,
                "camera_shot": "medium",
                "reaction_cutaway": (
                    {"speaker": "caotico", "emotion": "chocado", "duration_ms": 600}
                    if idx == 4
                    else None
                ),
                "sfx": None,
                "scene_setting": scene_setting,
                "physical_action": "gesturing expressively toward the table in disbelief",
            }
            for idx, (speaker, emotion, interrupt_ms, text) in enumerate(turns_spec)
        ],
        "catchphrases_used": ["filtro de linha"],
        "callback_ref": "aluguel de tomadas na cafeteria",
        "veo_shots": [],
    }


def _seed_part1_script(episode_key: str) -> None:
    """Grava roteiro Parte 1 no banco e coloca o episódio em `SCRIPTED`."""
    database_session = SessionLocal()
    try:
        ctx = Context(request_id="seed-part1", db_session=database_session)
        repo = EpisodeRepository(ctx)
        episode = repo.get_by_key(episode_key)
        assert episode is not None
        script_dict = _build_valid_script_dict(part_number=1)
        episode.headline_card = script_dict["headline_card"]
        episode.bgm_mood = script_dict["bgm_mood"]
        episode.script_json = script_dict
        repo.update_status(episode, EpisodeStatus.SCRIPTED, "Seeded Part 1 script", "pytest")
        database_session.commit()
    finally:
        database_session.close()


class _RecordingFakeLLM:
    """Dublê de LLM que registra prompts enviados e devolve Beat -> Draft -> Script."""

    def __init__(self, final_script: dict[str, Any]) -> None:
        self.provider_name = f"fake_part2_{uuid4().hex[:8]}"
        self.model_id = "fake-novela-model"
        self.responses = [
            json.dumps({"episode_chapter_title": final_script["headline_card"], "beats": ["b1"]}),
            json.dumps({"draft": "esquete parte 2"}),
            json.dumps(final_script, ensure_ascii=False),
        ]
        self.system_prompts: list[str] = []
        self.user_prompts: list[str] = []

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> LLMResponse:
        self.system_prompts.append(system_prompt)
        self.user_prompts.append(user_prompt)
        idx = (len(self.user_prompts) - 1) % len(self.responses)
        return LLMResponse(
            content=self.responses[idx],
            provider_name=self.provider_name,
            model_id=self.model_id,
            input_tokens=180,
            output_tokens=160,
            cost_micros=0,
        )


def _make_fake_chain_builder(fake_llm: _RecordingFakeLLM):
    """Retorna factory compatível com `build_llm_provider_chain(context)`."""

    def _builder(context: Context) -> LLMProviderChain:
        return LLMProviderChain(
            providers=[fake_llm],
            provider_repository=ProviderRepository(context),
            circuit_breaker_config=CircuitBreakerConfig(
                max_consecutive_failures=3,
                cooldown_minutes=3,
            ),
            finops_config=FinOpsConfig(daily_budget_cap_micros=0, monthly_budget_cap_micros=0),
        )

    return _builder


def test_part2_end_to_end_http_generation_review_and_veo_queue(tmp_path) -> None:
    """Fluxo completo HTTP -> Postgres -> WritersRoom P2 -> HITL -> fila Veo 3D."""
    topic_key = _create_qualified_topic()
    part1_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _seed_part1_script(part1_key)

    direction = "Carlão aluga tomadas na cafeteria"
    part2_script = _build_valid_script_dict(
        part_number=2,
        cliffhanger_hook=None,
        scene_setting="Different rooftop terrace with plastic chairs",
    )
    fake_llm = _RecordingFakeLLM(part2_script)

    with patch.object(
        episode_resource_module,
        "build_llm_provider_chain",
        side_effect=_make_fake_chain_builder(fake_llm),
    ):
        resp = client.post(
            f"/episode/{part1_key}/part2",
            json={"continuation_direction": direction, "location_mode": "same_location"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 201
    created_body = resp.json()
    part2_key = created_body["episode_key"]
    assert created_body["part_number"] == 2
    assert created_body["parent_episode_key"] == part1_key
    assert created_body["prompt_version"] == PROMPT_VERSION_PART2
    assert created_body["status"] == "SCRIPTED"
    assert created_body["continuation_direction"] == direction
    assert created_body["script_json"]["cliffhanger_hook"] is None

    # Confirma contexto da Parte 1 enviado ao LLM e trava de `same_location`.
    assert "filtro de linha gigante" in fake_llm.user_prompts[0]
    assert PARENT_CLIFFHANGER in fake_llm.user_prompts[0]
    assert direction in fake_llm.user_prompts[0]
    assert all(
        turn["scene_setting"] == PARENT_SCENE_SETTING
        for turn in created_body["script_json"]["turns"]
    )
    last_shot_prompt = created_body["script_json"]["veo_shots"][-1]["veo_prompt"]
    assert "Cliffhanger beat for Part 2" not in last_shot_prompt
    assert "deadpan reaction pause" in last_shot_prompt

    # Confirma vínculo bidirecional via GETs e listagem.
    part2_detail = client.get(f"/episode/{part2_key}", headers=_auth_headers()).json()
    part1_detail = client.get(f"/episode/{part1_key}", headers=_auth_headers()).json()
    assert part2_detail["parent_episode_key"] == part1_key
    assert part1_detail["child_episode_key"] == part2_key
    listed = client.get("/episodes?locale=pt-BR&limit=50", headers=_auth_headers()).json()
    listed_by_key = {item["episode_key"]: item for item in listed}
    assert listed_by_key[part2_key]["part_number"] == 2
    assert listed_by_key[part1_key]["child_episode_key"] == part2_key

    # Confirma cartão HITL rotulado como PARTE 2 e aprovação para trilha Veo.
    card_text = format_script_review_card(part2_detail)
    assert card_text.startswith("🎬 PARTE 2 — ")
    assert f"Premissa P2: {direction}" in card_text

    review_resp = client.post(
        f"/episode/{part2_key}/review",
        json={
            "stage": "SCRIPT",
            "decision": "APPROVED",
            "reviewer": "joao",
            "production_track": "veo_manual",
        },
        headers=_auth_headers(),
    )
    assert review_resp.status_code == 201

    # Confirma upload de slot + enfileiramento Veo com `part_number=2` e headline desligada.
    with patch.object(veo_resource_module, "DEFAULT_STORAGE_ROOT", tmp_path):
        put_resp = client.put(
            f"/veo/episode/{part2_key}/slots/0",
            files={"clip": ("shot0.mp4", b"fake-mp4-part2", "video/mp4")},
            headers=_auth_headers(),
        )
        assert put_resp.status_code == 200
        assemble_resp = client.post(
            f"/veo/episode/{part2_key}/assemble",
            data={"part_number": "2", "show_headline_card": "false"},
            headers=_auth_headers(),
        )
        assert assemble_resp.status_code == 202
        job = read_veo_job(part2_key, storage_root=tmp_path)
        assert job is not None
        assert job["options"]["part_number"] == 2
        assert job["options"]["show_headline_card"] is False


def test_part2_state_and_uniqueness_guards_across_locales() -> None:
    """Valida bloqueios 409 de pré-condição/duplicidade e isolamento por locale."""
    topic_key = _create_qualified_topic()

    part1_br_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]

    # Parte 1 ainda sem roteiro -> 409 ASE002002.
    unscripted_resp = client.post(
        f"/episode/{part1_br_key}/part2",
        json={"location_mode": "new_payoff"},
        headers=_auth_headers(),
    )
    assert unscripted_resp.status_code == 409
    assert unscripted_resp.json()["code"] == "ASE002002"

    _seed_part1_script(part1_br_key)
    fake_llm_br = _RecordingFakeLLM(
        _build_valid_script_dict(part_number=2, cliffhanger_hook=None)
    )
    with patch.object(
        episode_resource_module,
        "build_llm_provider_chain",
        side_effect=_make_fake_chain_builder(fake_llm_br),
    ):
        ok_br = client.post(
            f"/episode/{part1_br_key}/part2",
            json={"location_mode": "new_payoff"},
            headers=_auth_headers(),
        )
    assert ok_br.status_code == 201
    part2_br_key = ok_br.json()["episode_key"]

    # Parte 2 duplicada para mesma Parte 1 -> 409 ASE002003.
    dup_resp = client.post(
        f"/episode/{part1_br_key}/part2",
        json={"location_mode": "new_payoff"},
        headers=_auth_headers(),
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["code"] == "ASE002003"

    # Encadear Parte 3 a partir de uma Parte 2 -> 409 ASE002002.
    part3_resp = client.post(
        f"/episode/{part2_br_key}/part2",
        json={"location_mode": "new_payoff"},
        headers=_auth_headers(),
    )
    assert part3_resp.status_code == 409
    assert part3_resp.json()["code"] == "ASE002002"

    # Locale irmão (`en-US`) na mesma pauta continua livre para criar P1 + P2.
    part1_us_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "en-US"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _seed_part1_script(part1_us_key)
    us_part2_script = _build_valid_script_dict(part_number=2, cliffhanger_hook=None)
    us_part2_script["youtube_title"] = "Steve turned cafe outlets into an unlicensed startup"
    us_part2_script["engagement_cta"] = "Would you pay five bucks for his outlet? Drop a comment!"
    fake_llm_us = _RecordingFakeLLM(us_part2_script)
    with patch.object(
        episode_resource_module,
        "build_llm_provider_chain",
        side_effect=_make_fake_chain_builder(fake_llm_us),
    ):
        ok_us = client.post(
            f"/episode/{part1_us_key}/part2",
            json={"location_mode": "new_payoff"},
            headers=_auth_headers(),
        )
    assert ok_us.status_code == 201
    assert ok_us.json()["locale"] == "en-US"
    assert ok_us.json()["part_number"] == 2
    assert ok_us.json()["parent_episode_key"] == part1_us_key


class _NoOpStage:
    """Stub mínimo para estágios não exercitados no `PipelineOrchestrator`."""

    publishers_by_locale: dict[str, list[Any]] = {"pt-BR": [], "en-US": []}


def test_part2_failed_requeue_recovers_through_pipeline_orchestrator() -> None:
    """Valida `FAILED -> REQUEUE -> PipelineOrchestrator` retomando fluxo Parte 2."""
    topic_key = _create_qualified_topic()
    part1_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _seed_part1_script(part1_key)

    database_session = SessionLocal()
    try:
        ctx = Context(request_id="seed-failed-part2", db_session=database_session)
        repo = EpisodeRepository(ctx)
        parent = repo.get_by_key(part1_key)
        assert parent is not None
        child = repo.create(
            topic_id=parent.topic_id,
            locale="pt-BR",
            actor="studio_part2",
            reason="Seeded Part 2 for retry test",
            part_number=2,
            parent_episode_id=parent.id,
            continuation_direction="Carlão dobra a aposta no dia seguinte",
        )
        # Garante captura determinística pela fila ordenada por `created_at ASC`.
        child.created_at = datetime(2000, 1, 1, tzinfo=UTC)
        child.attempts = 3
        repo.update_status(child, EpisodeStatus.FAILED, "Simulated LLM timeout", "pytest")
        part2_key = child.episode_key
        database_session.commit()
    finally:
        database_session.close()

    requeue_resp = client.patch(
        f"/episode/{part2_key}",
        json={
            "action": "REQUEUE",
            "reason": "Retry Part 2 script generation",
            "actor": "studio_web",
        },
        headers=_auth_headers(),
    )
    assert requeue_resp.status_code == 200
    assert requeue_resp.json()["status"] == "IDEA_FETCHED"

    fake_llm = _RecordingFakeLLM(
        _build_valid_script_dict(part_number=2, cliffhanger_hook=None)
    )
    worker_session = SessionLocal()
    worker_ctx = Context(request_id="worker-part2-recovery", db_session=worker_session)
    reset_token = request_context_var.set(worker_ctx)
    try:
        chain = _make_fake_chain_builder(fake_llm)(worker_ctx)
        orchestrator = PipelineOrchestrator(
            curator=_NoOpStage(),  # type: ignore[arg-type]
            writers_room=WritersRoomController(llm_chain=chain),
            audio_pipeline=_NoOpStage(),  # type: ignore[arg-type]
            render_controller=_NoOpStage(),  # type: ignore[arg-type]
            publish_controller=_NoOpStage(),  # type: ignore[arg-type]
        )
        outcome = orchestrator.process_next_work_item()
        assert outcome == {
            "episode_key": part2_key,
            "stage": "writers_room",
            "outcome": "ok",
        }
    finally:
        request_context_var.reset(reset_token)
        worker_session.close()

    recovered = client.get(f"/episode/{part2_key}", headers=_auth_headers()).json()
    assert recovered["status"] == "SCRIPTED"
    assert recovered["part_number"] == 2
    assert recovered["parent_episode_key"] == part1_key
    assert recovered["prompt_version"] == PROMPT_VERSION_PART2
    assert recovered["script_json"]["part_number"] == 2
    assert "Carlão dobra a aposta no dia seguinte" in fake_llm.user_prompts[0]
