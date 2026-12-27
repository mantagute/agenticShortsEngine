"""Conectores oficiais multi-plataforma para Instagram Reels e TikTok."""

import json
import time
from pathlib import Path
from typing import Literal

import httpx2

from src.errors import ProviderCallError
from src.ports.publish_port import PlatformId, PublishedVideoResult, PublishVideoRequest

META_GRAPH_BASE_URL = "https://graph.facebook.com/v21.0"
TIKTOK_API_BASE_URL = "https://open.tiktokapis.com"
TIKTOK_OAUTH_TOKEN_URL = f"{TIKTOK_API_BASE_URL}/v2/oauth/token/"
TIKTOK_USER_INFO_URL = f"{TIKTOK_API_BASE_URL}/v2/user/info/"
SOCIAL_HTTP_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)

class InstagramReelsPublisher:
    """Publica Reels via Meta Graph API (requer URL HTTPS pública do `.mp4`)."""

    platform: PlatformId = "instagram"

    def __init__(
        self,
        locale_tag: str,
        ig_account_id: str,
        access_token: str,
        poll_interval_seconds: float = 3.0,
        max_poll_attempts: int = 20,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura conta Instagram Business/Creator e token da Graph API."""
        self.provider_name = f"instagram_reels:{locale_tag.lower()}"
        self.ig_account_id = ig_account_id
        self.access_token = access_token
        self.poll_interval_seconds = poll_interval_seconds
        self.max_poll_attempts = max(1, max_poll_attempts)
        self._client = http_client

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Cria container REELS, aguarda processamento na Meta e publica no feed."""
        if not request.public_video_url:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=(
                    "Instagram Reels requires PUBLIC_MEDIA_BASE_URL to expose an HTTPS MP4 URL."
                ),
            )

        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            create_resp = client.post(
                f"{META_GRAPH_BASE_URL}/{self.ig_account_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": request.public_video_url,
                    "caption": f"{request.title}\n\n{request.description}"[:2200],
                    "access_token": self.access_token,
                },
            )
            self._check_response(create_resp)
            creation_id = str(create_resp.json()["id"])

            self._wait_container_ready(client, creation_id)

            publish_resp = client.post(
                f"{META_GRAPH_BASE_URL}/{self.ig_account_id}/media_publish",
                data={
                    "creation_id": creation_id,
                    "access_token": self.access_token,
                },
            )
            self._check_response(publish_resp)
            media_id = str(publish_resp.json()["id"])

            permalink = f"https://www.instagram.com/reel/{media_id}/"
            try:
                perma_resp = client.get(
                    f"{META_GRAPH_BASE_URL}/{media_id}",
                    params={"fields": "permalink", "access_token": self.access_token},
                )
                if perma_resp.status_code < 400:
                    fetched = str(perma_resp.json().get("permalink", "")).strip()
                    if fetched:
                        permalink = fetched
            except (httpx2.HTTPError, ValueError):
                pass
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, KeyError, ValueError) as ig_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Instagram Reels publish failed: {ig_error}",
            ) from ig_error
        finally:
            if should_close:
                client.close()

        return PublishedVideoResult(
            platform="instagram",
            provider_name=self.provider_name,
            external_video_id=media_id,
            external_url=permalink,
            quota_units=1,
            cost_micros=0,
        )

    def verify_credentials(self) -> dict[str, str]:
        """Valida o token da Meta Graph API consultando `id` e `username` da conta IG."""
        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            response = client.get(
                f"{META_GRAPH_BASE_URL}/{self.ig_account_id}",
                params={
                    "fields": "id,username",
                    "access_token": self.access_token,
                },
            )
            self._check_response(response)
            payload = response.json()
            return {
                "provider": self.provider_name,
                "account_id": str(payload.get("id", self.ig_account_id)),
                "username": str(payload.get("username", "")),
            }
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as verify_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Instagram credential check failed: {verify_error}",
            ) from verify_error
        finally:
            if should_close:
                client.close()

    def _wait_container_ready(self, client: httpx2.Client, creation_id: str) -> None:
        """Consulta o status do container de vídeo até ficar `FINISHED`."""
        for attempt in range(self.max_poll_attempts):
            status_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{creation_id}",
                params={"fields": "status_code", "access_token": self.access_token},
            )
            self._check_response(status_resp)
            status_code = str(status_resp.json().get("status_code", "")).upper()
            if status_code == "FINISHED":
                return
            if status_code in {"ERROR", "EXPIRED"}:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"Instagram media container failed with status '{status_code}'.",
                )
            if attempt < self.max_poll_attempts - 1 and self.poll_interval_seconds > 0:
                time.sleep(self.poll_interval_seconds)

        raise ProviderCallError(
            provider_name=self.provider_name,
            message="Timed out waiting for Instagram Reels media container processing.",
        )

    def _check_response(self, response: httpx2.Response) -> None:
        """Converte erros HTTP da Meta Graph API em `ProviderCallError`."""
        if response.status_code < 400:
            return
        raise ProviderCallError(
            provider_name=self.provider_name,
            message=f"HTTP {response.status_code}: {response.text[:500]}",
            status_code=response.status_code,
            is_rate_limit=(response.status_code == 429),
        )

