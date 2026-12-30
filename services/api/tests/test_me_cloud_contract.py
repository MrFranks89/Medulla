"""Test contratto D1 lato API: GET /me utente cloud restituisce sempre auth_required=True
e GET /settings 403 local_only (fuori dal computer operatore) resta protetto senza alterare /me.
"""
from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
import jwt

from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-d1.supabase.co"
JWT_SECRET = "segreto_jwt_d1_profilo_cloud_2026!!"


def _jwt(uid: str, email: str) -> str:
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            "is_anonymous": False,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def test_d1_get_me_cloud_sempre_auth_required_true_anche_con_settings_403_local_only(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(str(tmp_path))
    client = TestClient(app)

    uid = str(uuid.uuid4())
    email = "marcas.jvb@libero.it"
    headers = {"Authorization": f"Bearer {_jwt(uid, email)}"}

    # Simula richiesta non locale (produzione dietro proxy): /settings resta protetto 403 local_only
    r_settings = client.get("/settings", headers={**headers, "X-Forwarded-For": "203.0.113.10"})
    assert r_settings.status_code == 403
    assert r_settings.json()["detail"]["code"] == "local_only"

    # /me e /account/me sulla stessa sessione restituiscono sempre utente cloud con auth_required=True
    for path in ("/me", "/account/me"):
        r_me = client.get(path, headers={**headers, "X-Forwarded-For": "203.0.113.10"})
        assert r_me.status_code == 200, r_me.text
        body = r_me.json()
        assert body["user_id"] == uid
        assert body["email"] == email
        assert body["auth_required"] is True
        assert body["piano_effettivo"] == "base"
        assert isinstance(body["quota_mensile"], dict)


def test_d1_get_me_modalita_locale_restituisce_auth_required_false(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(str(tmp_path))
    client = TestClient(app)

    r_me = client.get("/me")
    assert r_me.status_code == 200
    body = r_me.json()
    assert body["user_id"] == "local"
    assert body["auth_required"] is False
