"""Testes unitários offline dos conectores YouTube, Instagram Reels, TikTok e factory."""

import json
from pathlib import Path

import httpx2
import pytest

from src.config import Settings
from src.connectors.r2_uploader import R2MediaUploader
from src.connectors.social_publishers import (
    FacebookReelsPublisher,
    InstagramReelsPublisher,
    TikTokPublisher,
)
from src.connectors.supabase_uploader import SupabaseMediaUploader
from src.connectors.youtube_publisher import YouTubePublisher
from src.controllers.publish_factory import build_media_uploader, build_publishers_by_locale
from src.errors import ProviderCallError
from src.ports.publish_port import PublishVideoRequest


def _sample_request(
    tmp_path: Path,
    public_video_url: str | None = None,
    title: str = "Enzo defende café de R$ 30 enquanto Carlão paga boleto",
) -> PublishVideoRequest:
    """Cria `PublishVideoRequest` com arquivo `.mp4` stub em disco."""
    video_path = tmp_path / "final.mp4"
    video_path.write_bytes(b"fake-mp4-binary-stream")
    return PublishVideoRequest(
        episode_key="ep-pub-test",
        locale="pt-BR",
        title=title,
        description="Descrição de teste.",
        video_path=video_path,
        tags=("Shorts", "Comedia"),
        public_video_url=public_video_url,
        privacy_status="public",
    )


def test_youtube_publisher_resumable_upload_and_shorts_title(tmp_path: Path) -> None:
    """Executa OAuth refresh + upload resumável 2-passos garantindo `#Shorts` no título."""
    captured_metadata: dict = {}

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx2.Response(200, json={"access_token": "tok-yt-1"})
        if request.method == "POST" and "upload/youtube/v3/videos" in str(request.url):
            captured_metadata.update(json.loads(request.content.decode("utf-8")))
            return httpx2.Response(
                200,
                headers={"Location": "https://upload.example/session-1"},
            )
        if request.method == "PUT" and str(request.url) == "https://upload.example/session-1":
            return httpx2.Response(200, json={"id": "yt-abc123"})
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        publisher = YouTubePublisher(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        )
        result = publisher.publish_video(_sample_request(tmp_path))

    assert "#Shorts" in captured_metadata["snippet"]["title"]
    assert captured_metadata["snippet"]["categoryId"] == "23"
    assert captured_metadata["snippet"]["defaultLanguage"] == "pt-BR"
    assert captured_metadata["snippet"]["defaultAudioLanguage"] == "pt-BR"
    assert result.platform == "youtube"
    assert result.external_video_id == "yt-abc123"
    assert result.external_url == "https://www.youtube.com/shorts/yt-abc123"
    assert result.quota_units == 1600


def test_youtube_publisher_fetch_top_comments() -> None:
    """Extrai textos de `commentThreads.list` para alimentar o Grounding Social."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx2.Response(200, json={"access_token": "tok-yt-2"})
        if "youtube/v3/commentThreads" in str(request.url):
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "topLevelComment": {
                                    "snippet": {"textDisplay": "O Carlão sou eu toda segunda!"}
                                }
                            }
                        },
                        {
                            "snippet": {
                                "topLevelComment": {
                                    "snippet": {"textDisplay": "Esse Enzo é igual meu chefe"}
                                }
                            }
                        },
                    ]
                },
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        comments = YouTubePublisher(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        ).fetch_top_comments("yt-abc123", max_results=5)

    assert comments == ["O Carlão sou eu toda segunda!", "Esse Enzo é igual meu chefe"]


def test_youtube_publisher_fetch_video_statistics() -> None:
    """Extrai `views`, `likes` e `comment_count` via `videos.list`."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx2.Response(200, json={"access_token": "tok-yt-3"})
        if "youtube/v3/videos" in str(request.url):
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {
                            "statistics": {
                                "viewCount": "4200",
                                "likeCount": "310",
                                "commentCount": "48",
                            }
                        }
                    ]
                },
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        stats = YouTubePublisher(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        ).fetch_video_statistics("yt-abc123")

    assert stats == {"views": 4200, "likes": 310, "comment_count": 48}