class TikTokPublisher:
    """Envia vídeos 9:16 via TikTok Content Posting API (`draft` ou `direct`)."""

    platform: PlatformId = "tiktok"

    def __init__(
        self,
        locale_tag: str,
        access_token: str = "",
        publish_mode: Literal["draft", "direct"] = "draft",
        client_key: str | None = None,
        client_secret: str | None = None,
        refresh_token: str | None = None,
        token_cache_path: Path | None = None,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura credenciais OAuth do TikTok (`refresh_token` renova o token de 24h)."""
        self.provider_name = f"tiktok_v2:{locale_tag.lower()}"
        self.access_token = access_token
        self.publish_mode = publish_mode
        self.client_key = client_key
        self.client_secret = client_secret
        self._initial_refresh_token = refresh_token
        self.refresh_token = refresh_token
        self.token_cache_path = token_cache_path
        self._client = http_client

    def _load_cached_tokens(self) -> dict[str, object] | None:
        """Lê tokens salvos no disco caso correspondam ao mesmo seed do `.env`."""
        if self.token_cache_path is None or not self.token_cache_path.exists():
            return None
        try:
            data = json.loads(self.token_cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        # Se o operador atualizou o `refresh_token` no `.env`, descarta o cache antigo.
        if data.get("seed_refresh_token") != self._initial_refresh_token:
            return None
        return data

    def _save_cached_tokens(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: int,
    ) -> None:
        """Persiste atomicamente o par de tokens para não perder o `refresh_token` rotacionado."""
        if self.token_cache_path is None:
            return
        self.token_cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "seed_refresh_token": self._initial_refresh_token,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": time.time() + max(60, expires_in),
        }
        tmp_path = self.token_cache_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        tmp_path.replace(self.token_cache_path)

    def _resolve_access_token(self, client: httpx2.Client) -> str:
        """Reutiliza `access_token` em cache ou renova via `refresh_token` persistido."""
        if self.client_key and self.client_secret and self.refresh_token:
            cached = self._load_cached_tokens()
            if cached is not None:
                cached_refresh = str(cached.get("refresh_token", "")).strip()
                if cached_refresh:
                    self.refresh_token = cached_refresh
                cached_access = str(cached.get("access_token", "")).strip()
                raw_expires_at = cached.get("expires_at", 0)
                expires_at = float(raw_expires_at) if isinstance(raw_expires_at, int | float) else 0
                if cached_access and expires_at > time.time() + 300:
                    return cached_access

            resp = client.post(
                TIKTOK_OAUTH_TOKEN_URL,
                data={
                    "client_key": self.client_key,
                    "client_secret": self.client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": self.refresh_token,
                },
            )
            self._check_response(resp)
            payload = resp.json()
            token = str(payload.get("access_token", "")).strip()
            if not token:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"TikTok OAuth refresh returned no access_token: {payload}",
                )
            rotated = str(payload.get("refresh_token", "")).strip()
            if rotated:
                self.refresh_token = rotated
            raw_expires_in = payload.get("expires_in", 86400)
            expires_in = int(raw_expires_in) if isinstance(raw_expires_in, int | float) else 86400
            self._save_cached_tokens(token, self.refresh_token, expires_in)
            return token

        if self.access_token:
            return self.access_token

        raise ProviderCallError(
            provider_name=self.provider_name,
            message="TikTok credentials missing: configure refresh_token or access_token.",
        )

    def verify_credentials(self) -> dict[str, str]:
        """Valida OAuth2 do TikTok consultando `open_id` e `display_name` do usuário."""
        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            token = self._resolve_access_token(client)
            response = client.get(
                TIKTOK_USER_INFO_URL,
                headers={"Authorization": f"Bearer {token}"},
                params={"fields": "open_id,display_name"},
            )
            self._check_response(response)
            user = response.json().get("data", {}).get("user", {})
            return {
                "provider": self.provider_name,
                "open_id": str(user.get("open_id", "")),
                "display_name": str(user.get("display_name", "")),
            }
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as verify_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"TikTok credential check failed: {verify_error}",
            ) from verify_error
        finally:
            if should_close:
                client.close()

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Inicializa sessão `FILE_UPLOAD` e envia os bytes do `.mp4` ao TikTok."""
        if not request.video_path.exists():
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Video file not found: '{request.video_path}'.",
            )

        video_bytes = request.video_path.read_bytes()
        total_size = len(video_bytes)
        endpoint_path = (
            "/v2/post/publish/video/init/"
            if self.publish_mode == "direct"
            else "/v2/post/publish/inbox/video/init/"
        )

        init_payload: dict[str, object] = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": total_size,
                "chunk_size": total_size,
                "total_chunk_count": 1,
            }
        }
        if self.publish_mode == "direct":
            privacy_map = {
                "public": "PUBLIC_TO_EVERYONE",
                "unlisted": "SELF_ONLY",
                "private": "SELF_ONLY",
            }
            init_payload["post_info"] = {
                "title": request.title[:150],
                "privacy_level": privacy_map.get(request.privacy_status, "SELF_ONLY"),
            }

        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            token = self._resolve_access_token(client)
            init_resp = client.post(
                f"{TIKTOK_API_BASE_URL}{endpoint_path}",
                headers={"Authorization": f"Bearer {token}"},
                json=init_payload,
            )
            self._check_response(init_resp)
            data_block = init_resp.json().get("data", {})
            publish_id = str(data_block["publish_id"])
            upload_url = str(data_block["upload_url"])

            upload_resp = client.put(
                upload_url,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(total_size),
                    "Content-Range": f"bytes 0-{total_size - 1}/{total_size}",
                },
                content=video_bytes,
            )
            self._check_response(upload_resp)
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, KeyError, ValueError) as tt_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"TikTok upload failed: {tt_error}",
            ) from tt_error
        finally:
            if should_close:
                client.close()

        return PublishedVideoResult(
            platform="tiktok",
            provider_name=self.provider_name,
            external_video_id=publish_id,
            external_url=f"https://www.tiktok.com/creator-center/content?publish_id={publish_id}",
            quota_units=1,
            cost_micros=0,
        )

    def _check_response(self, response: httpx2.Response) -> None:
        """Converte erros HTTP da TikTok API em `ProviderCallError`."""
        if response.status_code < 400:
            return
        raise ProviderCallError(
            provider_name=self.provider_name,
            message=f"HTTP {response.status_code}: {response.text[:500]}",
            status_code=response.status_code,
            is_rate_limit=(response.status_code == 429),
        )


