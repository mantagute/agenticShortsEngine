"""Conector oficial YouTube Data API v3 para upload de Shorts e leitura de comentários.

Opera com projetos GCP isolados por locale (`pt-BR` e `en-US` = 20.000 unidades/dia)
usando apenas `httpx2` e protocolo oficial de upload resumável (`uploadType=resumable`).
"""


import httpx2

from src.errors import ProviderCallError
from src.ports.publish_port import PlatformId, PublishedVideoResult, PublishVideoRequest

GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_RESUMABLE_UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
YOUTUBE_COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
YOUTUBE_UPLOAD_QUOTA_UNITS = 1600
YOUTUBE_HTTP_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
YOUTUBE_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

def _ensure_shorts_title(raw_title: str) -> str:
    """Garante `#Shorts` no título respeitando o limite de 100 caracteres do YouTube."""
    clean = raw_title.strip()
    if "#shorts" in clean.lower():
        return clean[:100]
    suffix = " #Shorts"
    return f"{clean[: 100 - len(suffix)].rstrip()}{suffix}"

class YouTubePublisher:
    """Implementação `VideoPublisher` para YouTube Shorts via Data API v3."""

    platform: PlatformId = "youtube"

    def __init__(
        self,
        locale_tag: str,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura credenciais OAuth2 de um projeto GCP (BR ou US)."""
        self.provider_name = f"youtube_v3:{locale_tag.lower()}"
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self._client = http_client

    def _get_client(self) -> tuple[httpx2.Client, bool]:
        """Retorna o cliente injetado ou abre um pool temporário `httpx2`."""
        if self._client is not None:
            return (self._client, False)
        return (httpx2.Client(timeout=YOUTUBE_HTTP_TIMEOUT), True)

    def _exchange_refresh_token(self, client: httpx2.Client) -> str:
        """Troca `refresh_token` por um `access_token` OAuth2 temporário."""
        try:
            response = client.post(
                GOOGLE_OAUTH_TOKEN_URL,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "refresh_token": self.refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            response.raise_for_status()
            access_token = str(response.json()["access_token"])
        except (httpx2.HTTPError, KeyError, ValueError) as auth_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube OAuth token refresh failed: {auth_error}",
            ) from auth_error
        return access_token

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Executa upload resumável de `.mp4` para o YouTube Shorts."""
        if not request.video_path.exists():
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Video file not found: '{request.video_path}'.",
            )

        video_bytes = request.video_path.read_bytes()
        client, should_close = self._get_client()
        try:
            access_token = self._exchange_refresh_token(client)
            auth_headers = {"Authorization": f"Bearer {access_token}"}

            metadata_body = {
                "snippet": {
                    "title": _ensure_shorts_title(request.title),
                    "description": request.description[:5000],
                    "tags": list(request.tags) or ["Shorts"],
                    "categoryId": "23",  # Comedy
                    "defaultLanguage": request.locale,
                    "defaultAudioLanguage": request.locale,
                },
                "status": {
                    "privacyStatus": request.privacy_status,
                    "selfDeclaredMadeForKids": False,
                },
            }

            init_response = client.post(
                YOUTUBE_RESUMABLE_UPLOAD_URL,
                headers={
                    **auth_headers,
                    "X-Upload-Content-Length": str(len(video_bytes)),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json=metadata_body,
            )
            self._raise_for_api_error(init_response)

            upload_url = init_response.headers.get("Location") or init_response.headers.get(
                "location"
            )
            if not upload_url:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message="YouTube resumable init did not return a Location header.",
                )

            upload_response = client.put(
                upload_url,
                headers={
                    **auth_headers,
                    "Content-Type": "video/mp4",
                    "Content-Length": str(len(video_bytes)),
                },
                content=video_bytes,
            )
            self._raise_for_api_error(upload_response)
            video_id = str(upload_response.json()["id"])
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, KeyError, ValueError) as upload_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube upload failed: {upload_error}",
            ) from upload_error
        finally:
            if should_close:
                client.close()

        return PublishedVideoResult(
            platform="youtube",
            provider_name=self.provider_name,
            external_video_id=video_id,
            external_url=f"https://www.youtube.com/shorts/{video_id}",
            quota_units=YOUTUBE_UPLOAD_QUOTA_UNITS,
            cost_micros=0,
        )

    def fetch_top_comments(self, video_id: str, max_results: int = 10) -> list[str]:
        """Lê comentários relevantes via `commentThreads.list` (1 unidade de cota)."""
        client, should_close = self._get_client()
        try:
            access_token = self._exchange_refresh_token(client)
            response = client.get(
                YOUTUBE_COMMENTS_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                params={
                    "part": "snippet",
                    "videoId": video_id,
                    "order": "relevance",
                    "maxResults": max(1, min(max_results, 50)),
                    "textFormat": "plainText",
                },
            )
            self._raise_for_api_error(response)
            items = response.json().get("items", [])
            comments: list[str] = []
            for item in items:
                snippet = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
                text = str(snippet.get("textDisplay", "")).strip()
                if text:
                    comments.append(text)
            return comments
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as fetch_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube commentThreads fetch failed: {fetch_error}",
            ) from fetch_error
        finally:
            if should_close:
                client.close()

    def fetch_video_statistics(self, video_id: str) -> dict[str, int]:
        """Consulta `views`, `likes` e `comment_count` via `videos.list` (1 unidade)."""
        client, should_close = self._get_client()
        try:
            access_token = self._exchange_refresh_token(client)
            response = client.get(
                YOUTUBE_VIDEOS_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                params={"part": "statistics", "id": video_id},
            )
            self._raise_for_api_error(response)
            items = response.json().get("items", [])
            if not items:
                return {"views": 0, "likes": 0, "comment_count": 0}
            stats = items[0].get("statistics", {})
            return {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comment_count": int(stats.get("commentCount", 0)),
            }
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as stats_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube statistics fetch failed: {stats_error}",
            ) from stats_error
        finally:
            if should_close:
                client.close()

    def verify_credentials(self) -> dict[str, str]:
        """Valida OAuth2 e consulta o canal autenticado via `channels.list` (1 unidade)."""
        client, should_close = self._get_client()
        try:
            access_token = self._exchange_refresh_token(client)
            response = client.get(
                YOUTUBE_CHANNELS_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                params={"part": "snippet", "mine": "true"},
            )
            self._raise_for_api_error(response)
            items = response.json().get("items", [])
            if not items:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message="Authenticated Google account has no YouTube channel.",
                )
            channel = items[0]
            return {
                "provider": self.provider_name,
                "channel_id": str(channel.get("id", "")),
                "channel_title": str(channel.get("snippet", {}).get("title", "")),
            }
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as verify_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube credential check failed: {verify_error}",
            ) from verify_error
        finally:
            if should_close:
                client.close()

    def _raise_for_api_error(self, response: httpx2.Response) -> None:
        """Traduz códigos HTTP 4xx/5xx em `ProviderCallError` com flag de cota."""
        if response.status_code < 400:
            return
        body = response.text[:500]
        is_quota_limit = response.status_code == 429 or "quotaExceeded" in body
        raise ProviderCallError(
            provider_name=self.provider_name,
            message=f"HTTP {response.status_code}: {body}",
            status_code=response.status_code,
            is_rate_limit=is_quota_limit,
        )