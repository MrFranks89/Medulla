"""Prove TDD per il punto 2.5 (Rapporto Claude 29/12/2026 + decisione committente 30/12/2026):
eliminazione account utente sullo stesso percorso completo e riprendibile dell'admin
(Auth Supabase + Storage + DB), pulizia quote_mensili/draft_jobs/storage_oggetti,
conservazione pseudonimizzata dei soli dati fiscali e anti-abuso, ripresa dopo errore
parziale e nuova registrazione con la stessa email senza 401 né dati ereditati.
"""
from __future__ import annotations

from datetime import datetime, timezone
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import jwt

from formazione_api.account import user_self_delete
from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.supabase_admin import HttpSupabaseAuthAdminClient, SupabaseAuthAdminError
from formazione_api.generation.jobs import crea_o_riusa_job
from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-2-5.supabase.co"
JWT_SECRET = "segreto_jwt_claude_2_5_delete_2026!!"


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


class _FakeAuthAdmin:
    def __init__(self, fail_times: int = 0) -> None:
        self.deleted: list[str] = []
        self._fail_remaining = fail_times

    def delete_user(self, user_id: str) -> None:
        if self._fail_remaining > 0:
            self._fail_remaining -= 1
            raise SupabaseAuthAdminError("AUTH_DELETE_NETWORK_ERROR", "Supabase Auth temporaneamente non raggiungibile.", 502)
        self.deleted.append(user_id)


def _setup_app(tmp_path, monkeypatch, auth_client: _FakeAuthAdmin):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(str(tmp_path))
    app.state.supabase_auth_admin = auth_client
    return app, TestClient(app)


