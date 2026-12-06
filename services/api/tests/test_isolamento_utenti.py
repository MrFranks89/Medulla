import time
import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.main import create_app
from test_generation_http import Provider

SEGRETO_TEST = "segreto_jwt_super_sicuro_per_i_test_12345"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"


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


def test_isolamento_documenti_estrazioni_corsi_tra_utenti(env_auth, tmp_path):
    app = create_app(str(env_auth))
    app.state.generation_provider = Provider()
    client = TestClient(app)

    token_a = _crea_token(UUID_A, "utenteA@example.com")
    token_b = _crea_token(UUID_B, "utenteB@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}", "X-Device-Id": "dev-a"}
    headers_b = {"Authorization": f"Bearer {token_b}", "X-Device-Id": "dev-b"}

    # 1. Utente A carica un documento
    upload_res_a = client.post(
        "/documents",
        headers=headers_a,
        files={"file": ("manuale_a.txt", b"Contenuto riservato utente A\nSeconda riga")}
    )
    assert upload_res_a.status_code == 201, upload_res_a.text
    doc_id_a = upload_res_a.json()["id"]

    # 2. Utente B tenta di accedere al documento di A
    # GET preview
    prev_res_b = client.get(f"/documents/{doc_id_a}/pages/1/preview", headers=headers_b)
    assert prev_res_b.status_code == 404

    # POST extract
    extract_payload = {"selection": {"mode": "all"}, "engine": "native"}
    ext_res_b = client.post(f"/documents/{doc_id_a}/extract", json=extract_payload, headers=headers_b)
    assert ext_res_b.status_code == 404

    # DELETE document
    del_res_b = client.delete(f"/documents/{doc_id_a}", headers=headers_b)
    assert del_res_b.status_code == 404

    # 3. Utente A estrae il proprio documento
    ext_res_a = client.post(f"/documents/{doc_id_a}/extract", json=extract_payload, headers=headers_a)
    assert ext_res_a.status_code == 201, ext_res_a.text
    ext_id_a = ext_res_a.json()["id"]

    # Utente B non vede l'estrazione di A
    get_ext_b = client.get(f"/extractions/{ext_id_a}", headers=headers_b)
    assert get_ext_b.status_code == 404

    # Utente B non può generare corsi sull'estrazione di A
    gen_res_b = client.post(f"/extractions/{ext_id_a}/generate", json={"title": "Corso Hacker"}, headers=headers_b)
    assert gen_res_b.status_code == 404

    # 4. Utente A genera un corso / bozza
    gen_res_a = client.post(f"/extractions/{ext_id_a}/generate", json={"title": "Corso Utente A"}, headers=headers_a)
    assert gen_res_a.status_code == 201, gen_res_a.text
    draft_id_a = gen_res_a.json()["id"]

    # Utente B non può vedere o modificare la bozza di A
    draft_b = client.get(f"/drafts/{draft_id_a}", headers=headers_b)
    assert draft_b.status_code == 404

    edit_payload = {"expectedRevision": 1, "course": gen_res_a.json()["course"]}
    edit_b = client.put(f"/drafts/{draft_id_a}", json=edit_payload, headers=headers_b)
    assert edit_b.status_code == 404

    # Utente B non può pubblicare la bozza di A
    pub_b = client.post(f"/drafts/{draft_id_a}/publish", json={"expectedRevision": 1, "confirmReviewed": True}, headers=headers_b)
    assert pub_b.status_code == 404

    # Utente B non può vedere il corso pubblicato di A
    course_b = client.get(f"/courses/{draft_id_a}", headers=headers_b)
    assert course_b.status_code == 404

    # Utente B non vede il corso di A in /account/courses
    courses_list_b = client.get("/account/courses", headers=headers_b)
    assert courses_list_b.status_code == 200
    ids_b = [c["extractionId"] for c in courses_list_b.json()["courses"]]
    assert ext_id_a not in ids_b
    assert draft_id_a not in ids_b

    # Utente A vede il proprio corso in /account/courses
    courses_list_a = client.get("/account/courses", headers=headers_a)
    assert courses_list_a.status_code == 200
    ids_a = [c["extractionId"] for c in courses_list_a.json()["courses"]]
    assert ext_id_a in ids_a or draft_id_a in ids_a

    # 5. Viceversa: Utente B carica un documento, Utente A non può accedervi
    upload_res_b = client.post(
        "/documents",
        headers=headers_b,
        files={"file": ("manuale_b.txt", b"Contenuto riservato utente B\nSeconda riga")}
    )
    assert upload_res_b.status_code == 201
    doc_id_b = upload_res_b.json()["id"]

    prev_res_a = client.get(f"/documents/{doc_id_b}/pages/1/preview", headers=headers_a)
    assert prev_res_a.status_code == 404

    del_res_a = client.delete(f"/documents/{doc_id_b}", headers=headers_a)
    assert del_res_a.status_code == 404

    ext_res_a_on_b = client.post(f"/documents/{doc_id_b}/extract", json=extract_payload, headers=headers_a)
    assert ext_res_a_on_b.status_code == 404