def test_youtube_publisher_verify_credentials_returns_channel_info() -> None:
    """Valida OAuth2 e retorna `channel_id` e `channel_title` via `channels.list`."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx2.Response(200, json={"access_token": "tok-yt-check"})
        if "youtube/v3/channels" in str(request.url):
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "UC123456",
                            "snippet": {"title": "Canal Satira BR"},
                        }
                    ]
                },
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        info = YouTubePublisher(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        ).verify_credentials()

    assert info == {
        "provider": "youtube_v3:br",
        "channel_id": "UC123456",
        "channel_title": "Canal Satira BR",
    }


def test_youtube_publisher_verify_credentials_raises_on_oauth_error() -> None:
    """Falha de OAuth (`invalid_grant`) levanta `ProviderCallError`."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        del request
        return httpx2.Response(400, json={"error": "invalid_grant"})

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        publisher = YouTubePublisher(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="bad-ref",
            http_client=mock_client,
        )
        with pytest.raises(ProviderCallError, match="OAuth token refresh failed"):
            publisher.verify_credentials()


def test_instagram_reels_publisher_creates_polls_and_publishes(tmp_path: Path) -> None:
    """Exige URL HTTPS pública, faz polling do container e publica o Reel."""
    no_url_publisher = InstagramReelsPublisher(
        locale_tag="br",
        ig_account_id="ig-1",
        access_token="ig-tok",
    )
    with pytest.raises(ProviderCallError, match="PUBLIC_MEDIA_BASE_URL"):
        no_url_publisher.publish_video(_sample_request(tmp_path, public_video_url=None))

    statuses = iter(["IN_PROGRESS", "FINISHED"])

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "POST" and url.endswith("/ig-1/media"):
            return httpx2.Response(200, json={"id": "ct-1"})
        if request.method == "GET" and "/ct-1" in url:
            return httpx2.Response(200, json={"status_code": next(statuses)})
        if request.method == "POST" and url.endswith("/ig-1/media_publish"):
            return httpx2.Response(200, json={"id": "ig-999"})
        if request.method == "GET" and "/ig-999" in url:
            return httpx2.Response(
                200,
                json={"permalink": "https://www.instagram.com/reel/Cxyz123AbC/"},
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        result = InstagramReelsPublisher(
            locale_tag="br",
            ig_account_id="ig-1",
            access_token="ig-tok",
            poll_interval_seconds=0.0,
            http_client=mock_client,
        ).publish_video(
            _sample_request(tmp_path, public_video_url="https://cdn.example/ep/final.mp4")
        )

    assert result.platform == "instagram"
    assert result.external_video_id == "ig-999"
    assert result.external_url == "https://www.instagram.com/reel/Cxyz123AbC/"


def test_tiktok_publisher_draft_and_direct_modes(tmp_path: Path) -> None:
    """Suporta envio para Inbox/Draft e Direct Post com `Content-Range`."""
    captured_requests: list[tuple[str, dict, dict[str, str]]] = []

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "POST":
            captured_requests.append(
                (url, json.loads(request.content.decode("utf-8")), dict(request.headers))
            )
            return httpx2.Response(
                200,
                json={"data": {"publish_id": "tt-77", "upload_url": "https://tt.upload/slot"}},
            )
        if request.method == "PUT" and url == "https://tt.upload/slot":
            assert "content-range" in request.headers
            return httpx2.Response(200)
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        draft_res = TikTokPublisher(
            locale_tag="br",
            access_token="tt-tok",
            publish_mode="draft",
            http_client=mock_client,
        ).publish_video(_sample_request(tmp_path))

        direct_res = TikTokPublisher(
            locale_tag="br",
            access_token="tt-tok",
            publish_mode="direct",
            http_client=mock_client,
        ).publish_video(_sample_request(tmp_path))

    assert "/inbox/video/init/" in captured_requests[0][0]
    assert "post_info" not in captured_requests[0][1]
    assert "/publish/video/init/" in captured_requests[1][0]
    assert captured_requests[1][1]["post_info"]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert draft_res.external_video_id == "tt-77"
    assert direct_res.platform == "tiktok"


def test_build_publishers_by_locale_enables_only_configured_platforms() -> None:
    """Factory opt-in ativa somente redes com credenciais presentes no `Settings`."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://x",
        INTERNAL_TOKEN="tok",
        YOUTUBE_BR_CLIENT_ID="id",
        YOUTUBE_BR_CLIENT_SECRET="sec",
        YOUTUBE_BR_REFRESH_TOKEN="ref",
        FACEBOOK_BR_PAGE_ID="1455150277688741",
        FACEBOOK_BR_ACCESS_TOKEN="fb-br",
        TIKTOK_US_ACCESS_TOKEN="tt-us",
    )
    publishers = build_publishers_by_locale(settings)

    assert [pub.platform for pub in publishers["pt-BR"]] == ["youtube", "facebook"]
    assert [pub.platform for pub in publishers["en-US"]] == ["tiktok"]


def test_r2_media_uploader_signs_sigv4_put_and_returns_public_url(tmp_path: Path) -> None:
    """Assina PUT com AWS SigV4 (protocolo S3 do Cloudflare R2) e retorna URL pública."""
    video_path = tmp_path / "final.mp4"
    video_path.write_bytes(b"fake-r2-mp4-bytes")
    captured: dict[str, str] = {}

    def _handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization", "")
        captured["amz_date"] = request.headers.get("x-amz-date", "")
        captured["amz_sha256"] = request.headers.get("x-amz-content-sha256", "")
        return httpx2.Response(200)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        uploader = R2MediaUploader(
            account_id="acc-1",
            access_key_id="key-1",
            secret_access_key="secret-1",
            bucket_name="ase-media",
            public_media_base_url="https://media.example.com/",
            http_client=mock_client,
        )
        public_url = uploader.upload_episode_video("ep-r2", video_path)

    assert captured["method"] == "PUT"
    assert captured["url"] == "https://acc-1.r2.cloudflarestorage.com/ase-media/episodes/ep-r2/final.mp4"
    assert captured["authorization"].startswith("AWS4-HMAC-SHA256 Credential=key-1/")
    assert captured["amz_date"] != ""
    assert len(captured["amz_sha256"]) == 64
    assert public_url == "https://media.example.com/episodes/ep-r2/final.mp4"


def test_instagram_reels_publisher_verify_credentials_returns_username() -> None:
    """Consulta `id` e `username` da conta IG Business na Meta Graph API."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "/ig-1" in str(request.url) and request.url.params.get("fields") == "id,username":
            return httpx2.Response(200, json={"id": "ig-1", "username": "mesadocaos3d"})
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        info = InstagramReelsPublisher(
            locale_tag="br",
            ig_account_id="ig-1",
            access_token="ig-tok",
            http_client=mock_client,
        ).verify_credentials()

    assert info == {
        "provider": "instagram_reels:br",
        "account_id": "ig-1",
        "username": "mesadocaos3d",
    }


def test_build_media_uploader_opt_in() -> None:
    """Factory R2 retorna `None` sem credenciais completas e instancia com todas."""
    settings_empty = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://x",
        INTERNAL_TOKEN="tok",
    )
    assert build_media_uploader(settings_empty) is None

    settings_r2 = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://x",
        INTERNAL_TOKEN="tok",
        R2_ACCOUNT_ID="acc-1",
        R2_ACCESS_KEY_ID="key-1",
        R2_SECRET_ACCESS_KEY="secret-1",
        R2_BUCKET_NAME="ase-media",
        PUBLIC_MEDIA_BASE_URL="https://media.example.com",
    )
    uploader = build_media_uploader(settings_r2)
    assert isinstance(uploader, R2MediaUploader)

    settings_supabase = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://x",
        INTERNAL_TOKEN="tok",
        SUPABASE_URL="https://proj.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="sb-secret-key",
        SUPABASE_STORAGE_BUCKET="ase-media",
    )
    sb_uploader = build_media_uploader(settings_supabase)
    assert isinstance(sb_uploader, SupabaseMediaUploader)