def test_2_5_eliminazione_utente_completa_supabase_storage_db_e_conservazione_fiscale_pseudonimizzata(tmp_path, monkeypatch):
    fake_auth = _FakeAuthAdmin()
    app, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    uid1 = str(uuid.uuid4())
    email = "utente25@medulla.test"
    h1 = {"Authorization": f"Bearer {_jwt(uid1, email)}"}

    assert client.get("/me", headers=h1).status_code == 200
    r_up = client.post("/documents", files={"file": ("note.txt", b"Testo di studio personale.")}, headers=h1)
    assert r_up.status_code == 201
    doc_id = r_up.json()["id"]
    crea_o_riusa_job(tmp_path, user_id=uid1, extraction_id=doc_id, blocchi_totali=2)

    # Inserisce una transazione fiscale completata e un voucher collegato
    now_iso = datetime.now(timezone.utc).isoformat()
    db_path = resolve_db_path(tmp_path)
    conn = open_db(db_path)
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO transazioni_acquisto (
                transaction_id, user_id, piano, stato,
                importo_listino_centesimi, sconto_centesimi, importo_finale_centesimi,
                valuta, voucher_id, provider, evento_webhook_id, periodo_mesi,
                creato_il, completato_il, aggiornato_il
            ) VALUES ('tx-fisc-25', ?, 'pro', 'completed', 499, 0, 499, 'EUR', NULL, 'mock', 'ev-fisc-25', 1, ?, ?, ?)
            """,
            (uid1, now_iso, now_iso, now_iso),
        )
    conn.close()

    # Self-delete (utente NON admin!)
    r_del = client.delete("/account/me", headers=h1)
    assert r_del.status_code == 204, r_del.text
    assert fake_auth.deleted == [uid1]
    assert not (tmp_path / "utenti" / uid1.lower()).exists()

    conn = open_db(db_path)
    try:
        # Dati personali e operativi eliminati integralmente
        for tbl in ("utenti", "corsi_utente", "quote_mensili", "draft_jobs", "storage_oggetti"):
            cnt = conn.execute(f"SELECT COUNT(*) AS n FROM {tbl} WHERE user_id = ?", (uid1,)).fetchone()["n"]
            assert cnt == 0, f"Righe residue in {tbl} per {uid1}"

        # Dati fiscali conservati MA pseudonimizzati (mai user_id in chiaro)
        tx = conn.execute("SELECT user_id, importo_finale_centesimi FROM transazioni_acquisto WHERE transaction_id = 'tx-fisc-25'").fetchone()
        assert tx is not None
        assert tx["importo_finale_centesimi"] == 499
        assert tx["user_id"].startswith("anon_") and tx["user_id"] != uid1

        # email_viste: nessun primo_user_id in chiaro residuo (pseudonimizzato per anti-abuso)
        ev_raw = conn.execute("SELECT COUNT(*) AS n FROM email_viste WHERE primo_user_id = ?", (uid1,)).fetchone()["n"]
        assert ev_raw == 0

        # Job di eliminazione completato e con email pseudonimizzata (nessuna email in chiaro)
        job = conn.execute("SELECT * FROM eliminazioni_account_job WHERE user_id = ?", (uid1,)).fetchone()
        assert job is not None
        assert job["stato"] == "completed"
        assert job["step_auth_done"] == 1
        assert job["step_storage_done"] == 1
        assert job["step_db_done"] == 1
        assert email not in str(job["target_email_norm"])
    finally:
        conn.close()

    # Vecchio JWT rifiutato con 401 ACCOUNT_DELETED
    assert client.get("/me", headers=h1).status_code == 401

    # Nuova iscrizione su Supabase con la STESSA email -> nuovo UUID pulito, ZERO 401, ZERO dati/quote ereditati!
    uid2 = str(uuid.uuid4())
    h2 = {"Authorization": f"Bearer {_jwt(uid2, email)}"}
    r_me2 = client.get("/me", headers=h2)
    assert r_me2.status_code == 200, r_me2.text
    assert r_me2.json()["user_id"] == uid2
    assert r_me2.json()["quota_mensile"]["corsi_usati_mese"] == 0
    assert client.get("/account/courses", headers=h2).json()["courses"] == []


def test_2_5_eliminazione_riprendibile_dopo_errore_auth_mai_falso_successo(tmp_path, monkeypatch):
    fake_auth = _FakeAuthAdmin(fail_times=1)
    _, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'resume25@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200

    # 1° tentativo: Supabase Auth fallisce con 502 -> l'endpoint NON deve rispondere 204!
    r1 = client.delete("/account/me", headers=headers)
    assert r1.status_code == 502
    assert r1.json()["detail"]["code"] == "AUTH_DELETE_NETWORK_ERROR"

    # 2° tentativo: riprende e completa senza 401 intermedio!
    r2 = client.delete("/account/me", headers=headers)
    assert r2.status_code == 204, r2.text
    assert fake_auth.deleted == [uid]
    assert client.get("/me", headers=headers).status_code == 401


def test_2_5_errore_db_dopo_auth_eliminato_sanificato_e_ripresa_idempotente(tmp_path, monkeypatch):
    fake_auth = _FakeAuthAdmin()
    _, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    uid = str(uuid.uuid4())
    email = "dbfail25@medulla.test"
    headers = {"Authorization": f"Bearer {_jwt(uid, email)}"}
    assert client.get("/me", headers=headers).status_code == 200

    orig_cleanup = user_self_delete._pulisci_db_e_anonimizza
    monkeypatch.setattr(
        user_self_delete,
        "_pulisci_db_e_anonimizza",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("sqlite_master locked secret detail")),
    )
    r1 = client.delete("/account/me", headers=headers)
    assert r1.status_code == 503, r1.text
    body1 = r1.json()
    assert body1["detail"]["code"] == "DB_DELETE_FAILED"
    assert "sqlite_master" not in r1.text
    assert "secret detail" not in r1.text
    assert fake_auth.deleted == [uid]

    db_path = resolve_db_path(tmp_path)
    conn = open_db(db_path)
    try:
        job = conn.execute("SELECT * FROM eliminazioni_account_job WHERE user_id = ?", (uid,)).fetchone()
        assert job is not None and job["stato"] == "failed"
        assert job["step_auth_done"] == 1 and job["step_db_done"] == 0
    finally:
        conn.close()

    monkeypatch.setattr(user_self_delete, "_pulisci_db_e_anonimizza", orig_cleanup)
    r2 = client.delete("/account/me", headers=headers)
    assert r2.status_code == 204, r2.text
    # Auth era già completato: nessuna seconda chiamata necessaria
    assert fake_auth.deleted == [uid]

    # Dopo completamento il vecchio JWT riceve 401 ovunque, nuovo account stessa email è pulito
    assert client.get("/me", headers=headers).status_code == 401
    assert client.delete("/account/me", headers=headers).status_code == 401
    uid2 = str(uuid.uuid4())
    h2 = {"Authorization": f"Bearer {_jwt(uid2, email)}"}
    assert client.get("/me", headers=h2).status_code == 200


def test_2_5_job_self_in_progress_blocca_rotte_normali_ma_consente_ripresa_self_non_admin(tmp_path, monkeypatch):
    fake_auth = _FakeAuthAdmin()
    _, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'stuck25@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200

    # Simula un crash / DB down che lascia il job self in 'in_progress' dopo Auth eliminato
    now_iso = datetime.now(timezone.utc).isoformat()
    db_path = resolve_db_path(tmp_path)
    conn = open_db(db_path)
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO eliminazioni_account_job (
                user_id, target_email_norm, richiesto_da_user_id, richiesto_da_email,
                stato, step_db_done, step_storage_done, step_auth_done,
                ultimo_errore, tentativi, creato_il, aggiornato_il, completato_il
            ) VALUES (?, 'sha256:test', ?, NULL, 'in_progress', 0, 1, 1, NULL, 1, ?, ?, NULL)
            """,
            (uid, uid, now_iso, now_iso),
        )
    conn.close()

    # Le rotte generali RESTANO bloccate con 401 ACCOUNT_DELETED (tombstone sicuro)
    r_me = client.get("/me", headers=headers)
    assert r_me.status_code == 401 and r_me.json()["detail"]["code"] == "ACCOUNT_DELETED"
    assert client.get("/account/courses", headers=headers).status_code == 401

    # La sola rotta di completamento eliminazione consente la ripresa -> 204
    r_resume = client.delete("/account/me", headers=headers)
    assert r_resume.status_code == 204, r_resume.text
    assert client.get("/me", headers=headers).status_code == 401
    assert client.delete("/account/me", headers=headers).status_code == 401

    # Un job avviato da un ADMIN (richiesto_da_user_id != user_id) NON è riprendibile dall'utente
    uid_adm_target = str(uuid.uuid4())
    h_target = {"Authorization": f"Bearer {_jwt(uid_adm_target, 'admintarget@medulla.test')}"}
    assert client.get("/me", headers=h_target).status_code == 200
    conn = open_db(db_path)
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO eliminazioni_account_job (
                user_id, target_email_norm, richiesto_da_user_id, richiesto_da_email,
                stato, step_db_done, step_storage_done, step_auth_done,
                ultimo_errore, tentativi, creato_il, aggiornato_il, completato_il
            ) VALUES (?, 'admintarget@medulla.test', 'admin-actor-id', 'admin@medulla.test',
                      'in_progress', 0, 0, 0, NULL, 1, ?, ?, NULL)
            """,
            (uid_adm_target, now_iso, now_iso),
        )
    conn.close()
    assert client.delete("/account/me", headers=h_target).status_code == 401


def test_2_5_supabase_auth_404_al_retry_e_idempotente(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "srv-role-test-key")
    calls: list[str] = []

    def _fake_delete(url, headers=None, timeout=None):
        calls.append(url)
        return httpx.Response(404, json={"msg": "User not found"})

    monkeypatch.setattr(httpx, "delete", _fake_delete)
    _, client = _setup_app(tmp_path, monkeypatch, HttpSupabaseAuthAdminClient())

    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'auth404@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200

    r_del = client.delete("/account/me", headers=headers)
    assert r_del.status_code == 204, r_del.text
    assert len(calls) == 1 and uid in calls[0]


def test_2_5_errore_storage_nessun_falso_successo_e_protezioni_admin_invariate(tmp_path, monkeypatch):
    fake_auth = _FakeAuthAdmin()
    monkeypatch.setenv("ADMIN_EMAILS", "bootstrap@medulla.test")
    _, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    # 1. Errore Storage -> 502 (mai 204), poi ripresa -> 204
    uid_st = str(uuid.uuid4())
    h_st = {"Authorization": f"Bearer {_jwt(uid_st, 'storagefail@medulla.test')}"}
    assert client.get("/me", headers=h_st).status_code == 200
    orig_st = user_self_delete._pulisci_storage_utente
    monkeypatch.setattr(
        user_self_delete,
        "_pulisci_storage_utente",
        lambda *_a, **_kw: (_ for _ in ()).throw(OSError("bucket unreachable")),
    )
    r_err = client.delete("/account/me", headers=h_st)
    assert r_err.status_code == 502 and r_err.json()["detail"]["code"] == "STORAGE_DELETE_FAILED"
    assert "bucket unreachable" not in r_err.text
    monkeypatch.setattr(user_self_delete, "_pulisci_storage_utente", orig_st)
    assert client.delete("/account/me", headers=h_st).status_code == 204

    # 2. Protezione bootstrap admin (ADMIN_EMAILS) invariata
    uid_boot = str(uuid.uuid4())
    h_boot = {"Authorization": f"Bearer {_jwt(uid_boot, 'bootstrap@medulla.test')}"}
    assert client.get("/me", headers=h_boot).status_code == 200
    r_boot = client.delete("/account/me", headers=h_boot)
    assert r_boot.status_code == 409 and r_boot.json()["detail"]["code"] == "BOOTSTRAP_ADMIN_DELETE_FORBIDDEN"

    # 3. Protezione ultimo amministratore attivo (ruoli_admin) invariata
    monkeypatch.setenv("ADMIN_EMAILS", "")
    uid_last = str(uuid.uuid4())
    h_last = {"Authorization": f"Bearer {_jwt(uid_last, 'lastadmin@medulla.test')}"}
    assert client.get("/me", headers=h_last).status_code == 200
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO ruoli_admin (
                user_id, email_norm, attivo, concesso_da_user_id, concesso_da_email,
                concesso_il, revocato_da_user_id, revocato_il, aggiornato_il
            ) VALUES (?, 'lastadmin@medulla.test', 1, ?, 'lastadmin@medulla.test', ?, NULL, NULL, ?)
            """,
            (uid_last, uid_last, now_iso, now_iso),
        )
    conn.close()
    r_last = client.delete("/account/me", headers=h_last)
    assert r_last.status_code == 409 and r_last.json()["detail"]["code"] == "LAST_ADMIN_PROTECTED"


