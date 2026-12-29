"""Cliente HTTP tipado da Control Plane API usado por workers e pelo Bot HITL.

Mantém o isolamento estrito definido na RFC-0001: interfaces humanas (Telegram)
nunca acessam PostgreSQL ou repositórios diretamente — toda mutação passa pela
Control Plane API autenticada via cabeçalho `INTERNAL-TOKEN`.
"""

from typing import Any

import httpx2

API_CLIENT_TIMEOUT = httpx2.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0)

class ControlPlaneAPIError(Exception):
    """Erro retornado pela Control Plane API preservando o envelope de 4 campos."""

    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        """Extrai `code` e `translation` do envelope JSON para exibição humana."""
        self.status_code = status_code
        self.payload = payload
        self.code = str(payload.get("code", f"HTTP_{status_code}"))
        self.translation = str(
            payload.get("translation")
            or payload.get("description")
            or f"Erro HTTP {status_code} na Control Plane API."
        )
        super().__init__(f"[{self.code}] {self.translation}")


class ControlPlaneClient:
    """Adapter HTTP para listar episódios, enviar revisões HITL e editar turnos."""

    def __init__(
        self,
        base_url: str,
        internal_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura URL base, cabeçalho `INTERNAL-TOKEN` e pool `httpx2`."""
        self.base_url = base_url.rstrip("/")
        self.headers = {"INTERNAL-TOKEN": internal_token}
        self._external_client = http_client is not None
        self._client = http_client or httpx2.Client(
            base_url=self.base_url,
            headers=self.headers,
            timeout=API_CLIENT_TIMEOUT,
        )

    def close(self) -> None:
        """Fecha o pool HTTP se o cliente tiver sido criado internamente."""
        if not self._external_client:
            self._client.close()

    def _request_json(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        """Executa requisição HTTP autenticada e traduz erros 4xx/5xx da API."""
        response = self._client.request(
            method=method,
            url=path,
            headers=self.headers,
            params=params,
            json=json_body,
        )
        if response.status_code >= 400:
            try:
                error_payload = response.json()
            except ValueError:
                error_payload = {"description": response.text[:300]}
            raise ControlPlaneAPIError(response.status_code, error_payload)
        return response.json()

    def list_episodes(
        self,
        status_filter: str,
        locale: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Consulta `GET /episodes` filtrando por status (ex.: `SCRIPTED`)."""
        query_params: dict[str, Any] = {"status": status_filter, "limit": limit}
        if locale is not None:
            query_params["locale"] = locale
        return list(self._request_json("GET", "/episodes", params=query_params))

    def get_episode(self, episode_key: str) -> dict[str, Any]:
        """Consulta `GET /episode/{episode_key}` com roteiro completo."""
        return dict(self._request_json("GET", f"/episode/{episode_key}"))

    def submit_review(
        self,
        episode_key: str,
        stage: str,
        decision: str,
        reviewer: str,
        notes: str | None = None,
        production_track: str | None = None,
    ) -> dict[str, Any]:
        """Envia decisão HITL via `POST /episode/{episode_key}/review`."""
        body: dict[str, Any] = {
            "stage": stage,
            "decision": decision,
            "reviewer": reviewer,
        }
        if notes is not None:
            body["notes"] = notes
        if production_track is not None:
            body["production_track"] = production_track
        return dict(
            self._request_json(
                "POST",
                f"/episode/{episode_key}/review",
                json_body=body,
            )
        )

    def patch_turn_text(
        self,
        episode_key: str,
        turn_index: int,
        new_text: str,
    ) -> dict[str, Any]:
        """Atualiza o texto de um turno específico via `PATCH /episode/{k}/turn/{i}`."""
        return dict(
            self._request_json(
                "PATCH",
                f"/episode/{episode_key}/turn/{turn_index}",
                json_body={"text": new_text},
            )
        )

    def get_analytics_overview(
        self,
        locale: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Consulta `GET /analytics/overview` com filtro opcional de idioma."""
        query_params: dict[str, Any] = {"limit": limit}
        if locale is not None:
            query_params["locale"] = locale
        return dict(
            self._request_json("GET", "/analytics/overview", params=query_params)
        )

    def get_episode_analytics(self, episode_key: str) -> dict[str, Any]:
        """Consulta `GET /analytics/episode/{episode_key}` com análise de retenção."""
        return dict(
            self._request_json("GET", f"/analytics/episode/{episode_key}")
        )