def test_supabase_media_uploader_uploads_with_upsert_and_returns_public_url(
    tmp_path: Path,
) -> None:
    """Envia `.mp4` com `x-upsert: true` para o Supabase Storage e retorna URL pública."""
    video_path = tmp_path / "final.mp4"
    video_path.write_bytes(b"fake-sb-mp4-bytes")
    captured: dict[str, str] = {}

    def _handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization", "")
        captured["apikey"] = request.headers.get("apikey", "")
        captured["content_type"] = request.headers.get("content-type", "")
        captured["x_upsert"] = request.headers.get("x-upsert", "")
        return httpx2.Response(200, json={"Key": "ase-media/episodes/ep-sb/final.mp4"})

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        uploader = SupabaseMediaUploader(
            supabase_url="https://proj.supabase.co/",
            service_role_key="sb-service-key",
            bucket_name="ase-media",
            http_client=mock_client,
        )
        public_url = uploader.upload_episode_video("ep-sb", video_path)

    assert captured["method"] == "POST"
    assert (
        captured["url"]
        == "https://proj.supabase.co/storage/v1/object/ase-media/episodes/ep-sb/final.mp4"
    )
    assert captured["authorization"] == "Bearer sb-service-key"
    assert captured["apikey"] == "sb-service-key"
    assert captured["content_type"] == "video/mp4"
    assert captured["x_upsert"] == "true"
    assert (
        public_url
        == "https://proj.supabase.co/storage/v1/object/public/ase-media/episodes/ep-sb/final.mp4"
    )