def test_2_5_db_down_impedisce_anche_update_failed_ma_ripresa_completa_al_ritorno(tmp_path, monkeypatch):
    """Se il DB è irraggiungibile anche durante _marca_fallimento, risponde 503 sanificato e al ritorno completa 204."""
    fake_auth = _FakeAuthAdmin()
    _, client = _setup_app(tmp_path, monkeypatch, fake_auth)

    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'dbdown25@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200

    orig_open_db = user_self_delete.open_db
    open_calls = {"n": 0}

    def _flaky_open_db(path):
        open_calls["n"] += 1
        # 1=init job, 2=step_storage_done, 3=step_auth_done -> dalla 4a (fase finale DB + _marca_fallimento) DB giù!
        if open_calls["n"] >= 4:
            raise RuntimeError("connection refused postgres internal host 10.0.0.5")
        return orig_open_db(path)

    monkeypatch.setattr(user_self_delete, "open_db", _flaky_open_db)
    r1 = client.delete("/account/me", headers=headers)
    assert r1.status_code == 503, r1.text
    assert r1.json()["detail"]["code"] == "DB_DELETE_FAILED"
    assert "10.0.0.5" not in r1.text and "postgres internal" not in r1.text
    assert fake_auth.deleted == [uid]

    # DB ripristinato: il job è rimasto in_progress -> /me resta 401, DELETE /account/me riprende -> 204!
    monkeypatch.setattr(user_self_delete, "open_db", orig_open_db)
    assert client.get("/me", headers=headers).status_code == 401
    r2 = client.delete("/account/me", headers=headers)
    assert r2.status_code == 204, r2.text
    assert client.get("/me", headers=headers).status_code == 401
    assert client.delete("/account/me", headers=headers).status_code == 401
