"""Test Blocco A (Ordine 19): metadati elenco GET /account/courses e DELETE /account/courses/{id}."""
import time
import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.corsi import salva_corso_utente
from formazione_api.main import create_app

SEGRETO_TEST = "segreto_jwt_super_sicuro_per_i_test_12345"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"


def _token(user_id: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL_TEST}/auth/v1",
            "iat": now,
            "exp": now + 3600,
            "is_anonymous": False,
        },
        SEGRETO_TEST,
        algorithm="HS256",
    )


@pytest.fixture
def env_auth(tmp_path, monkeypatch):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL_TEST)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO_TEST)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    return dati


def test_elenco_corsi_include_moduli_e_domande_e_delete_isolata(env_auth):
    app = create_app(str(env_auth))
    client = TestClient(app)

    headers_a = {"Authorization": f"Bearer {_token(UUID_A, 'a@test.it')}", "X-Device-Id": "dev-a"}
    headers_b = {"Authorization": f"Bearer {_token(UUID_B, 'b@test.it')}", "X-Device-Id": "dev-b"}

    # Provisioning utenti
    assert client.get("/me", headers=headers_a).status_code == 200
    assert client.get("/me", headers=headers_b).status_code == 200

    # Salva corso per utente A
    store_a = app.state.store.per_utente(UUID_A)
    cid = store_a.new_id()
    store_a.save(
        cid,
        "course.json",
        {
            "id": cid,
            "status": "published",
            "course": {
                "title": "Diritto Costituzionale",
                "modules": [{"id": "m1"}, {"id": "m2"}],
                "questions": [{"id": "q1"}, {"id": "q2"}, {"id": "q3"}, {"id": "q4"}],
            },
        },
    )
    salva_corso_utente(env_auth, UUID_A, cid, "base")

    # GET /account/courses per A include titolo, moduli, domande e rigenerazioni
    res_list = client.get("/account/courses", headers=headers_a)
    assert res_list.status_code == 200
    courses = res_list.json()["courses"]
    assert len(courses) == 1
    c = courses[0]
    assert c["extractionId"] == cid
    assert c["title"] == "Diritto Costituzionale"
    assert c["modulesCount"] == 2
    assert c["questionsCount"] == 4
    assert c["rigenerazioniUsate"] == 0
    assert c["rigenerazioniRimanenti"] == 3

    # Utente B non può eliminare il corso di A -> 404
    assert client.delete(f"/account/courses/{cid}", headers=headers_b).status_code == 404

    # Utente A elimina il proprio corso -> 204 e file rimosso
    assert client.delete(f"/account/courses/{cid}", headers=headers_a).status_code == 204
    assert not store_a.path(cid, "course.json").exists()
    assert client.get("/account/courses", headers=headers_a).json()["courses"] == []


def test_generazione_crea_una_sola_voce_in_account_courses_e_preserva_rigenerazioni(tmp_path, monkeypatch):
    from formazione_api.account.corsi import puo_rigenerare
    from test_api import extraction, upload
    from test_generation_http import Provider

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(tmp_path)
    app.state.generation_provider = Provider()
    client = TestClient(app)

    doc = upload(client, "appunti.txt", b"Leggere il manuale prima di iniziare la procedura operativa.")
    extracted = extraction(client, doc, {"mode": "all"}).json()
    ext_id = extracted["id"]

    res = client.post(f"/extractions/{ext_id}/generate", json={"title": "Corso Sicurezza M02"})
    assert res.status_code == 201, res.text
    draft_id = res.json()["id"]

    # GET /account/courses restituisce ESATTAMENTE 1 voce (il corso, non l'estrazione orfana)
    list_res = client.get("/account/courses")
    assert list_res.status_code == 200
    courses = list_res.json()["courses"]
    assert len(courses) == 1
    assert courses[0]["extractionId"] == draft_id
    assert courses[0]["title"] == "Corso Sicurezza M02"
    assert courses[0]["questionsCount"] == 1

    # L'apertura del corso risponde 200
    assert client.get(f"/drafts/{draft_id}").status_code == 200

    # Rigenerazione sull'estrazione consuma 1 slot come prima
    ammesso, usate, max_rig = puo_rigenerare(tmp_path, "local", ext_id)
    assert (ammesso, usate, max_rig) == (True, 0, 3)

    res2 = client.post(f"/extractions/{ext_id}/generate", json={"title": "Corso Sicurezza M02 v2", "restart": True})
    assert res2.status_code == 201, res2.text
    ammesso2, usate2, max_rig2 = puo_rigenerare(tmp_path, "local", ext_id)
    assert (ammesso2, usate2, max_rig2) == (True, 1, 3)


