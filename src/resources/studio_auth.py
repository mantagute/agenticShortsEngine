"""Resource HTTP de login/logout por cookie `HttpOnly` do Studio Web."""

import hmac

from fastapi import Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.config import get_settings
from src.errors import ForbiddenNotInternal
from src.utils.studio_session import (
    STUDIO_SESSION_COOKIE,
    STUDIO_SESSION_TTL_SECONDS,
    issue_studio_session_cookie,
)


class StudioLoginSchema(BaseModel):
    """Payload de entrada de `POST /studio/auth/login`."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=1, max_length=256)

class StudioAuthResource:
    """Emite, verifica e revoga a sessão `HttpOnly` do operador no Studio Web."""

    def on_post_login(self, payload: StudioLoginSchema, request: Request) -> JSONResponse:
        """Valida `INTERNAL-TOKEN` e emite cookie `HttpOnly; SameSite=Strict`."""
        expected_token = get_settings().internal_token
        if not hmac.compare_digest(payload.token.strip(), expected_token):
            raise ForbiddenNotInternal()

        signed_cookie = issue_studio_session_cookie(expected_token)
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response = JSONResponse(
            content={"authenticated": True, "expires_in_seconds": STUDIO_SESSION_TTL_SECONDS},
            status_code=status.HTTP_200_OK,
        )
        response.set_cookie(
            key=STUDIO_SESSION_COOKIE,
            value=signed_cookie,
            max_age=STUDIO_SESSION_TTL_SECONDS,
            httponly=True,
            samesite="strict",
            secure=is_https,
            path="/",
        )
        return response

    def on_post_logout(self) -> JSONResponse:
        """Revoga imediatamente o cookie de sessão do navegador."""
        response = JSONResponse(
            content={"authenticated": False},
            status_code=status.HTTP_200_OK,
        )
        response.delete_cookie(key=STUDIO_SESSION_COOKIE, path="/")
        return response

    def on_get_me(self) -> JSONResponse:
        """Confirma que a sessão atual (header ou cookie) está autenticada."""
        return JSONResponse(
            content={"authenticated": True},
            status_code=status.HTTP_200_OK,
        )