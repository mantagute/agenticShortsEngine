"""Testes da sessão `HttpOnly` assinada e endpoints `/studio/auth/*`."""

from fastapi.testclient import TestClient

from src.app import app
from src.config import get_settings
from src.utils.studio_session import (
    STUDIO_SESSION_COOKIE,
    issue_studio_session_cookie,
    verify_studio_session_cookie,
)


def test_studio_session_cookie_sign_verify_expiry_and_tamper() -> None:
    """Valida assinatura HMAC, expiração, adulteração e ausência do segredo cru."""
    secret = "super-secret-internal-token"
    cookie = issue_studio_session_cookie(secret, now_ts=1000, ttl_seconds=60)

    assert secret not in cookie
    assert verify_studio_session_cookie(cookie, secret, now_ts=1059) is True
    assert verify_studio_session_cookie(cookie, secret, now_ts=1060) is False
    assert verify_studio_session_cookie(cookie, "other-secret", now_ts=1010) is False
    assert verify_studio_session_cookie(f"{cookie}x", secret, now_ts=1010) is False
    assert verify_studio_session_cookie("invalid-format", secret, now_ts=1010) is False


def test_studio_auth_login_me_and_logout_lifecycle() -> None:
    """Testa login via `HttpOnly; SameSite=Strict`, verificação e logout."""
    expected_token = get_settings().internal_token
    client = TestClient(app)

    unauth_me = client.get("/studio/auth/me")
    assert unauth_me.status_code == 403

    bad_login = client.post("/studio/auth/login", json={"token": "wrong-token"})
    assert bad_login.status_code == 403

    login_resp = client.post("/studio/auth/login", json={"token": expected_token})
    assert login_resp.status_code == 200
    assert login_resp.json()["authenticated"] is True

    set_cookie_header = login_resp.headers.get("set-cookie", "").lower()
    assert f"{STUDIO_SESSION_COOKIE}=" in set_cookie_header
    assert "httponly" in set_cookie_header
    assert "samesite=strict" in set_cookie_header
    assert expected_token.lower() not in set_cookie_header

    authed_me = client.get("/studio/auth/me")
    assert authed_me.status_code == 200
    assert authed_me.json() == {"authenticated": True}

    logout_resp = client.post("/studio/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"authenticated": False}

    after_logout_me = client.get("/studio/auth/me")
    assert after_logout_me.status_code == 403