def test_migrazione_004_nasconde_righe_orfane_preesistenti(tmp_path, monkeypatch):
    import sqlite3
    from formazione_api.account.db import MIGRAZIONE_001, MIGRAZIONE_002, MIGRAZIONE_003, applica_migrazioni, open_db

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    db_path = tmp_path / "accounts.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(MIGRAZIONE_001 + MIGRAZIONE_002 + MIGRAZIONE_003)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, nome TEXT NOT NULL, applicato_il TEXT NOT NULL)"
    )
    conn.executemany(
        "INSERT INTO schema_version VALUES (?, ?, '2026-01-01T00:00:00Z')",
        [(1, "001"), (2, "002"), (3, "003")],
    )
    # Inserisci 1 corso reale (con draft.json su disco) e 1 estrazione orfana (senza course/draft)
    (tmp_path / "real_course_1.draft.json").write_text(
        '{"id":"real_course_1","course":{"title":"Corso Reale","modules":[],"questions":[{"id":"q1"}]}}',
        encoding="utf-8",
    )
    conn.execute(
        "INSERT INTO corsi_utente (extraction_id, user_id, stato, creato_il, aggiornato_il) VALUES ('real_course_1', 'local', 'attivo', '2026-01-01', '2026-01-01')"
    )
    conn.execute(
        "INSERT INTO corsi_utente (extraction_id, user_id, stato, creato_il, aggiornato_il) VALUES ('orphan_ext_1', 'local', 'attivo', '2026-01-01', '2026-01-02')"
    )
    conn.commit()
    conn.close()

    # Applica migrazione 004
    conn2 = open_db(db_path)
    applica_migrazioni(conn2)
    conn2.close()

    client = TestClient(create_app(tmp_path))
    courses = client.get("/account/courses").json()["courses"]
    assert [c["extractionId"] for c in courses] == ["real_course_1"]


def test_generazione_resta_bozza_fino_a_publish_con_revisione(tmp_path, monkeypatch):
    from test_api import extraction, upload
    from test_generation_http import Provider

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(tmp_path)
    app.state.generation_provider = Provider()
    client = TestClient(app)

    doc = upload(client, "appunti.txt", b"Leggere il manuale prima di iniziare la procedura operativa.")
    ext_id = extraction(client, doc, {"mode": "all"}).json()["id"]

    res = client.post(f"/extractions/{ext_id}/generate", json={"title": "Corso Bozza M03"})
    assert res.status_code == 201, res.text
    draft_id = res.json()["id"]
    assert res.json()["status"] == "draft"

    # Non esiste ancora course.json pubblicato
    assert client.get(f"/courses/{draft_id}").status_code == 404
    courses = client.get("/account/courses").json()["courses"]
    assert len(courses) == 1
    assert courses[0]["status"] == "draft"

    # publish senza confirmReviewed -> 422
    bad_pub = client.post(
        f"/drafts/{draft_id}/publish",
        json={"expectedRevision": 1, "confirmReviewed": False},
    )
    assert bad_pub.status_code == 422
    assert client.get(f"/courses/{draft_id}").status_code == 404

    # publish con confirmReviewed=True -> 200 e status diventa published
    ok_pub = client.post(
        f"/drafts/{draft_id}/publish",
        json={"expectedRevision": 1, "confirmReviewed": True},
    )
    assert ok_pub.status_code == 200, ok_pub.text
    assert ok_pub.json()["status"] == "published"
    assert client.get(f"/courses/{draft_id}").status_code == 200
    courses_after = client.get("/account/courses").json()["courses"]
    assert courses_after[0]["status"] == "published"


def test_errore_salva_corso_registrato_in_log_e_generazione_segnala_503_esplicito(tmp_path, monkeypatch, caplog):
    import logging
    from formazione_api.account import corsi as corsi_mod
    from test_api import extraction, upload
    from test_generation_http import Provider

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(tmp_path)
    app.state.generation_provider = Provider()
    client = TestClient(app)

    doc = upload(client, "appunti.txt", b"Leggere il manuale prima di iniziare la procedura operativa.")
    ext_id = extraction(client, doc, {"mode": "all"}).json()["id"]

    def _boom(*args, **kwargs):
        raise RuntimeError("DB non disponibile in test")

    monkeypatch.setattr(corsi_mod, "open_db", _boom)

    with caplog.at_level(logging.ERROR, logger="formazione_api.account"):
        res = client.post(f"/extractions/{ext_id}/generate", json={"title": "Corso M04"})

    assert res.status_code == 503, res.text
    assert res.json()["detail"]["code"] == "COURSES_INDEX_WRITE_ERROR"
    error_records = [r for r in caplog.records if r.levelno == logging.ERROR and r.name == "formazione_api.account"]
    assert len(error_records) >= 1
    assert any("salva_corso_utente" in r.getMessage() for r in error_records)


def test_errore_db_elimina_corso_risponde_500_non_404(tmp_path, monkeypatch, caplog):
    import logging
    from formazione_api.account import corsi as corsi_mod

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    client = TestClient(create_app(tmp_path))

    def _boom(*args, **kwargs):
        raise RuntimeError("Disk I/O error")

    monkeypatch.setattr(corsi_mod, "open_db", _boom)

    with caplog.at_level(logging.ERROR, logger="formazione_api.account"):
        res = client.delete("/account/courses/qualsiasi-id")

    assert res.status_code == 500
    assert res.json()["detail"]["code"] == "DB_ERROR"
    error_records = [r for r in caplog.records if r.levelno == logging.ERROR and r.name == "formazione_api.account"]
    assert any("elimina_corso_utente" in r.getMessage() for r in error_records)


def test_errore_db_rigenerazioni_logga_error_con_ripiego_consentito(tmp_path, monkeypatch, caplog):
    import logging
    from formazione_api.account import corsi as corsi_mod

    def _boom(*args, **kwargs):
        raise RuntimeError("DB down")

    monkeypatch.setattr(corsi_mod, "open_db", _boom)

    with caplog.at_level(logging.ERROR, logger="formazione_api.account"):
        assert corsi_mod.puo_rigenerare(tmp_path, "local", "ext-1")[0] is True
        assert corsi_mod.consuma_rigenerazione(tmp_path, "local", "ext-1")[0] is True

    msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR and r.name == "formazione_api.account"]
    assert any("puo_rigenerare" in m for m in msgs)
    assert any("consuma_rigenerazione" in m for m in msgs)