def test_facebook_reels_publisher_starts_uploads_and_publishes(tmp_path: Path) -> None:
    """Executa troca por Page Access Token e fluxo `start -> rupload -> finish`."""
    calls: list[tuple[str, str]] = []

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        calls.append((request.method, url))
        if request.method == "GET" and "/page-1" in url:
            return httpx2.Response(
                200,
                json={"id": "page-1", "name": "Mesa do Caos", "access_token": "page-tok-1"},
            )
        if request.method == "POST" and url.endswith("/page-1/video_reels"):
            body = request.content.decode("utf-8")
            if "upload_phase=start" in body:
                return httpx2.Response(
                    200,
                    json={
                        "video_id": "fb-reel-42",
                        "upload_url": "https://rupload.facebook.com/video-upload/fb-reel-42",
                    },
                )
            if "upload_phase=finish" in body:
                assert "video_state=PUBLISHED" in body
                assert "video_id=fb-reel-42" in body
                return httpx2.Response(200, json={"success": True})
        if request.method == "POST" and url == "https://rupload.facebook.com/video-upload/fb-reel-42":
            assert request.headers.get("authorization") == "OAuth page-tok-1"
            assert request.headers.get("offset") == "0"
            return httpx2.Response(200, json={"success": True})
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        result = FacebookReelsPublisher(
            locale_tag="br",
            page_id="page-1",
            access_token="sys-tok",
            http_client=mock_client,
        ).publish_video(_sample_request(tmp_path))

    assert len(calls) == 4
    assert result.platform == "facebook"
    assert result.provider_name == "facebook_reels:br"
    assert result.external_video_id == "fb-reel-42"
    assert result.external_url == "https://www.facebook.com/reel/fb-reel-42/"


def test_facebook_reels_publisher_verify_credentials_returns_page_name() -> None:
    """Valida acesso à Página do Facebook e retorno do Page Access Token."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        if "/page-1" in str(request.url):
            return httpx2.Response(
                200,
                json={"id": "page-1", "name": "Mesa do Caos", "access_token": "page-tok-1"},
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        info = FacebookReelsPublisher(
            locale_tag="br",
            page_id="page-1",
            access_token="sys-tok",
            http_client=mock_client,
        ).verify_credentials()

    assert info == {
        "provider": "facebook_reels:br",
        "page_id": "page-1",
        "page_name": "Mesa do Caos",
    }


def test_supabase_media_uploader_deletes_episode_video() -> None:
    """Envia `DELETE` autenticado para liberar espaço no bucket após o Reel publicar."""
    captured: dict[str, str] = {}

    def _handler(request: httpx2.Request) -> httpx2.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization", "")
        captured["apikey"] = request.headers.get("apikey", "")
        return httpx2.Response(200)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        uploader = SupabaseMediaUploader(
            supabase_url="https://proj.supabase.co/",
            service_role_key="sb-service-key",
            bucket_name="ase-media",
            http_client=mock_client,
        )
        uploader.delete_episode_video("ep-sb")

    assert captured["method"] == "DELETE"
    assert (
        captured["url"]
        == "https://proj.supabase.co/storage/v1/object/ase-media/episodes/ep-sb/final.mp4"
    )
    assert captured["authorization"] == "Bearer sb-service-key"
    assert captured["apikey"] == "sb-service-key"


def test_tiktok_publisher_refreshes_token_and_verifies_credentials(tmp_path: Path) -> None:
    """Renova `access_token` via `refresh_token`, consulta `user/info` e envia em draft."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "POST" and url == "https://open.tiktokapis.com/v2/oauth/token/":
            return httpx2.Response(
                200,
                json={"access_token": "tt-fresh-1", "refresh_token": "tt-ref-rotated"},
            )
        if request.method == "GET" and url.startswith("https://open.tiktokapis.com/v2/user/info/"):
            assert request.headers.get("authorization") == "Bearer tt-fresh-1"
            return httpx2.Response(
                200,
                json={"data": {"user": {"open_id": "oid-1", "display_name": "Mesa do Caos"}}},
            )
        if request.method == "POST" and url.endswith("/v2/post/publish/inbox/video/init/"):
            assert request.headers.get("authorization") == "Bearer tt-fresh-1"
            return httpx2.Response(
                200,
                json={
                    "data": {
                        "publish_id": "tt-ref-99",
                        "upload_url": "https://tt.upload/slot-ref",
                    }
                },
            )
        if request.method == "PUT" and url == "https://tt.upload/slot-ref":
            return httpx2.Response(200)
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        publisher = TikTokPublisher(
            locale_tag="br",
            publish_mode="draft",
            client_key="ck-1",
            client_secret="cs-1",
            refresh_token="rt-old",
            http_client=mock_client,
        )
        info = publisher.verify_credentials()
        result = publisher.publish_video(_sample_request(tmp_path))

    assert info == {
        "provider": "tiktok_v2:br",
        "open_id": "oid-1",
        "display_name": "Mesa do Caos",
    }
    assert publisher.refresh_token == "tt-ref-rotated"
    assert result.platform == "tiktok"
    assert result.external_video_id == "tt-ref-99"