class FacebookReelsPublisher:
    """Publica Reels em Páginas do Facebook via Meta Graph API (upload direto de bytes)."""

    platform: PlatformId = "facebook"

    def __init__(
        self,
        locale_tag: str,
        page_id: str,
        access_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura o `page_id` e o System User Token (`pages_manage_posts`)."""
        self.provider_name = f"facebook_reels:{locale_tag.lower()}"
        self.page_id = page_id
        self.access_token = access_token
        self._client = http_client

    def _resolve_page_access_token(self, client: httpx2.Client) -> tuple[str, str]:
        """Troca o token do System User pelo Page Access Token específico da Página."""
        response = client.get(
            f"{META_GRAPH_BASE_URL}/{self.page_id}",
            params={
                "fields": "id,name,access_token",
                "access_token": self.access_token,
            },
        )
        self._check_response(response)
        payload = response.json()
        page_token = str(payload.get("access_token", "")).strip()
        if not page_token:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=(
                    f"Meta Graph API did not return a page access_token for page '{self.page_id}'."
                ),
            )
        return (page_token, str(payload.get("name", "")))

    def verify_credentials(self) -> dict[str, str]:
        """Valida o acesso à Página e confirma o recebimento do Page Access Token."""
        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            _, page_name = self._resolve_page_access_token(client)
            return {
                "provider": self.provider_name,
                "page_id": self.page_id,
                "page_name": page_name,
            }
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as verify_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Facebook credential check failed: {verify_error}",
            ) from verify_error
        finally:
            if should_close:
                client.close()

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Executa o fluxo oficial 3-passos de Facebook Reels (`start` -> upload -> `finish`)."""
        if not request.video_path.exists():
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Video file not found: '{request.video_path}'.",
            )

        video_bytes = request.video_path.read_bytes()
        client = self._client or httpx2.Client(timeout=SOCIAL_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            page_token, _ = self._resolve_page_access_token(client)

            start_resp = client.post(
                f"{META_GRAPH_BASE_URL}/{self.page_id}/video_reels",
                data={
                    "upload_phase": "start",
                    "access_token": page_token,
                },
            )
            self._check_response(start_resp)
            start_data = start_resp.json()
            video_id = str(start_data["video_id"])
            upload_url = str(start_data["upload_url"])

            upload_resp = client.post(
                upload_url,
                headers={
                    "Authorization": f"OAuth {page_token}",
                    "offset": "0",
                    "file_size": str(len(video_bytes)),
                    "Content-Type": "application/octet-stream",
                },
                content=video_bytes,
            )
            self._check_response(upload_resp)

            finish_resp = client.post(
                f"{META_GRAPH_BASE_URL}/{self.page_id}/video_reels",
                data={
                    "upload_phase": "finish",
                    "video_id": video_id,
                    "video_state": "PUBLISHED",
                    "description": f"{request.title}\n\n{request.description}"[:2200],
                    "access_token": page_token,
                },
            )
            self._check_response(finish_resp)
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, KeyError, ValueError) as fb_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Facebook Reels publish failed: {fb_error}",
            ) from fb_error
        finally:
            if should_close:
                client.close()

        return PublishedVideoResult(
            platform="facebook",
            provider_name=self.provider_name,
            external_video_id=video_id,
            external_url=f"https://www.facebook.com/reel/{video_id}/",
            quota_units=1,
            cost_micros=0,
        )

    def _check_response(self, response: httpx2.Response) -> None:
        """Converte erros HTTP da Meta Graph API em `ProviderCallError`."""
        if response.status_code < 400:
            return
        raise ProviderCallError(
            provider_name=self.provider_name,
            message=f"HTTP {response.status_code}: {response.text[:500]}",
            status_code=response.status_code,
            is_rate_limit=(response.status_code == 429),
        )