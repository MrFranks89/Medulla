import time
import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.main import create_app
from formazione_api.account.db import open_db, resolve_db_path

SEGRETO_TEST = "segreto_jwt_super_sicuro_per_i_test_12345"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
UUID_DEL = "33333333-3333-4333-8333-333333333333"


def _crea_token(user_id: str, email: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "email": email,
        "role": "authenticated",
        "aud": "authenticated",
        "iss": f"{SUPABASE_URL_TEST}/auth/v1",
        "iat": now,
        "exp": now + 3600,
        "is_anonymous": False,
    }
    return jwt.encode(payload, SEGRETO_TEST, algorithm="HS256")


@pytest.fixture
def env_auth(tmp_path, monkeypatch):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL_TEST)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO_TEST)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    return dati


def test_delete_account_workflow_completo(env_auth, tmp_path):
    deleted_auth: list[str] = []

    class _FakeAuth:
        def delete_user(self, user_id: str) -> None:
            deleted_auth.append(user_id)

    app = create_app(str(env_auth))
    app.state.supabase_auth_admin = _FakeAuth()
    client = TestClient(app)

    token = _crea_token(UUID_DEL, "todelete@example.com")
    headers = {"Authorization": f"Bearer {token}", "X-Device-Id": "device-del-1"}

    # 1. Accesso per triggerare provisioning
    me_res = client.get("/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["user_id"] == UUID_DEL

    # 2. Upload file per creare la cartella dati su disco
    upload_res = client.post(
        "/documents",
        headers=headers,
        files={"file": ("test_doc.txt", b"Documento utente da eliminare")}
    )
    assert upload_res.status_code == 201
    user_dir = env_auth / "utenti" / UUID_DEL.lower()
    assert user_dir.exists()
    assert len(list(user_dir.iterdir())) > 0

    # Verifica presenza record nel DB
    db_path = resolve_db_path(env_auth)
    conn = open_db(db_path)
    u_row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (UUID_DEL,)).fetchone()
    assert u_row is not None
    conn.close()

    # 3. Chiamata DELETE /account/me
    del_res = client.delete("/account/me", headers=headers)
    assert del_res.status_code == 204

    # 4. Verifica che la cartella disco sia stata rimossa
    assert not user_dir.exists()

    # 5. Verifica che nel DB il record utente sia rimosso e sia presente in utenti_eliminati
    conn = open_db(db_path)
    u_row_post = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (UUID_DEL,)).fetchone()
    assert u_row_post is None
    del_row = conn.execute("SELECT * FROM utenti_eliminati WHERE user_id = ?", (UUID_DEL,)).fetchone()
    assert del_row is not None
    assert del_row["user_id"] == UUID_DEL
    conn.close()

    # 6. Tentativo di riutilizzare il token JWT: deve restituire 401 ACCOUNT_DELETED
    post_del_res = client.get("/me", headers=headers)
    assert post_del_res.status_code == 401
    err_body = post_del_res.json()
    assert err_body["detail"]["code"] == "ACCOUNT_DELETED"


def test_delete_account_in_modalita_locale_restituisce_409(tmp_path, monkeypatch):
    dati = tmp_path / "dati_locali"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))

    app = create_app(str(dati))
    client = TestClient(app)

    res = client.delete("/account/me")
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "AUTH_REQUIRED_FOR_FEATURE"
