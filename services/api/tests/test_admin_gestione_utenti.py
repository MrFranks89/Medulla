"""Test gestione utenti admin: migrazione 013/010, piano manuale, ruoli persistenti ed eliminazione completa."""
from __future__ import annotations

import json
import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.db_mysql import translate_sql_for_mysql
from formazione_api.account.db_postgres import translate_sql_for_postgres
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.inviti_repo import crea_e_invia_invito_email
from formazione_api.account.migrazioni_013 import MYSQL_MIGRAZIONE_013, POSTGRES_MIGRAZIONE_013
from formazione_api.account.pagamenti import elabora_evento_webhook
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.account.supabase_admin import SupabaseAuthAdminError
from formazione_api.main import create_app
from formazione_api.storage_backend import InMemoryStorageBackend

SUPABASE_URL = "https://admin-test.medulla.test"
JWT_SECRET = "segreto-jwt-admin-mgmt-32-caratteri!!"
ADMIN_ID = "11111111-1111-4111-8111-111111111111"
USER_A = "22222222-2222-4222-8222-222222222222"
USER_B = "33333333-3333-4333-8333-333333333333"
ADMIN_EMAIL = "boss@medulla.test"
USER_A_EMAIL = "alice@medulla.test"
USER_B_EMAIL = "bob@medulla.test"


