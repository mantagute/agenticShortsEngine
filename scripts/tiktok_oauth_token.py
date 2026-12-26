"""Gera o `refresh_token` OAuth2 (365 dias) do TikTok Content Posting API localmente.

Uso no Mac:
    .venv/bin/python scripts/tiktok_oauth_token.py \
        --client-key SEU_CLIENT_KEY \
        --client-secret SEU_CLIENT_SECRET \
        --locale br
"""

import argparse
import base64
import hashlib
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx2

TIKTOK_AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
DEFAULT_REDIRECT_URI = "http://localhost:8765/callback"

def _build_pkce_pair() -> tuple[str, str]:
    """Gera par `(code_verifier, code_challenge)` no padrão PKCE S256."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return (verifier, challenge)

def _wait_local_callback(port: int, expected_state: str) -> str:
    """Sobe servidor HTTP temporário em `localhost:<port>` e captura o `?code=`."""
    captured: dict[str, str] = {}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = parse_qs(urlparse(self.path).query)
            state = query.get("state", [""])[0]
            code = query.get("code", [""])[0]
            error = query.get("error", [""])[0]

            if error:
                captured["error"] = error
                body = f"Erro OAuth TikTok: {error}. Pode fechar esta aba."
            elif state != expected_state or not code:
                captured["error"] = "invalid_state_or_missing_code"
                body = "Falha na validação de state/code. Pode fechar esta aba."
            else:
                captured["code"] = code
                body = "Autorizado com sucesso! Volte ao terminal do Mac."

            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

    server = HTTPServer(("127.0.0.1", port), _CallbackHandler)
    try:
        server.handle_request()
    finally:
        server.server_close()

    if "error" in captured:
        print(f"Erro no callback OAuth: {captured['error']}", file=sys.stderr)
        sys.exit(1)
    return captured["code"]

def parse_args() -> argparse.Namespace:
    """Lê credenciais do App TikTok, locale alvo (`br`/`us`) e URI de redirect."""
    parser = argparse.ArgumentParser(
        description="Gera refresh_token OAuth2 para TikTok Content Posting API v2.",
    )
    parser.add_argument("--client-key", required=True, help="Client Key do App TikTok.")
    parser.add_argument("--client-secret", required=True, help="Client Secret do App TikTok.")
    parser.add_argument(
        "--locale",
        choices=("br", "us"),
        default="br",
        help="Sufixo das variáveis de ambiente (br ou us). Padrão: br.",
    )
    parser.add_argument(
        "--redirect-uri",
        default=DEFAULT_REDIRECT_URI,
        help=f"Redirect URI configurada no App TikTok (padrão: {DEFAULT_REDIRECT_URI}).",
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Inclui escopo `video.publish` além de `video.upload` (exige audit).",
    )
    return parser.parse_args()

def main() -> None:
    """Abre autorização no navegador, troca `code` por tokens e imprime linhas do `.env`."""
    args = parse_args()
    scopes = "user.info.basic,video.upload,video.publish" if args.direct else (
        "user.info.basic,video.upload"
    )
    state = secrets.token_urlsafe(16)
    verifier, challenge = _build_pkce_pair()

    auth_params = urlencode(
        {
            "client_key": args.client_key,
            "scope": scopes,
            "response_type": "code",
            "redirect_uri": args.redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    auth_url = f"{TIKTOK_AUTH_URL}?{auth_params}"
    print(f"\nAbrindo navegador para autorizar TikTok:\n{auth_url}\n")
    webbrowser.open(auth_url)

    parsed_redirect = urlparse(args.redirect_uri)
    if parsed_redirect.hostname in {"localhost", "127.0.0.1"}:
        port = parsed_redirect.port or 8765
        auth_code = _wait_local_callback(port=port, expected_state=state)
    else:
        auth_code = input("Cole o parâmetro `code=` da URL de redirecionamento: ").strip()

    with httpx2.Client(timeout=30.0) as client:
        resp = client.post(
            TIKTOK_TOKEN_URL,
            data={
                "client_key": args.client_key,
                "client_secret": args.client_secret,
                "code": auth_code,
                "grant_type": "authorization_code",
                "redirect_uri": args.redirect_uri,
                "code_verifier": verifier,
            },
        )
        if resp.status_code >= 400:
            print(f"Erro HTTP {resp.status_code}: {resp.text}", file=sys.stderr)
            sys.exit(1)
        payload = resp.json()

    refresh_token = str(payload.get("refresh_token", "")).strip()
    if not refresh_token:
        print(f"TikTok não retornou refresh_token: {payload}", file=sys.stderr)
        sys.exit(1)

    prefix = f"TIKTOK_{args.locale.upper()}"
    print("\nCole estas linhas no .env da VPS (nunca commite no Git):\n")
    print(f"TIKTOK_CLIENT_KEY={args.client_key}")
    print(f"TIKTOK_CLIENT_SECRET={args.client_secret}")
    print(f"{prefix}_REFRESH_TOKEN={refresh_token}")
    print("TIKTOK_PUBLISH_MODE=draft")


if __name__ == "__main__":
    main()