def test_build_publishers_by_locale_enables_tiktok_via_refresh_token() -> None:
    """Factory ativa `TikTokPublisher` quando há `client_key`, `client_secret` e `refresh_token`."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://x",
        INTERNAL_TOKEN="tok",
        TIKTOK_CLIENT_KEY="ck",
        TIKTOK_CLIENT_SECRET="cs",
        TIKTOK_BR_REFRESH_TOKEN="rt-br",
    )
    publishers = build_publishers_by_locale(settings)

    assert [pub.platform for pub in publishers["pt-BR"]] == ["tiktok"]


def test_tiktok_publisher_persists_rotated_refresh_token_and_caches_access_token(
    tmp_path: Path,
) -> None:
    """Persiste `refresh_token` rotacionado, usa cache de `access_token` e respeita novo seed."""
    cache_path = tmp_path / "tiktok_oauth_br.json"
    refresh_tokens_sent: list[str] = []

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "POST" and url == "https://open.tiktokapis.com/v2/oauth/token/":
            body = request.content.decode("utf-8")
            for pair in body.split("&"):
                if pair.startswith("refresh_token="):
                    refresh_tokens_sent.append(pair.split("=", 1)[1])
            step = len(refresh_tokens_sent)
            return httpx2.Response(
                200,
                json={
                    "access_token": f"tt-access-{step}",
                    "refresh_token": f"tt-rotated-{step}",
                    "expires_in": 86400,
                },
            )
        if request.method == "GET" and url.startswith("https://open.tiktokapis.com/v2/user/info/"):
            return httpx2.Response(
                200,
                json={"data": {"user": {"open_id": "oid-1", "display_name": "Mesa do Caos"}}},
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        # 1ª instância: faz refresh com o seed do .env e salva em disco.
        pub1 = TikTokPublisher(
            locale_tag="br",
            client_key="ck",
            client_secret="cs",
            refresh_token="rt-seed-1",
            token_cache_path=cache_path,
            http_client=mock_client,
        )
        pub1.verify_credentials()
        assert refresh_tokens_sent == ["rt-seed-1"]

        # 2ª instância com mesmo seed do .env: reaproveita access_token em cache (0 refresh).
        pub2 = TikTokPublisher(
            locale_tag="br",
            client_key="ck",
            client_secret="cs",
            refresh_token="rt-seed-1",
            token_cache_path=cache_path,
            http_client=mock_client,
        )
        pub2.verify_credentials()
        assert refresh_tokens_sent == ["rt-seed-1"]

        # Simula expiração do access_token: deve usar `tt-rotated-1` salvo no arquivo.
        saved = json.loads(cache_path.read_text(encoding="utf-8"))
        saved["expires_at"] = 0
        cache_path.write_text(json.dumps(saved), encoding="utf-8")
        pub2.verify_credentials()
        assert refresh_tokens_sent == ["rt-seed-1", "tt-rotated-1"]

        # 3ª instância com novo seed no .env: ignora cache antigo e usa `rt-seed-2`.
        pub3 = TikTokPublisher(
            locale_tag="br",
            client_key="ck",
            client_secret="cs",
            refresh_token="rt-seed-2",
            token_cache_path=cache_path,
            http_client=mock_client,
        )
        pub3.verify_credentials()
        assert refresh_tokens_sent == ["rt-seed-1", "tt-rotated-1", "rt-seed-2"]
