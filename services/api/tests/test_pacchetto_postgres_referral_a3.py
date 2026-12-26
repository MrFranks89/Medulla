"""Test A3: context manager PostgreSQL/MySQL, commit/rollback e rotte referral su PostgreSQL."""
from __future__ import annotations

import re
import sqlite3
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import applica_migrazioni, open_db
from formazione_api.account.db_mysql import MySQLConnectionAdapter
from formazione_api.account.db_postgres import PostgresConnectionAdapter
from formazione_api.account.referral_repo import applica_referral, ottieni_stato_referral, registra_accesso_recente
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.main import create_app

SEGRETO = "segreto_jwt_postgres_referral_32_bytes!"
SUPABASE_URL = "https://medulla-pg.supabase.co"
USER_1 = "aaaa1111-1111-4111-8111-111111111111"
USER_2 = "bbbb2222-2222-4222-8222-222222222222"


class FakeRawPostgresCursor:
    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._conn = sqlite_conn
        self._cur = sqlite_conn.cursor()

    def execute(self, sql: str, params=None):
        # Verifica esplicita che non passino mai costrutti SQLite non validi in PostgreSQL!
        assert "rowid" not in sql.lower(), f"SQL non compatibile PostgreSQL (rowid): {sql}"
        assert " is %s" not in sql.lower(), f"SQL non compatibile PostgreSQL (IS %s): {sql}"
        stripped = sql.strip().upper()
        if (
            stripped.startswith(("DO $$", "REVOKE ", "DROP POLICY", "CREATE POLICY"))
            or (
                "ALTER TABLE" in stripped
                and (
                    "ADD CONSTRAINT" in stripped
                    or "DROP CONSTRAINT" in stripped
                    or "ALTER COLUMN" in stripped
                    or "ROW LEVEL SECURITY" in stripped
                )
            )
        ):
            return
        adapted = sql.replace("%s", "?")
        adapted = re.sub(r"\bTIMESTAMPTZ\b", "TEXT", adapted, flags=re.IGNORECASE)
        adapted = re.sub(r"\bADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\b", "ADD COLUMN", adapted, flags=re.IGNORECASE)
        adapted = re.sub(r"\bINTEGER\s+GENERATED\s+ALWAYS\s+AS\s+IDENTITY\s+PRIMARY\s+KEY\b", "INTEGER PRIMARY KEY AUTOINCREMENT", adapted, flags=re.IGNORECASE)
        if params is None:
            self._cur.execute(adapted)
        else:
            self._cur.execute(adapted, tuple(str(p) if hasattr(p, "isoformat") else p for p in params))

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(r) for r in self._cur.fetchall()]

    @property
    def rowcount(self):
        return self._cur.rowcount


class FakeRawPostgresConn:
    def __init__(self, db_path: str):
        self._sqlite = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
        self._sqlite.row_factory = sqlite3.Row
        self.autocommit = True
        self.commits = 0
        self.rollbacks = 0
        self.begins = 0
        self.closed = False

    def cursor(self):
        return FakeRawPostgresCursor(self._sqlite)

    def begin(self):
        self.begins += 1
        if not self._sqlite.in_transaction:
            self._sqlite.execute("BEGIN")

    def commit(self):
        self.commits += 1
        if self._sqlite.in_transaction:
            self._sqlite.execute("COMMIT")

    def rollback(self):
        self.rollbacks += 1
        if self._sqlite.in_transaction:
            self._sqlite.execute("ROLLBACK")

    def close(self):
        self.closed = True
        self._sqlite.close()


def test_postgres_adapter_context_manager_commit_e_rollback(tmp_path):
    raw = FakeRawPostgresConn(str(tmp_path / "pg_fake.sqlite3"))
    adapter = PostgresConnectionAdapter(raw)
    adapter.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, val TEXT)")

    # Successo: commit automatico
    with adapter:
        adapter.execute("INSERT INTO demo (id, val) VALUES (?, ?)", (1, "ok"))
    assert raw.commits == 1
    assert raw.rollbacks == 0
    assert adapter.in_transaction is False
    assert adapter.execute("SELECT val FROM demo WHERE id = ?", (1,)).fetchone()["val"] == "ok"

    # Eccezione: rollback automatico
    with pytest.raises(ValueError):
        with adapter:
            adapter.execute("INSERT INTO demo (id, val) VALUES (?, ?)", (2, "annullato"))
            raise ValueError("errore simulato")
    assert raw.rollbacks == 1
    assert adapter.in_transaction is False
    assert adapter.execute("SELECT val FROM demo WHERE id = ?", (2,)).fetchone() is None

    adapter.close()
    assert raw.closed is True


def test_mysql_adapter_context_manager_commit_e_rollback():
    class FakeMySQLRaw:
        def __init__(self):
            self.commits = 0
            self.rollbacks = 0
            self.ac = True

        def autocommit(self, val):
            self.ac = val

        def begin(self):
            pass

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            pass

    raw = FakeMySQLRaw()
    adapter = MySQLConnectionAdapter(raw)
    with adapter:
        assert adapter.in_transaction is True
    assert raw.commits == 1 and adapter.in_transaction is False

    with pytest.raises(RuntimeError):
        with adapter:
            raise RuntimeError("boom")
    assert raw.rollbacks == 1 and adapter.in_transaction is False


def test_referral_me_e_redeem_su_postgres_adapter_senza_errori_asgi(tmp_path, monkeypatch):
    pg_file = str(tmp_path / "pg_referral.sqlite3")
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO)
    monkeypatch.setenv("DB_BACKEND", "postgres")
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(tmp_path))

    def _open_fake_pg(*args, **kwargs):
        return PostgresConnectionAdapter(FakeRawPostgresConn(pg_file))

    monkeypatch.setattr("formazione_api.account.db.open_postgres_db", _open_fake_pg)
    monkeypatch.setattr("formazione_api.account.db_postgres.verifica_connessione_postgres", lambda: None)

    init_conn = _open_fake_pg()
    applica_migrazioni(init_conn)
    init_conn.close()

    app = create_app(str(tmp_path))
    client = TestClient(app)

    t1 = jwt.encode(
        {
            "sub": USER_1,
            "email": "invitante@medulla.test",
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        SEGRETO,
        algorithm="HS256",
    )
    t2 = jwt.encode(
        {
            "sub": USER_2,
            "email": "invitato@medulla.test",
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        SEGRETO,
        algorithm="HS256",
    )

    # Apertura Invita Amici su PostgreSQL: nessun TypeError / errore ASGI
    r1 = client.get("/referral/me", headers={"Authorization": f"Bearer {t1}", "X-Device-Id": "dev-1"})
    assert r1.status_code == 200, r1.text
    codice = r1.json()["codice"]
    assert codice.startswith("REF-")

    # Secondo accesso con device/ip nulli e valorizzati: verifica query compatibile Postgres
    r1b = client.get("/referral/me", headers={"Authorization": f"Bearer {t1}"})
    assert r1b.status_code == 200

    # Riscatto codice da secondo utente
    r2 = client.post(
        "/referral/redeem",
        json={"codice": codice},
        headers={"Authorization": f"Bearer {t2}", "X-Device-Id": "dev-2"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["accreditato"] is True

    # Contatori aggiornati correttamente per l'invitante
    r1_after = client.get("/referral/me", headers={"Authorization": f"Bearer {t1}"})
    assert r1_after.status_code == 200
    assert r1_after.json()["registrazioni_accreditate"] == 1
    assert r1_after.json()["corsi_extra_guadagnati"] == 1
