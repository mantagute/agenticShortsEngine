"""Testes de idempotência e isolamento parcial de falhas do `PublishController`."""

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from src.controllers.publish_controller import PublishController
from src.database import Context, SessionLocal, request_context_var
from src.errors import InvalidEpisodeTransition, ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.ports.publish_port import PlatformId, PublishedVideoResult, PublishVideoRequest
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository


class _HealthyYouTubeStub:
    """Simula publicação YouTube bem-sucedida contabilizando chamadas."""

    platform: PlatformId = "youtube"

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self.calls = 0
        self.last_request: PublishVideoRequest | None = None

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Retorna ID e URL fictícios do Short publicado."""
        self.last_request = request
        self.calls += 1
        return PublishedVideoResult(
            platform="youtube",
            provider_name=self.provider_name,
            external_video_id="yt-12345",
            external_url="https://www.youtube.com/shorts/yt-12345",
            quota_units=1600,
        )


class _FailOnceTikTokStub:
    """Falha na 1ª tentativa (503 transitório) e publica na 2ª."""

    platform: PlatformId = "tiktok"

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self.calls = 0
        self.should_fail = True

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Levanta `ProviderCallError` uma única vez e depois conclui o envio."""
        del request
        self.calls += 1
        if self.should_fail:
            self.should_fail = False
            raise ProviderCallError(self.provider_name, "TikTok 503 temporary", 503)
        return PublishedVideoResult(
            platform="tiktok",
            provider_name=self.provider_name,
            external_video_id="tt-999",
            external_url="https://www.tiktok.com/@canal/video/tt-999",
            quota_units=1,
        )


def _seed_episode_for_publish(context: Context, video_path: Path, status: str) -> str:
    """Cria `Topic` e `Episode` com `.mp4` stub pronto para o `PublishController`."""
    suffix = uuid4().hex[:8]
    topic = TopicRepository(context).create(
        topic_data={
            "title": f"Pauta publish {suffix}",
            "summary": "Teste de publicacao multi-plataforma idempotente.",
            "source_urls": [f"https://exemplo.com/pub-{suffix}"],
            "verified_facts": ["Fato verificado."],
            "published_at": datetime.now(UTC),
            "max_age_hours": 36,
            "brand_safety_score": 0.95,
            "friction_score": 0.9,
            "global_appeal": True,
            "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
        },
        status_enumerator=TopicStatus.QUALIFIED,
    )
    episode_repo = EpisodeRepository(context)
    episode = episode_repo.create(topic.id, "pt-BR", "pytest")
    episode.headline_card = "Debate de teste"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    video_path.write_bytes(b"fake-final-mp4")
    episode.render_path = str(video_path)
    episode_repo.update_status(episode, status, "Test setup", "pytest")
    context.db_session.commit()
    return episode.episode_key


