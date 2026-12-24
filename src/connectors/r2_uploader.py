"""Uploader S3/SigV4 leve para Cloudflare R2 (hospedagem HTTPS de `.mp4` para Reels)."""

import hashlib
import hmac
from datetime import UTC, datetime
from pathlib import Path

import httpx2

from src.errors import ProviderCallError

R2_REGION = "auto"
R2_SERVICE = "s3"
R2_HTTP_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)


def _hmac_sha256(key: bytes, message: str) -> bytes:
    """Calcula HMAC-SHA256 binário para derivação de chave AWS SigV4."""
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


class R2MediaUploader:
    """Envia `final.mp4` para bucket Cloudflare R2 e retorna a URL HTTPS pública."""

    provider_name = "cloudflare_r2"

    def __init__(
        self,
        account_id: str,
        access_key_id: str,
        secret_access_key: str,
        bucket_name: str,
        public_media_base_url: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura credenciais S3 da API do Cloudflare R2 e domínio público."""
        self.account_id = account_id.strip()
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.bucket_name = bucket_name.strip()
        self.public_media_base_url = public_media_base_url.rstrip("/")
        self._client = http_client

    def upload_episode_video(self, episode_key: str, video_path: Path) -> str:
        """Faz PUT autenticado (SigV4) de `episodes/<key>/final.mp4` no R2."""
        if not video_path.exists():
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Video file not found for R2 upload: '{video_path}'.",
            )

        video_bytes = video_path.read_bytes()
        object_key = f"episodes/{episode_key}/final.mp4"
        host = f"{self.account_id}.r2.cloudflarestorage.com"
        canonical_uri = f"/{self.bucket_name}/{object_key}"
        endpoint_url = f"https://{host}{canonical_uri}"

        now_utc = datetime.now(UTC)
        amz_date = now_utc.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now_utc.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(video_bytes).hexdigest()

        canonical_headers = (
            "content-type:video/mp4\n"
            f"host:{host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
        canonical_request = (
            f"PUT\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        )

        credential_scope = f"{date_stamp}/{R2_REGION}/{R2_SERVICE}/aws4_request"
        string_to_sign = (
            "AWS4-HMAC-SHA256\n"
            f"{amz_date}\n"
            f"{credential_scope}\n"
            f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
        )

        k_date = _hmac_sha256(f"AWS4{self.secret_access_key}".encode(), date_stamp)
        k_region = _hmac_sha256(k_date, R2_REGION)
        k_service = _hmac_sha256(k_region, R2_SERVICE)
        k_signing = _hmac_sha256(k_service, "aws4_request")
        signature = hmac.new(
            k_signing,
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        auth_header = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        client = self._client or httpx2.Client(timeout=R2_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            response = client.put(
                endpoint_url,
                headers={
                    "Content-Type": "video/mp4",
                    "x-amz-content-sha256": payload_hash,
                    "x-amz-date": amz_date,
                    "Authorization": auth_header,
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
                message=f"R2 upload failed: {upload_error}",
            ) from upload_error
        finally:
            if should_close:
                client.close()

        return f"{self.public_media_base_url}/{object_key}"