def _jwt(uid: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def _headers(uid: str, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {_jwt(uid, email)}"}


class _FakeAuthAdmin:
    def __init__(self, *, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls: list[str] = []

    def delete_user(self, user_id: str) -> None:
        self.calls.append(user_id)
        if len(self.calls) <= self.fail_times:
            raise SupabaseAuthAdminError("AUTH_DELETE_FAILED", "Errore temporaneo Auth simulato.", 502)


class _FlakyStorageBackend(InMemoryStorageBackend):
    def __init__(self, *, fail_delete: bool = False) -> None:
        super().__init__()
        self.fail_delete = fail_delete

    def delete(self, key: str) -> bool:
        if self.fail_delete:
            raise RuntimeError("Errore simulato delete Storage")
        return super().delete(key)


def _make_app(tmp_path: Path, monkeypatch, *, backend=None):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN_EMAIL)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(tmp_path))
    app = create_app(storage_dir=tmp_path)
    if backend is not None:
        app.state.store.backend = backend
    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        get_or_create_utente(conn, ADMIN_ID, ADMIN_EMAIL)
        get_or_create_utente(conn, USER_A, USER_A_EMAIL)
        get_or_create_utente(conn, USER_B, USER_B_EMAIL)
    finally:
        conn.close()
    return app


def test_migrazione_010_postgres_rls_rollback_failsafe_e_mysql() -> None:
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    up_sql = (mig_dir / "010_ruoli_admin_audit_e_eliminazioni.sql").read_text(encoding="utf-8")
    rb_sql = (mig_dir / "010_rollback.sql").read_text(encoding="utf-8")
    pg_rt = "\n".join(POSTGRES_MIGRAZIONE_013)
    my_rt = "\n".join(MYSQL_MIGRAZIONE_013)

    for tbl in ("medulla_ruoli_admin", "medulla_audit_admin", "medulla_eliminazioni_account_job"):
        assert tbl in up_sql
        assert tbl in rb_sql
        assert f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY" in up_sql
        assert f"ALTER TABLE public.{tbl} FORCE ROW LEVEL SECURITY" in up_sql
        assert f"REVOKE ALL ON TABLE public.{tbl} FROM anon, authenticated" in up_sql
        assert f"deny_all_client_{tbl}" in up_sql
        assert f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY" in pg_rt
        assert f"ALTER TABLE public.{tbl} FORCE ROW LEVEL SECURITY" in pg_rt
        assert tbl in my_rt
    assert "VALUES (13," in up_sql
    assert "RAISE EXCEPTION" in rb_sql
    assert rb_sql.find("RAISE EXCEPTION") < rb_sql.find("DROP TABLE")

    for q in (
        "SELECT * FROM ruoli_admin WHERE user_id = ?",
        "INSERT INTO audit_admin (azione) VALUES (?)",
        "SELECT * FROM eliminazioni_account_job WHERE user_id = ?",
    ):
        assert "medulla_" in translate_sql_for_postgres(q)
        assert "medulla_" in translate_sql_for_mysql(q)


def test_cambio_piano_tutte_transizioni_idempotenza_audit_e_protezione_webhook(tmp_path: Path, monkeypatch) -> None:
    app = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)
    h_admin = _headers(ADMIN_ID, ADMIN_EMAIL)
    h_user = _headers(USER_A, USER_A_EMAIL)

    # Non-admin riceve 403 su tutte le nuove rotte
    assert client.patch(f"/admin/users/{USER_B}/plan", json={"piano": "pro"}, headers=h_user).status_code == 403
    assert client.patch(f"/admin/users/{USER_B}/admin-role", json={"is_admin": True}, headers=h_user).status_code == 403
    assert client.request("DELETE", f"/admin/users/{USER_B}", json={"confirm_email": USER_B_EMAIL}, headers=h_user).status_code == 403

    # Target inesistente -> 404
    missing_id = "99999999-9999-4999-8999-999999999999"
    assert client.patch(f"/admin/users/{missing_id}/plan", json={"piano": "pro"}, headers=h_admin).status_code == 404
    assert client.patch(f"/admin/users/{missing_id}/admin-role", json={"is_admin": True}, headers=h_admin).status_code == 404
    assert client.request("DELETE", f"/admin/users/{missing_id}", json={"confirm_email": "x@y.it"}, headers=h_admin).status_code == 404

    # Salva documento utente e verifica che nessun downgrade lo cancelli
    user_store = app.state.store.per_utente(USER_A)
    doc_id = user_store.new_id()
    user_store.save_bytes(doc_id, "document.json", b'{"id":"doc","name":"appunti.pdf","kind":"pdf"}')

    # Tutte le 6 transizioni ascendenti e discendenti
    for target_plan in ("pro", "ultra", "pro", "base", "ultra", "base"):
        r = client.patch(f"/admin/users/{USER_A}/plan", json={"piano": target_plan}, headers=h_admin)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["changed"] is True
        assert data["piano_nuovo"] == target_plan
        assert data["motivo"] == "admin_manual"
        # Permessi aggiornati subito alla richiesta successiva
        me = client.get("/account/me", headers=h_user).json()
        assert me["piano_effettivo"] == target_plan
        assert me["permessi"]["ripetizione_voce"] is (target_plan == "ultra")

    # Idempotenza su piano già attivo
    r_idem = client.patch(f"/admin/users/{USER_A}/plan", json={"piano": "base"}, headers=h_admin)
    assert r_idem.status_code == 200
    assert r_idem.json()["changed"] is False
    assert user_store.exists(doc_id, "document.json")

    # Nessuna transazione, voucher o email commerciale creata dal cambio manuale
    conn = open_db(resolve_db_path(tmp_path))
    try:
        assert conn.execute("SELECT COUNT(*) FROM transazioni_acquisto WHERE user_id = ?", (USER_A,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM voucher").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM email_outbox").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM audit_admin WHERE target_user_id = ? AND azione = 'plan_change'", (USER_A,)).fetchone()[0] == 6
    finally:
        conn.close()

    # Protezione: webhook tardivo di una vecchia transazione (anteriore ad admin_manual) non sovrascrive il piano
    elabora_evento_webhook(
        tmp_path,
        payload={
            "event_id": "evt-old-1",
            "event_type": "payment.completed",
            "transaction_id": "tx-old-1",
            "user_id": USER_A,
            "piano": "pro",
            "occurred_at": "2026-01-01T00:00:00+00:00",
        },
        email_provider=MockEmailProvider(),
    )
    assert client.get("/account/me", headers=h_user).json()["piano_effettivo"] == "base"


def test_promozione_revoca_admin_persistente_e_protezioni_lockout(tmp_path: Path, monkeypatch) -> None:
    app = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)
    h_boss = _headers(ADMIN_ID, ADMIN_EMAIL)
    h_alice = _headers(USER_A, USER_A_EMAIL)

    # Alice inizialmente non è admin
    assert client.get("/account/me", headers=h_alice).json()["is_admin"] is False
    assert client.get("/admin/dashboard", headers=h_alice).status_code == 403

    # Promozione Alice ad amministratore
    r_grant = client.patch(f"/admin/users/{USER_A}/admin-role", json={"is_admin": True}, headers=h_boss)
    assert r_grant.status_code == 200
    assert r_grant.json()["is_admin"] is True
    assert r_grant.json()["admin_source"] == "console"

    # Idempotenza grant
    r_grant2 = client.patch(f"/admin/users/{USER_A}/admin-role", json={"is_admin": True}, headers=h_boss)
    assert r_grant2.status_code == 200 and r_grant2.json()["changed"] is False

    # Riconoscimento immediato su tutte le guardie (GET /me, /admin/dashboard, policy)
    me_alice = client.get("/account/me", headers=h_alice).json()
    assert me_alice["is_admin"] is True
    assert me_alice["piano_effettivo"] == "base"  # piano commerciale invariato!
    assert me_alice["permessi"]["ripetizione_voce"] is True
    assert client.get("/admin/dashboard", headers=h_alice).status_code == 200

    # Auto-revoca vietata (409)
    r_self = client.patch(f"/admin/users/{USER_A}/admin-role", json={"is_admin": False}, headers=h_alice)
    assert r_self.status_code == 409
    assert r_self.json()["detail"]["code"] == "SELF_ADMIN_REVOKE_FORBIDDEN"

    # Bootstrap admin (ADMIN_EMAILS) non revocabile da UI (409)
    r_boot = client.patch(f"/admin/users/{ADMIN_ID}/admin-role", json={"is_admin": False}, headers=h_alice)
    assert r_boot.status_code == 409
    assert r_boot.json()["detail"]["code"] == "BOOTSTRAP_ADMIN_NOT_REVOCABLE"

    # Revoca Alice da parte di Boss: efficace subito alla richiesta successiva
    r_rev = client.patch(f"/admin/users/{USER_A}/admin-role", json={"is_admin": False}, headers=h_boss)
    assert r_rev.status_code == 200 and r_rev.json()["is_admin"] is False
    assert client.get("/account/me", headers=h_alice).json()["is_admin"] is False
    assert client.get("/admin/dashboard", headers=h_alice).status_code == 403


