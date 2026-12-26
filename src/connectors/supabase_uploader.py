"""Uploader HTTP leve para Supabase Storage (hospedagem HTTPS de `.mp4` para Reels)."""

from pathlib import Path

import httpx2

from src.errors import ProviderCallError

SUPABASE_HTTP_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)


class SupabaseMediaUploader:
    """Envia `final.mp4` para bucket público no Supabase Storage e retorna a URL HTTPS."""

    provider_name = "supabase_storage"

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket_name: str = "ase-media",
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura URL do projeto Supabase, chave `service_role` e nome do bucket."""
        self.supabase_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key.strip()
        self.bucket_name = bucket_name.strip()
        self._client = http_client

    def upload_episode_video(self, episode_key: str, video_path: Path) -> str:
        """Faz upload idempotente (`x-upsert: true`) de `episodes/<key>/final.mp4`."""
        if not video_path.exists():
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Video file not found for Supabase upload: '{video_path}'.",
            )

        video_bytes = video_path.read_bytes()
        object_key = f"episodes/{episode_key}/final.mp4"
        upload_url = f"{self.supabase_url}/storage/v1/object/{self.bucket_name}/{object_key}"

        client = self._client or httpx2.Client(timeout=SUPABASE_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            response = client.post(
                upload_url,
                headers={
                    "Authorization": f"Bearer {self.service_role_key}",
                    "apikey": self.service_role_key,
                    "Content-Type": "video/mp4",
                    "x-upsert": "true",
                },
                content=video_bytes,
            )
            if response.status_code >= 400:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {response.status_code}: {response.text[:400]}",
                    status_code=response.status_code,
                    is_rate_limit=(response.status_code == 429),
                )
        except ProviderCallError:
            raise
        except httpx2.HTTPError as upload_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Supabase Storage upload failed: {upload_error}",
            ) from upload_error
        finally:
            if should_close:
                client.close()

        return f"{self.supabase_url}/storage/v1/object/public/{self.bucket_name}/{object_key}"

    def delete_episode_video(self, episode_key: str) -> None:
        """Remove `episodes/<key>/final.mp4` do bucket após a Meta copiar o arquivo."""
        object_key = f"episodes/{episode_key}/final.mp4"
        delete_url = f"{self.supabase_url}/storage/v1/object/{self.bucket_name}/{object_key}"

        client = self._client or httpx2.Client(timeout=SUPABASE_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            response = client.delete(
                delete_url,
                headers={
                    "Authorization": f"Bearer {self.service_role_key}",
                    "apikey": self.service_role_key,
                },
            )
            if response.status_code >= 400 and response.status_code != 404:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {response.status_code}: {response.text[:400]}",
                    status_code=response.status_code,
                    is_rate_limit=(response.status_code == 429),
                )
        except ProviderCallError:
            raise
        except httpx2.HTTPError as delete_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Supabase Storage delete failed: {delete_error}",
            ) from delete_error
        finally:
            if should_close:
                client.close()