def test_publish_controller_fans_out_isolates_failure_and_retries_idempotently(
    tmp_path: Path,
) -> None:
    """Falha no TikTok não derruba YouTube; retry reenvia apenas o TikTok."""
    suffix = uuid4().hex[:8]
    yt_stub = _HealthyYouTubeStub(f"yt_stub_{suffix}")
    tt_stub = _FailOnceTikTokStub(f"tt_stub_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-publish-fanout", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode_for_publish(
            context,
            tmp_path / "final.mp4",
            EpisodeStatus.PUBLISHED,
        )
        controller = PublishController(
            publishers_by_locale={"pt-BR": [yt_stub, tt_stub]},
        )

        first_result = controller.publish_episode(episode_key)
        first_by_platform = {item["platform"]: item for item in first_result["publications"]}
        assert first_by_platform["youtube"]["status"] == "PUBLISHED"
        assert first_by_platform["tiktok"]["status"] == "FAILED"
        assert first_result["episode"]["youtube_video_id"] == "yt-12345"
        assert yt_stub.calls == 1
        assert tt_stub.calls == 1

        second_result = controller.publish_episode(episode_key)
        second_by_platform = {item["platform"]: item for item in second_result["publications"]}
        assert second_by_platform["youtube"]["status"] == "ALREADY_PUBLISHED"
        assert second_by_platform["tiktok"]["status"] == "PUBLISHED"
        assert yt_stub.calls == 1
        assert tt_stub.calls == 2

        dto_publications = {
            item["platform"]: item for item in second_result["episode"]["publications"]
        }
        assert dto_publications["youtube"]["status"] == "PUBLISHED"
        assert (
            dto_publications["youtube"]["external_url"]
            == "https://www.youtube.com/shorts/yt-12345"
        )
        assert dto_publications["tiktok"]["status"] == "PUBLISHED"
        assert dto_publications["tiktok"]["last_error"] is None
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_publish_controller_rejects_unapproved_episode(tmp_path: Path) -> None:
    """Bloqueia publicação de episódio ainda não aprovado no Estágio 2."""
    database_session = SessionLocal()
    context = Context(request_id="test-publish-409", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode_for_publish(
            context,
            tmp_path / "final.mp4",
            EpisodeStatus.AWAITING_APPROVAL,
        )
        controller = PublishController(publishers_by_locale={"pt-BR": []})
        with pytest.raises(InvalidEpisodeTransition):
            controller.publish_episode(episode_key)
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_publish_controller_builds_clean_description_with_cta_source_and_dynamic_tags(
    tmp_path: Path,
) -> None:
    """Descrição usa CTA + nome do portal sem URL crua e inclui tags do roteiro."""
    suffix = uuid4().hex[:8]
    yt_stub = _HealthyYouTubeStub(f"yt_meta_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-publish-meta", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode_for_publish(
            context,
            tmp_path / "final.mp4",
            EpisodeStatus.PUBLISHED,
        )
        episode = EpisodeRepository(context).get_by_key(episode_key)
        assert episode is not None
        episode.topic.source_urls = ["https://www.cnbc.com/2026/12/24/holiday-retail.html"]
        episode.script_json = {
            "catchphrases_used": ["elasticidade de mercado", "ajuste sazonal"],
            "callback_ref": "árvore de Natal",
        }
        database_session.commit()

        controller = PublishController(publishers_by_locale={"pt-BR": [yt_stub]})
        controller.publish_episode(episode_key)

        assert yt_stub.last_request is not None
        req = yt_stub.last_request
        assert "Quem tem razão nessa discussão? Comenta aí!" in req.description
        assert "Fonte: CNBC" in req.description
        assert "https://" not in req.description
        assert "#Shorts #Economia #Financas #Satira #Comedia" in req.description
        assert "elasticidade de mercado" in req.tags
        assert "ajuste sazonal" in req.tags
        assert "árvore de Natal" in req.tags
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_publish_controller_prefers_youtube_title_and_custom_cta(tmp_path: Path) -> None:
    """Quando `script_json` define `youtube_title` e `engagement_cta`, eles têm prioridade."""
    suffix = uuid4().hex[:8]
    yt_stub = _HealthyYouTubeStub(f"yt_pack_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-publish-packaging", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode_for_publish(
            context,
            tmp_path / "final.mp4",
            EpisodeStatus.PUBLISHED,
        )
        episode = EpisodeRepository(context).get_by_key(episode_key)
        assert episode is not None
        episode.headline_card = "Salários reais têm a pior queda no Reino Unido"
        episode.script_json = {
            "youtube_title": "Salário derretendo e o Enzo achando lindo",
            "engagement_cta": "O Enzo tá certo ou viajou nessa? Comenta!",
        }
        database_session.commit()

        controller = PublishController(publishers_by_locale={"pt-BR": [yt_stub]})
        controller.publish_episode(episode_key)

        assert yt_stub.last_request is not None
        req = yt_stub.last_request
        assert req.title == "Salário derretendo e o Enzo achando lindo"
        assert req.description.startswith(
            "O Enzo tá certo ou viajou nessa? Comenta!"
        )
        assert req.title not in req.description
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_publish_controller_uploads_to_r2_before_instagram_publish(tmp_path: Path) -> None:
    """Sobe `final.mp4` no R2 e injeta URL pública antes de chamar o Instagram."""

    class _FakeR2Uploader:
        def __init__(self) -> None:
            self.uploads: list[tuple[str, Path]] = []
            self.deleted: list[str] = []

        def upload_episode_video(self, episode_key: str, video_path: Path) -> str:
            self.uploads.append((episode_key, video_path))
            return f"https://media.r2.dev/episodes/{episode_key}/final.mp4"

        def delete_episode_video(self, episode_key: str) -> None:
            self.deleted.append(episode_key)

    class _HealthyInstagramStub:
        platform: PlatformId = "instagram"

        def __init__(self, provider_name: str) -> None:
            self.provider_name = provider_name
            self.last_request: PublishVideoRequest | None = None

        def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
            self.last_request = request
            return PublishedVideoResult(
                platform="instagram",
                provider_name=self.provider_name,
                external_video_id="ig-777",
                external_url="https://www.instagram.com/reel/ig-777/",
                quota_units=1,
            )

    suffix = uuid4().hex[:8]
    r2_stub = _FakeR2Uploader()
    ig_stub = _HealthyInstagramStub(f"ig_stub_{suffix}")
    video_path = tmp_path / "final.mp4"

    database_session = SessionLocal()
    context = Context(request_id="test-publish-r2", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode_for_publish(
            context,
            video_path,
            EpisodeStatus.PUBLISHED,
        )
        controller = PublishController(
            publishers_by_locale={"pt-BR": [ig_stub]},
            public_media_base_url=None,
            media_uploader=r2_stub,
        )
        result = controller.publish_episode(episode_key)

        assert r2_stub.uploads == [(episode_key, video_path)]
        assert r2_stub.deleted == [episode_key]
        assert ig_stub.last_request is not None
        assert (
            ig_stub.last_request.public_video_url
            == f"https://media.r2.dev/episodes/{episode_key}/final.mp4"
        )
        assert result["publications"][0]["status"] == "PUBLISHED"
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_publish_controller_appends_part2_hook_only_for_part1(tmp_path: Path) -> None:
    """Injeta CTA de PARTE 2 quando `part_number == 1`, sem duplicar se já existir."""
    suffix = uuid4().hex[:8]
    yt_stub = _HealthyYouTubeStub(f"yt_part_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-publish-part2-hook", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        # 1. pt-BR com part_number=1 -> adiciona gancho PARTE 2.
        ep_pt1 = _seed_episode_for_publish(
            context,
            tmp_path / "pt1.mp4",
            EpisodeStatus.PUBLISHED,
        )
        ep_obj = EpisodeRepository(context).get_by_key(ep_pt1)
        assert ep_obj is not None
        ep_obj.script_json = {
            "part_number": 1,
            "engagement_cta": "O Enzo tá certo nisso?",
        }
        database_session.commit()

        PublishController(publishers_by_locale={"pt-BR": [yt_stub]}).publish_episode(ep_pt1)
        assert yt_stub.last_request is not None
        assert 'Comenta "PARTE 2"' in yt_stub.last_request.description

        # 2. pt-BR com part_number=1 e CTA já citando Parte 2 -> não duplica.
        ep_dup = _seed_episode_for_publish(
            context,
            tmp_path / "pt1dup.mp4",
            EpisodeStatus.PUBLISHED,
        )
        ep_dup_obj = EpisodeRepository(context).get_by_key(ep_dup)
        assert ep_dup_obj is not None
        ep_dup_obj.script_json = {
            "part_number": 1,
            "engagement_cta": "Quer ver a Parte 2? Comenta aqui!",
        }
        database_session.commit()

        PublishController(publishers_by_locale={"pt-BR": [yt_stub]}).publish_episode(ep_dup)
        assert yt_stub.last_request is not None
        assert yt_stub.last_request.description.lower().count("parte 2") == 1

        # 3. part_number=2 -> não injeta gancho de Parte 2.
        ep_p2 = _seed_episode_for_publish(
            context,
            tmp_path / "p2.mp4",
            EpisodeStatus.PUBLISHED,
        )
        ep_p2_obj = EpisodeRepository(context).get_by_key(ep_p2)
        assert ep_p2_obj is not None
        ep_p2_obj.script_json = {
            "part_number": 2,
            "engagement_cta": "E agora, quem ganhou?",
        }
        database_session.commit()

        PublishController(publishers_by_locale={"pt-BR": [yt_stub]}).publish_episode(ep_p2)
        assert yt_stub.last_request is not None
        assert "PARTE 2" not in yt_stub.last_request.description

        # 4. en-US com part_number=1 -> injeta gancho em inglês.
        ep_en1 = _seed_episode_for_publish(
            context,
            tmp_path / "en1.mp4",
            EpisodeStatus.PUBLISHED,
        )
        ep_en1_obj = EpisodeRepository(context).get_by_key(ep_en1)
        assert ep_en1_obj is not None
        ep_en1_obj.locale = "en-US"
        ep_en1_obj.script_json = {
            "part_number": 1,
            "engagement_cta": "Is Brad completely out of touch?",
        }
        database_session.commit()

        PublishController(publishers_by_locale={"en-US": [yt_stub]}).publish_episode(ep_en1)
        assert yt_stub.last_request is not None
        assert 'Drop "PART 2"' in yt_stub.last_request.description

        # 5. part_number=None (Sem selo) -> não injeta gancho de Parte 2.
        ep_none = _seed_episode_for_publish(
            context,
            tmp_path / "none.mp4",
            EpisodeStatus.PUBLISHED,
        )
        ep_none_obj = EpisodeRepository(context).get_by_key(ep_none)
        assert ep_none_obj is not None
        ep_none_obj.script_json = {
            "part_number": None,
            "engagement_cta": "Qual sua opinião?",
        }
        database_session.commit()

        PublishController(publishers_by_locale={"pt-BR": [yt_stub]}).publish_episode(ep_none)
        assert yt_stub.last_request is not None
        assert "PARTE 2" not in yt_stub.last_request.description
    finally:
        request_context_var.reset(reset_token)
        database_session.close()
