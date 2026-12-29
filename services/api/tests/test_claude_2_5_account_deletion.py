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
import jwt

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.supabase_admin import SupabaseAuthAdminError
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
