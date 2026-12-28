"""Sessão assinada via cookie `HttpOnly` para autenticação do Studio Web.

Evita expor o `INTERNAL-TOKEN` em `localStorage` ou JavaScript do navegador:
emite um cookie assinado com HMAC-SHA256 e expiração fixa (`12h`), validado em
tempo constante pelo middleware de autenticação.
"""

import base64
import hashlib
import hmac
import time

STUDIO_SESSION_COOKIE = "ase_studio_session"
STUDIO_SESSION_TTL_SECONDS = 12 * 3600


def _derive_signing_key(internal_token: str) -> bytes:
    """Deriva chave exclusiva de assinatura para nunca reutilizar o segredo cru."""
    return hashlib.sha256(f"ase-studio-session-v1:{internal_token}".encode()).digest()

def issue_studio_session_cookie(
    internal_token: str,
    now_ts: int | None = None,
    ttl_seconds: int = STUDIO_SESSION_TTL_SECONDS,
) -> str:
    """Gera valor assinado `<exp_unix>.<hmac_b64url>` válido por `ttl_seconds`."""
    expires_at = (now_ts if now_ts is not None else int(time.time())) + ttl_seconds
    payload = str(expires_at).encode("ascii")
    signature = hmac.new(_derive_signing_key(internal_token), payload, hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return f"{expires_at}.{sig_b64}"

def verify_studio_session_cookie(
    cookie_value: str,
    internal_token: str,
    now_ts: int | None = None,
) -> bool:
    """Valida assinatura HMAC e expiração do cookie em tempo constante."""
    if not cookie_value or "." not in cookie_value:
        return False

    raw_exp, raw_sig = cookie_value.split(".", 1)
    if not raw_exp.isdigit() or not raw_sig:
        return False

    expires_at = int(raw_exp)
    current_ts = now_ts if now_ts is not None else int(time.time())
    if current_ts >= expires_at:
        return False

    expected_sig = hmac.new(
        _derive_signing_key(internal_token),
        raw_exp.encode("ascii"),
        hashlib.sha256,
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    return hmac.compare_digest(raw_sig, expected_b64)