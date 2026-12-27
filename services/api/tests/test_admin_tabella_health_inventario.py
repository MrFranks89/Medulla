"""Test ordine 2026-12-27: tabella admin (stati/tombstone), /health e diagnostica storage legacy read-only."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

from formazione_api.account import admin_storage_legacy
from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.migrazioni_014 import MYSQL_MIGRAZIONE_014, POSTGRES_MIGRAZIONE_014
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.main import create_app
from formazione_api.storage_legacy_migration import build_legacy_inventory

SUPABASE_URL = "https://diag-test.medulla.test"
JWT_SECRET = "segreto-jwt-tabella-diag-32-caratteri!!"
ADMIN_ID = "11111111-1111-4111-8111-111111111111"
USER_ACT = "22222222-2222-4222-8222-222222222222"
USER_INA = "33333333-3333-4333-8333-333333333333"
USER_DEL = "44444444-4444-4444-8444-444444444444"
USER_OLD_DEL = "55555555-5555-4555-8555-555555555555"
ADMIN_EMAIL = "admin@medulla.test"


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


class _OkAuthAdmin:
    def delete_user(self, user_id: str) -> None:
        return None


def _setup_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN_EMAIL)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "SUPER_SECRET_SERVICE_ROLE_DO_NOT_LEAK")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:SUPER_SECRET_DB_PASS@db.internal:5432/medulla")
    app = create_app(storage_dir=tmp_path)
    app.state.supabase_auth_admin = _OkAuthAdmin()
    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        get_or_create_utente(conn, ADMIN_ID, ADMIN_EMAIL)
        get_or_create_utente(conn, USER_ACT, "attivo@medulla.test")
        get_or_create_utente(conn, USER_INA, "inattivo@medulla.test")
        get_or_create_utente(conn, USER_DEL, "cancellato@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'pro' WHERE user_id = ?", (USER_ACT,))
            conn.execute(
                "UPDATE utenti SET piano = 'ultra', ultimo_accesso_il = '2025-01-01T10:00:00+00:00' WHERE user_id = ?",
                (USER_INA,),
            )
            conn.execute("UPDATE utenti SET piano = 'pro' WHERE user_id = ?", (USER_DEL,))
            # Tombstone storico pre-v14 con target_registrato_il e target_piano NULL (non inventare!)
            conn.execute(
                """
                INSERT INTO eliminazioni_account_job (
                    user_id, target_email_norm, richiesto_da_user_id, richiesto_da_email,
                    stato, step_db_done, step_storage_done, step_auth_done,
                    ultimo_errore, tentativi, creato_il, aggiornato_il, completato_il,
                    target_registrato_il, target_piano
                ) VALUES (?, 'storico@medulla.test', ?, ?, 'completed', 1, 1, 1, NULL, 1,
                          '2026-12-01T10:00:00+00:00', '2026-12-01T10:01:00+00:00', '2026-12-01T10:01:00+00:00',
                          NULL, NULL)
                """,
                (USER_OLD_DEL, ADMIN_ID, ADMIN_EMAIL),
            )
    finally:
        conn.close()
    return app


def test_migrazione_014_postgres_011_rollback_e_mysql() -> None:
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    up_sql = (mig_dir / "011_eliminazioni_metadati_storici.sql").read_text(encoding="utf-8")
    rb_sql = (mig_dir / "011_rollback.sql").read_text(encoding="utf-8")

    assert "target_registrato_il" in up_sql and "target_piano" in up_sql
    assert "VALUES (14," in up_sql
    assert "RAISE EXCEPTION" in rb_sql
    assert rb_sql.find("RAISE EXCEPTION") < rb_sql.find("DROP COLUMN")
    assert any("target_registrato_il" in s for s in POSTGRES_MIGRAZIONE_014)
    assert any("target_registrato_il" in s for s in MYSQL_MIGRAZIONE_014)


def test_tabella_admin_stati_tombstone_ricerca_paginazione_e_guardie(tmp_path: Path, monkeypatch) -> None:
    app = _setup_app(tmp_path, monkeypatch)
    client = TestClient(app)
    h_admin = _headers(ADMIN_ID, ADMIN_EMAIL)
    h_user = _headers(USER_ACT, "attivo@medulla.test")

    # Non-admin 403, anonimo 401
    assert client.get("/admin/dashboard", headers=h_user).status_code == 403
    assert client.get("/admin/dashboard").status_code == 401

    # Elimina USER_DEL per creare un tombstone completo v14 con metadati storici
    r_del = client.request("DELETE", f"/admin/users/{USER_DEL}", json={"confirm_email": "cancellato@medulla.test"}, headers=h_admin)
    assert r_del.status_code == 200

    dash = client.get("/admin/dashboard", headers=h_admin).json()
    by_id = {u["user_id"]: u for u in dash["users"]}
    assert len(dash["users"]) == len(by_id)  # nessuna duplicazione

    assert by_id[USER_ACT]["account_status"] == "active"
    assert by_id[USER_INA]["account_status"] == "inactive"
    assert by_id[USER_DEL]["account_status"] == "deleted"
    assert by_id[USER_DEL]["piano"] == "pro"
    assert by_id[USER_DEL]["registrato_il"] is not None

    # Storico pre-v14: registrato_il e piano restano None (mai riempiti con completato_il!)
    assert by_id[USER_OLD_DEL]["account_status"] == "deleted"
    assert by_id[USER_OLD_DEL]["registrato_il"] is None
    assert by_id[USER_OLD_DEL]["piano"] is None

    # Statistiche: users_total include cancellati (5), active_users_30d esclude cancellati (2: admin + attivo)
    assert dash["stats"]["users_total"] == 5
    assert dash["stats"]["users_deleted_count"] == 2
    assert dash["stats"]["active_users_30d"] == 2

    # Ricerca e paginazione includono i cancellati
    r_search = client.get("/admin/dashboard?q=storico@medulla.test", headers=h_admin).json()
    assert r_search["total"] == 1
    assert r_search["users"][0]["user_id"] == USER_OLD_DEL
    r_page = client.get("/admin/dashboard?limit=2&offset=0", headers=h_admin).json()
    assert len(r_page["users"]) == 2 and r_page["hasMore"] is True

    # Dettaglio tombstone: 200 (mai 404), is_deleted_tombstone=True, documents=[], mutazioni bloccate (409)
    r_tomb = client.get(f"/admin/users/{USER_DEL}", headers=h_admin)
    assert r_tomb.status_code == 200
    tomb_body = r_tomb.json()
    assert tomb_body["is_deleted_tombstone"] is True
    assert tomb_body["documents"] == []
    assert tomb_body["deletion_job"]["stato"] == "completed"
    assert client.patch(f"/admin/users/{USER_DEL}/plan", json={"piano": "ultra"}, headers=h_admin).status_code == 409
    assert client.patch(f"/admin/users/{USER_DEL}/admin-role", json={"is_admin": True}, headers=h_admin).status_code == 409


def test_health_pubblico_senza_segreti(tmp_path: Path, monkeypatch) -> None:
    app = _setup_app(tmp_path, monkeypatch)
    client = TestClient(app)

    res = client.get("/health")
    assert res.status_code == 200
    raw = res.text
    assert "SUPER_SECRET_SERVICE_ROLE_DO_NOT_LEAK" not in raw
    assert "SUPER_SECRET_DB_PASS" not in raw
    assert "postgresql://" not in raw
    assert ADMIN_EMAIL not in raw


def test_storage_legacy_config_check_e_inventory_readonly(tmp_path: Path, monkeypatch) -> None:
    app = _setup_app(tmp_path, monkeypatch)
    client = TestClient(app)
    h_admin = _headers(ADMIN_ID, ADMIN_EMAIL)
    h_user = _headers(USER_ACT, "attivo@medulla.test")

    # Protezioni: anonimo 401, non-admin 403, query params arbitrari 400
    for ep in ("/admin/storage-legacy/config-check", "/admin/storage-legacy/inventory"):
        assert client.get(ep).status_code == 401
        assert client.get(ep, headers=h_user).status_code == 403
        assert client.get(f"{ep}?path=/etc/passwd", headers=h_admin).status_code == 400
        assert client.get(f"{ep}?cmd=ls", headers=h_admin).status_code == 400
        assert client.get(f"{ep}?token=abc", headers=h_admin).status_code == 400

    # Config-check: nessun segreto o DSN esposto, Cache-Control: private, no-store
    r_cfg = client.get("/admin/storage-legacy/config-check", headers=h_admin)
    assert r_cfg.status_code == 200
    assert "no-store" in r_cfg.headers.get("cache-control", "")
    assert "SUPER_SECRET_SERVICE_ROLE_DO_NOT_LEAK" not in r_cfg.text
    assert "SUPER_SECRET_DB_PASS" not in r_cfg.text
    cfg_json = r_cfg.json()
    assert cfg_json["service_role_configured"] is True
    assert cfg_json["database_url_configured"] is True
    assert cfg_json["read_only"] is True
    assert cfg_json["migration_executed"] is False

    # Inventario vuoto -> NOT_NEEDED
    r_empty = client.get("/admin/storage-legacy/inventory", headers=h_admin)
    assert r_empty.status_code == 200
    assert r_empty.json()["status"] == "NOT_NEEDED"
    assert r_empty.json()["counts"]["LOCAL_ONLY"] == 0
    assert r_empty.json()["read_only"] is True
    assert r_empty.json()["migration_executed"] is False

    # Fixture con 1 file LOCAL_ONLY: coerente con CLI e zero scritture su disco
    user_dir = tmp_path / "utenti" / USER_ACT
    user_dir.mkdir(parents=True, exist_ok=True)
    res_id = "a" * 32
    (user_dir / f"{res_id}.document.json").write_text('{"id":"' + res_id + '","name":"doc.pdf","kind":"pdf"}', encoding="utf-8")
    (user_dir / f"{res_id}.source").write_bytes(b"%PDF-1.4 content")

    def _snapshot(root: Path) -> dict[str, str]:
        return {
            p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.startswith("accounts.sqlite3")
        }

    before = _snapshot(tmp_path)
    cli_report = build_legacy_inventory(tmp_path, db_target=tmp_path)
    r_inv = client.get("/admin/storage-legacy/inventory", headers=h_admin)
    after = _snapshot(tmp_path)
    assert before == after  # rigorosamente read-only!
    assert r_inv.status_code == 200
    inv_json = r_inv.json()
    assert inv_json["status"] == "READY_FOR_BACKUP"
    assert inv_json["counts"] == cli_report["counts"]
    assert inv_json["local_only_total_bytes"] > 0

    # Anomalia (nome file imprevisto) -> ATTENTION_REQUIRED (mai falso PASS!)
    (user_dir / "file_strano.bin").write_bytes(b"123")
    r_anom = client.get("/admin/storage-legacy/inventory", headers=h_admin)
    assert r_anom.status_code == 200
    assert r_anom.json()["status"] == "ATTENTION_REQUIRED"
    assert r_anom.json()["anomalies_count"] >= 1

    # Doppia richiesta concorrente bloccata (409 INVENTORY_IN_PROGRESS)
    assert admin_storage_legacy._INVENTORY_LOCK.acquire(blocking=False)
    try:
        r_busy = client.get("/admin/storage-legacy/inventory", headers=h_admin)
        assert r_busy.status_code == 409
        assert r_busy.json()["detail"]["code"] == "INVENTORY_IN_PROGRESS"
    finally:
        admin_storage_legacy._INVENTORY_LOCK.release()

    # Modalità locale (AUTH_REQUIRED=false) vietata (403)
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    assert client.get("/admin/storage-legacy/config-check").status_code == 403
    assert client.get("/admin/storage-legacy/inventory").status_code == 403
