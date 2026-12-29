"""Testes de contrato HTTP e máquina de estados para o domínio `Episode`."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from fastapi.testclient import TestClient

from src.app import create_app
from src.config import get_settings
from src.constants import INTERNAL_TOKEN_HEADER
from src.database import Context, SessionLocal
from src.models.episode_status import EpisodeStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.turn_asset_repository import TurnAssetRepository

client = TestClient(create_app())


def _auth_headers() -> dict[str, str]:
    """Retorna o cabeçalho de autenticação interna válido para os testes."""
    return {INTERNAL_TOKEN_HEADER: get_settings().internal_token}


def _create_qualified_topic() -> str:
    """Cria uma pauta válida via API e devolve sua `topic_key`."""
    payload = {
        "title": "Big tech anuncia semana de 4 dias apenas para times de IA",
        "summary": "Anuncio gerou forte debate entre engenheiros e liderancas de produto.",
        "source_urls": ["https://exemplo.com/semana-4-dias-ia"],
        "verified_facts": ["Comunicado publicado oficialmente no blog da empresa."],
        "published_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "max_age_hours": 36,
        "brand_safety_score": 0.95,
        "friction_score": 0.90,
        "global_appeal": True,
        "dedup_fingerprint": sha256(str(uuid4()).encode()).hexdigest(),
    }
    response = client.post("/topic", json=payload, headers=_auth_headers())
    assert response.status_code == 201
    return response.json()["topic_key"]


def _force_episode_status(episode_key: str, target_status: str, attempts: int = 0) -> None:
    """Avança um episódio no banco para simular estágios intermediários nos testes."""
    database_session = SessionLocal()
    try:
        repository = EpisodeRepository(
            Context(request_id="test-setup", db_session=database_session)
        )
        episode = repository.get_by_key(episode_key)
        assert episode is not None
        episode.attempts = attempts
        repository.update_status(
            episode=episode,
            new_status_enumerator=target_status,
            reason="Test setup transition",
            actor="pytest",
        )
        database_session.commit()
    finally:
        database_session.close()


def test_post_episode_get_by_key_and_list_happy_path() -> None:
    """Valida criação em `pt-BR` e `en-US`, trilha inicial de eventos e listagem."""
    topic_key = _create_qualified_topic()

    br_response = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    )
    assert br_response.status_code == 201
    episode_key = br_response.json()["episode_key"]

    us_response = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "en-US"},
        headers=_auth_headers(),
    )
    assert us_response.status_code == 201

    detail_response = client.get(f"/episode/{episode_key}", headers=_auth_headers())
    assert detail_response.status_code == 200
    body = detail_response.json()
    assert "id" not in body
    assert body["episode_key"] == episode_key
    assert body["topic_key"] == topic_key
    assert body["status"] == "IDEA_FETCHED"
    assert body["total_cost_usd"] == 0.0
    assert len(body["status_events"]) == 1
    assert body["status_events"][0]["from_status"] is None
    assert body["status_events"][0]["to_status"] == "IDEA_FETCHED"

    list_response = client.get("/episodes?locale=pt-BR&limit=20&page=1", headers=_auth_headers())
    assert list_response.status_code == 200
    assert episode_key in [item["episode_key"] for item in list_response.json()]


def test_post_episode_unknown_topic_returns_404() -> None:
    """Garante retorno HTTP 404 (`ASE001001`) quando `topic_key` não existe."""
    response = client.post(
        "/episode",
        json={"topic_key": str(uuid4()), "locale": "pt-BR"},
        headers=_auth_headers(),
    )
    assert response.status_code == 404
    assert response.json()["code"] == "ASE001001"


def test_post_episode_duplicate_topic_locale_returns_409() -> None:
    """Garante unicidade do par `(topic_id, locale)` retornando HTTP 409."""
    topic_key = _create_qualified_topic()
    payload = {"topic_key": topic_key, "locale": "pt-BR"}

    assert client.post("/episode", json=payload, headers=_auth_headers()).status_code == 201
    duplicate_response = client.post("/episode", json=payload, headers=_auth_headers())

    assert duplicate_response.status_code == 409
    assert duplicate_response.json()["code"] == "ASE002003"


def test_review_in_invalid_status_returns_409() -> None:
    """Garante bloqueio ao revisar `SCRIPT` quando episódio ainda está em `IDEA_FETCHED`."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]

    response = client.post(
        f"/episode/{episode_key}/review",
        json={"stage": "SCRIPT", "decision": "APPROVED", "reviewer": "joao"},
        headers=_auth_headers(),
    )
    assert response.status_code == 409
    assert response.json()["code"] == "ASE002002"


