"""Collaudo finale a due account (Blocco G - Ordine 16).

Verifica empirica e automatizzata dell'isolamento completo dei dati tra due utenti reali
e dell'efficacia delle policy di autorizzazione e cancellazione.
"""
import time
import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.main import create_app
from test_generation_http import Provider

SEGRETO_TEST = "segreto_jwt_super_sicuro_per_i_test_12345"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
USER_A_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
USER_B_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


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
    dati = tmp_path / "dati_collaudo"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL_TEST)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO_TEST)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    return dati


def test_collaudo_finale_due_account_isolamento_totale(env_auth):
    deleted_auth: list[str] = []

    class _FakeAuth:
        def delete_user(self, user_id: str) -> None:
            deleted_auth.append(user_id)

    app = create_app(str(env_auth))
    app.state.generation_provider = Provider()
    app.state.supabase_auth_admin = _FakeAuth()
    client = TestClient(app)

    token_a = _crea_token(USER_A_ID, "user_a@test.local")
    token_b = _crea_token(USER_B_ID, "user_b@test.local")
    headers_a = {"Authorization": f"Bearer {token_a}", "X-Device-Id": "device-user-a"}
    headers_b = {"Authorization": f"Bearer {token_b}", "X-Device-Id": "device-user-b"}

    # 1. Registrazione/Login Utente A
    me_a = client.get("/me", headers=headers_a)
    assert me_a.status_code == 200
    assert me_a.json()["user_id"] == USER_A_ID
    assert me_a.json()["email"] == "user_a@test.local"

    # 2. Utente A carica un documento riservato, lancia estrazione, crea corso, legge corso
    up_a = client.post(
        "/documents",
        headers=headers_a,
        files={"file": ("Doc_A_Riservato.txt", b"Documento confidenziale di Utente A. Capitolo 1.")}
    )
    assert up_a.status_code == 201
    doc_id_a = up_a.json()["id"]

    extract_payload = {"selection": {"mode": "all"}, "engine": "native"}
    ext_a = client.post(f"/documents/{doc_id_a}/extract", json=extract_payload, headers=headers_a)
    assert ext_a.status_code == 201
    ext_id_a = ext_a.json()["id"]

    gen_a = client.post(
        f"/extractions/{ext_id_a}/generate",
        json={"title": "Corso Riservato A"},
        headers=headers_a
    )
    assert gen_a.status_code == 201
    draft_id_a = gen_a.json()["id"]

    pub_a = client.post(
        f"/drafts/{draft_id_a}/publish",
        json={"expectedRevision": 1, "confirmReviewed": True},
        headers=headers_a
    )
    assert pub_a.status_code == 200

    course_a = client.get(f"/courses/{draft_id_a}", headers=headers_a)
    assert course_a.status_code == 200
    assert course_a.json()["id"] == draft_id_a

    # 3. Registrazione/Login Utente B
    me_b = client.get("/me", headers=headers_b)
    assert me_b.status_code == 200
    assert me_b.json()["user_id"] == USER_B_ID
    assert me_b.json()["email"] == "user_b@test.local"

    # 4. Utente B tenta di accedere alle risorse di A: TUTTI devono fallire con 404
    assert client.get(f"/documents/{doc_id_a}/pages/1/preview", headers=headers_b).status_code == 404
    assert client.get(f"/extractions/{ext_id_a}", headers=headers_b).status_code == 404
    assert client.get(f"/courses/{draft_id_a}", headers=headers_b).status_code == 404
    assert client.get(f"/drafts/{draft_id_a}", headers=headers_b).status_code == 404
    assert client.get(f"/concept-tree/{ext_id_a}", headers=headers_b).status_code == 404

    # 5. Utente B carica un proprio documento "Doc B - Pubblico" e genera il suo corso
    up_b = client.post(
        "/documents",
        headers=headers_b,
        files={"file": ("Doc_B_Pubblico.txt", b"Documento autonomo di Utente B. Modulo Alpha.")}
    )
    assert up_b.status_code == 201
    doc_id_b = up_b.json()["id"]

    ext_b = client.post(f"/documents/{doc_id_b}/extract", json=extract_payload, headers=headers_b)
    assert ext_b.status_code == 201
    ext_id_b = ext_b.json()["id"]

    gen_b = client.post(
        f"/extractions/{ext_id_b}/generate",
        json={"title": "Corso Autonomo B"},
        headers=headers_b
    )
    assert gen_b.status_code == 201
    draft_id_b = gen_b.json()["id"]

    pub_b = client.post(
        f"/drafts/{draft_id_b}/publish",
        json={"expectedRevision": 1, "confirmReviewed": True},
        headers=headers_b
    )
    assert pub_b.status_code == 200

    # 6. Utente A interroga l'elenco dei propri corsi -> vede SOLO il proprio corso, mai quello di B
    courses_a = client.get("/account/courses", headers=headers_a)
    assert courses_a.status_code == 200
    list_a = [c["extractionId"] for c in courses_a.json()["courses"]]
    assert ext_id_a in list_a or draft_id_a in list_a
    assert ext_id_b not in list_a
    assert draft_id_b not in list_a

    # 7. Utente B interroga l'elenco dei propri corsi -> vede SOLO il proprio corso, mai quello di A
    courses_b = client.get("/account/courses", headers=headers_b)
    assert courses_b.status_code == 200
    list_b = [c["extractionId"] for c in courses_b.json()["courses"]]
    assert ext_id_b in list_b or draft_id_b in list_b
    assert ext_id_a not in list_b
    assert draft_id_a not in list_b

    # 8. Utente A cancella il proprio corso e il proprio account
    del_doc_a = client.delete(f"/documents/{doc_id_a}", headers=headers_a)
    assert del_doc_a.status_code == 204

    del_account_a = client.delete("/account/me", headers=headers_a)
    assert del_account_a.status_code == 204

    # 9. Utente B continua a operare normalmente, i suoi dati restano intatti
    course_b = client.get(f"/courses/{draft_id_b}", headers=headers_b)
    assert course_b.status_code == 200
    assert course_b.json()["id"] == draft_id_b

    courses_b_post = client.get("/account/courses", headers=headers_b)
    assert courses_b_post.status_code == 200
    list_b_post = [c["extractionId"] for c in courses_b_post.json()["courses"]]
    assert ext_id_b in list_b_post or draft_id_b in list_b_post

    # 10. Tentativo di riuso del token di A -> 401 ACCOUNT_DELETED
    reuse_a = client.get("/me", headers=headers_a)
    assert reuse_a.status_code == 401
    assert reuse_a.json()["detail"]["code"] == "ACCOUNT_DELETED"
