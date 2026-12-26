"""Gera o `refresh_token` OAuth2 do YouTube Data API v3 localmente (BR ou US).

Uso no Mac:
    .venv/bin/pip install google-auth-oauthlib
    .venv/bin/python scripts/youtube_oauth_token.py ~/Downloads/client_secret.json --locale br
"""

import argparse
import sys
from pathlib import Path

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def parse_args() -> argparse.Namespace:
    """Lê o caminho do `client_secret.json` e o locale alvo (`br` ou `us`)."""
    parser = argparse.ArgumentParser(
        description="Gera refresh_token OAuth2 para YouTube Data API v3.",
    )
    parser.add_argument(
        "client_secret_path",
        type=Path,
        help="Caminho do arquivo client_secret_*.json baixado do Google Cloud.",
    )
    parser.add_argument(
        "--locale",
        choices=("br", "us"),
        default="br",
        help="Sufixo das variáveis de ambiente (br ou us). Padrão: br.",
    )
    return parser.parse_args()


def main() -> None:
    """Abre o fluxo OAuth local no navegador e imprime as variáveis para o `.env`."""
    args = parse_args()
    if not args.client_secret_path.exists():
        print(f"Arquivo não encontrado: {args.client_secret_path}", file=sys.stderr)
        sys.exit(1)

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print(
            "Dependência ausente. Instale localmente com:\n"
            "  .venv/bin/pip install google-auth-oauthlib",
            file=sys.stderr,
        )
        sys.exit(1)

    flow = InstalledAppFlow.from_client_secrets_file(str(args.client_secret_path), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

    if not creds.refresh_token:
        print(
            "Google não retornou refresh_token. Revogue o acesso do app em "
            "https://myaccount.google.com/permissions e rode novamente.",
            file=sys.stderr,
        )
        sys.exit(1)

    prefix = f"YOUTUBE_{args.locale.upper()}"
    print("\nCole estas linhas no .env da VPS (nunca commite no Git):\n")
    print(f"{prefix}_CLIENT_ID={creds.client_id}")
    print(f"{prefix}_CLIENT_SECRET={creds.client_secret}")
    print(f"{prefix}_REFRESH_TOKEN={creds.refresh_token}")
    print("YOUTUBE_DEFAULT_PRIVACY=private")


if __name__ == "__main__":
    main()