def test_review_reject_locks_episode_in_final_status() -> None:
    """Valida transição `SCRIPTED -> REJECTED` e bloqueio 409 em mutação posterior."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _force_episode_status(episode_key, EpisodeStatus.SCRIPTED)

    reject_response = client.post(
        f"/episode/{episode_key}/review",
        json={
            "stage": "SCRIPT",
            "decision": "REJECTED",
            "reviewer": "joao",
            "notes": "Gancho fraco nos 3 primeiros segundos",
        },
        headers=_auth_headers(),
    )
    assert reject_response.status_code == 201
    assert reject_response.json()["decision"] == "REJECTED"

    detail_body = client.get(f"/episode/{episode_key}", headers=_auth_headers()).json()
    assert detail_body["status"] == "REJECTED"
    assert len(detail_body["status_events"]) == 3

    retry_review = client.post(
        f"/episode/{episode_key}/review",
        json={"stage": "SCRIPT", "decision": "APPROVED", "reviewer": "joao"},
        headers=_auth_headers(),
    )
    assert retry_review.status_code == 409
    assert retry_review.json()["code"] == "ASE002002"


def test_patch_requeue_failed_episode_resets_attempts() -> None:
    """Valida retomada idempotente de `FAILED -> IDEA_FETCHED` zerando `attempts`."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "en-US"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _force_episode_status(episode_key, EpisodeStatus.FAILED, attempts=3)

    response = client.patch(
        f"/episode/{episode_key}",
        json={"action": "REQUEUE", "reason": "Provider cooldown expired", "actor": "joao"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "IDEA_FETCHED"
    assert body["attempts"] == 0

def _seed_scripted_episode_with_cached_turns(episode_key: str) -> None:
    """Popula um roteiro válido de 7 turnos e simula WAVs já cacheados nos turnos 0 e 1."""
    sample_turns = [
        (
            "intelectual",
            "desprezo",
            0,
            "E fascinante ver a massa em panico com automacao corporativa quando "
            "ela apenas otimiza entregas medianas no mercado atual.",
        ),
        (
            "ira",
            "indignado",
            180,
            "Fala isso porque voce nunca teve que pagar aluguel atrasado depois "
            "de levar corte surpresa numa reuniao de cinco minutos.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Gente se o robo pagar meu boleto e responder email chato por mim eu "
            "ate compro pilha alcalina de marca.",
        ),
        (
            "intelectual",
            "desprezo",
            150,
            "Tipica mentalidade de escassez quem domina prompt e jargao financeiro "
            "sempre escala margem acima da media do setor inteiro.",
        ),
        (
            "ira",
            "indignado",
            200,
            "Voce vive numa bolha corporativa desconectada da realidade e quer dar "
            "aula de economia domestica para trabalhador cansado.",
        ),
        (
            "caotico",
            "chocado",
            140,
            "Espera ai se essa tecnologia fizer minha planilha sozinha eu aceito "
            "dividir porcao de batata murcha nessa mesa.",
        ),
        (
            "intelectual",
            "chocado",
            160,
            "Nao e simples planilha e arquitetura exponencial de alta performance "
            "e eu esqueci minha carteira no carro espera.",
        ),
    ]
    database_session = SessionLocal()
    try:
        ctx = Context(request_id="seed-script", db_session=database_session)
        ep_repo = EpisodeRepository(ctx)
        turn_repo = TurnAssetRepository(ctx)
        episode = ep_repo.get_by_key(episode_key)
        assert episode is not None
        episode.script_json = {
            "headline_card": "Debate sobre automacao no trabalho",
            "bgm_mood": "tense_comedic",
            "turns": [
                {
                    "index": idx,
                    "speaker": spk,
                    "emotion": emo,
                    "tts_style": "satirico",
                    "text": txt,
                    "interrupt_prev_ms": intr,
                    "camera_shot": "closeup",
                    "reaction_cutaway": None,
                    "sfx": None,
                }
                for idx, (spk, emo, intr, txt) in enumerate(sample_turns)
            ],
            "catchphrases_used": [],
            "callback_ref": None,
        }
        ep_repo.update_status(episode, EpisodeStatus.SCRIPTED, "Seeded script", "pytest")
        t0 = turn_repo.sync_turn_metadata(
            episode.id, 0, "intelectual", "desprezo", sample_turns[0][3]
        )
        t1 = turn_repo.sync_turn_metadata(episode.id, 1, "ira", "indignado", sample_turns[1][3])
        turn_repo.save_audio_and_alignment(t0, "storage/00.wav", 2500, {"words": []})
        turn_repo.save_audio_and_alignment(t1, "storage/01.wav", 2600, {"words": []})
        database_session.commit()
    finally:
        database_session.close()


def test_patch_turn_invalidates_only_edited_turn_and_enforces_word_budget() -> None:
    """Valida edição cirúrgica (200), preservação do turno vizinho, 404 e 422."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _seed_scripted_episode_with_cached_turns(episode_key)

    ok_response = client.patch(
        f"/episode/{episode_key}/turn/1",
        json={
            "text": (
                "Fala isso porque voce nunca precisou parcelar conta de luz "
                "depois de uma demissao coletiva anunciada por mensagem!"
            )
        },
        headers=_auth_headers(),
    )
    assert ok_response.status_code == 200
    assert "parcelar conta de luz" in ok_response.json()["turn"]["text"]

    # Confirma no banco: turno 0 continua com storage/00.wav; turno 1 foi invalidado!
    database_session = SessionLocal()
    try:
        ctx = Context(request_id="verify-cache", db_session=database_session)
        ep = EpisodeRepository(ctx).get_by_key(episode_key)
        assert ep is not None
        assets = TurnAssetRepository(ctx).list_by_episode(ep.id)
        assert assets[0].audio_path == "storage/00.wav"
        assert assets[1].audio_path is None
    finally:
        database_session.close()

    not_found = client.patch(
        f"/episode/{episode_key}/turn/99",
        json={"emotion": "chocado"},
        headers=_auth_headers(),
    )
    assert not_found.status_code == 404
    assert not_found.json()["code"] == "ASE002005"

    overflow = client.patch(
        f"/episode/{episode_key}/turn/1",
        json={"text": " ".join(["palavra"] * 26)},
        headers=_auth_headers(),
    )
    assert overflow.status_code == 422
    assert overflow.json()["code"] == "ASE002004"

    # Confirma recompilação automática de `veo_shots` e `veo_location_prompt`.
    detail_after_edit = client.get(f"/episode/{episode_key}", headers=_auth_headers()).json()
    script_after = detail_after_edit["script_json"]
    assert script_after["veo_location_prompt"]
    assert "parcelar conta de luz" in script_after["veo_shots"][1]["spoken_dialogue"]
    assert "parcelar conta de luz" in script_after["veo_shots"][1]["veo_prompt"]


def test_review_production_track_and_set_track_switch() -> None:
    """Valida roteamento `production_track` na aprovação e troca via `SET_TRACK`."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _force_episode_status(episode_key, EpisodeStatus.SCRIPTED)

    review_resp = client.post(
        f"/episode/{episode_key}/review",
        json={
            "stage": "SCRIPT",
            "decision": "APPROVED",
            "reviewer": "joao",
            "production_track": "veo_manual",
        },
        headers=_auth_headers(),
    )
    assert review_resp.status_code == 201
    detail = client.get(f"/episode/{episode_key}", headers=_auth_headers()).json()
    assert detail["status"] == "SCRIPT_APPROVED"
    assert detail["visual_renderer"] == "veo_manual"

    switch_resp = client.patch(
        f"/episode/{episode_key}",
        json={
            "action": "SET_TRACK",
            "production_track": "remotion_2d",
            "reason": "Operador mudou para 2D automatico",
            "actor": "studio_web",
        },
        headers=_auth_headers(),
    )
    assert switch_resp.status_code == 200
    assert switch_resp.json()["visual_renderer"] == "remotion_2d"

    invalid_switch = client.patch(
        f"/episode/{episode_key}",
        json={
            "action": "SET_TRACK",
            "reason": "Sem informar trilha",
            "actor": "studio_web",
        },
        headers=_auth_headers(),
    )
    assert invalid_switch.status_code == 400


def test_veo_slots_endpoints_and_assemble_from_slots(tmp_path) -> None:
    """Valida CRUD de `/veo/episode/{key}/slots`, character sheets e assemble via slots."""
    from unittest.mock import patch

    import src.resources.veo as veo_resource_module

    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _seed_scripted_episode_with_cached_turns(episode_key)

    with patch.object(veo_resource_module, "DEFAULT_STORAGE_ROOT", tmp_path):
        initial = client.get(f"/veo/episode/{episode_key}/slots", headers=_auth_headers())
        assert initial.status_code == 200
        assert initial.json()["expected_shots"] == 7
        assert initial.json()["uploaded_count"] == 0

        put_resp = client.put(
            f"/veo/episode/{episode_key}/slots/1",
            files={"clip": ("shot1.mp4", b"fake-mp4-bytes", "video/mp4")},
            headers=_auth_headers(),
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["uploaded_count"] == 1
        assert put_resp.json()["slots"][0]["shot_index"] == 1

        file_resp = client.get(
            f"/veo/episode/{episode_key}/slots/1/file",
            headers=_auth_headers(),
        )
        assert file_resp.status_code == 200
        assert file_resp.content == b"fake-mp4-bytes"

        assemble_resp = client.post(
            f"/veo/episode/{episode_key}/assemble",
            data={"include_bgm": "true", "show_headline_card": "true"},
            headers=_auth_headers(),
        )
        assert assemble_resp.status_code == 202
        assert assemble_resp.json()["status"] == "QUEUED"
        assert assemble_resp.json()["clips_count"] == 1

        from src.engines.veo_job_queue import read_veo_job

        job = read_veo_job(episode_key, storage_root=tmp_path)
        assert job is not None
        assert job["options"]["shot_indices"] == [1]

        del_resp = client.delete(
            f"/veo/episode/{episode_key}/slots/1",
            headers=_auth_headers(),
        )
        assert del_resp.status_code == 200
        assert del_resp.json()["uploaded_count"] == 0

    sheets_dir = tmp_path / "assets" / "scenes_3d" / "character_sheets"
    sheets_dir.mkdir(parents=True)
    (sheets_dir / "enzo.jpeg").write_bytes(b"fake-enzo-jpeg")
    with patch.object(veo_resource_module, "DEFAULT_ASSETS_ROOT", tmp_path / "assets"):
        invalid_sheet = client.get("/veo/character-sheets/unknown", headers=_auth_headers())
        assert invalid_sheet.status_code == 404
        valid_sheet = client.get("/veo/character-sheets/intelectual", headers=_auth_headers())
        assert valid_sheet.status_code == 200
        assert valid_sheet.content == b"fake-enzo-jpeg"