def test_eliminazione_completa_errori_auth_storage_retry_idempotente_e_zero_residui(tmp_path: Path, monkeypatch) -> None:
    storage = _FlakyStorageBackend(fail_delete=False)
    app = _make_app(tmp_path, monkeypatch, backend=storage)
    auth_fake = _FakeAuthAdmin(fail_times=1)
    app.state.supabase_auth_admin = auth_fake
    client = TestClient(app)
    h_boss = _headers(ADMIN_ID, ADMIN_EMAIL)
    h_alice = _headers(USER_A, USER_A_EMAIL)

    # Semina dati di Alice: documento in Storage, invito email, ruolo admin console, transazione finanziaria
    user_store = app.state.store.per_utente(USER_A)
    doc_id = user_store.new_id()
    user_store.save_bytes(doc_id, "source", b"%PDF-1.4 sample")
    user_store.save_bytes(doc_id, "document.json", b'{"id":"d","name":"doc.pdf","kind":"pdf"}')
    crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id=USER_A,
        invitante_email=USER_A_EMAIL,
        nome_visualizzato="Alice",
        email_destinatario="friend@medulla.test",
        email_provider=MockEmailProvider(),
    )
    client.patch(f"/admin/users/{USER_A}/admin-role", json={"is_admin": True}, headers=h_boss)
    conn = open_db(resolve_db_path(tmp_path))
    try:
        with db_transaction(conn):
            conn.execute(
                "INSERT INTO transazioni_acquisto (transaction_id, user_id, piano, stato, "
                "importo_listino_centesimi, sconto_centesimi, importo_finale_centesimi, valuta, "
                "provider, periodo_mesi, creato_il, aggiornato_il) "
                "VALUES ('tx-alice-1', ?, 'pro', 'completed', 990, 0, 990, 'EUR', 'stripe', 1, '2026-12-01T10:00:00Z', '2026-12-01T10:00:00Z')",
                (USER_A,),
            )
    finally:
        conn.close()

    # Protezioni preliminari: auto-eliminazione, bootstrap admin, email errata
    assert client.request("DELETE", f"/admin/users/{ADMIN_ID}", json={"confirm_email": ADMIN_EMAIL}, headers=h_boss).status_code == 409
    assert client.request("DELETE", f"/admin/users/{USER_A}", json={"confirm_email": "sbagliata@medulla.test"}, headers=h_boss).status_code == 422

    # Tentativo 1: errore Auth -> 502, nessun falso successo, utente già bloccato
    r1 = client.request("DELETE", f"/admin/users/{USER_A}", json={"confirm_email": USER_A_EMAIL}, headers=h_boss)
    assert r1.status_code == 502
    assert r1.json()["detail"]["code"] == "AUTH_DELETE_FAILED"
    assert client.get("/account/me", headers=h_alice).status_code == 401

    # Tentativo 2: Auth riesce, ma Storage fallisce -> 502, step_auth_done=1, step_storage_done=0
    storage.fail_delete = True
    r2 = client.request("DELETE", f"/admin/users/{USER_A}", json={"confirm_email": USER_A_EMAIL}, headers=h_boss)
    assert r2.status_code == 502
    assert r2.json()["detail"]["code"] == "STORAGE_DELETE_FAILED"
    assert len(auth_fake.calls) == 2

    # Tentativo 3 (retry riprendibile): Auth NON richiamato, Storage + DB completano -> 200
    storage.fail_delete = False
    r3 = client.request("DELETE", f"/admin/users/{USER_A}", json={"confirm_email": USER_A_EMAIL}, headers=h_boss)
    assert r3.status_code == 200, r3.text
    assert r3.json()["deleted"] is True
    assert r3.json()["job"]["stato"] == "completed"
    assert len(auth_fake.calls) == 2  # step_auth_done era già 1!

    # Tentativo 4: idempotente dopo completamento
    r4 = client.request("DELETE", f"/admin/users/{USER_A}", json={"confirm_email": USER_A_EMAIL}, headers=h_boss)
    assert r4.status_code == 200 and r4.json()["idempotent"] is True

    # Verifica zero residui (Storage, file locali, DB, ruoli, inviti) + transazione pseudonimizzata
    assert storage.list_keys(f"users/{USER_A}/") == []
    assert not user_store.root.exists()
    assert client.get("/account/me", headers=h_alice).status_code == 401

    conn2 = open_db(resolve_db_path(tmp_path))
    try:
        assert conn2.execute("SELECT COUNT(*) FROM utenti WHERE user_id = ?", (USER_A,)).fetchone()[0] == 0
        assert conn2.execute("SELECT COUNT(*) FROM ruoli_admin WHERE user_id = ?", (USER_A,)).fetchone()[0] == 0
        assert conn2.execute("SELECT COUNT(*) FROM inviti WHERE invitante_user_id = ? OR invitato_user_id = ?", (USER_A, USER_A)).fetchone()[0] == 0
        assert conn2.execute("SELECT COUNT(*) FROM storage_oggetti WHERE user_id = ?", (USER_A,)).fetchone()[0] == 0
        tx = conn2.execute("SELECT user_id FROM transazioni_acquisto WHERE transaction_id = 'tx-alice-1'").fetchone()
        assert tx is not None and str(tx["user_id"]).startswith("anon_")
    finally:
        conn2.close()
