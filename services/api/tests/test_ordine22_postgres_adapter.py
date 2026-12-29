"""Test Ordine n. 22: DB_BACKEND=postgres, config env/DATABASE_URL, DDL 001_init.sql, pool mockato, GET/DELETE /account/me."""
from __future__ import annotations

import logging
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account import db_postgres, postgres_pool
from formazione_api.account.config import valida_config_avvio
from formazione_api.account.db import get_db_backend
from formazione_api.account.db_postgres import (
    format_postgres_datetime,
    translate_sql_for_postgres,
)
from formazione_api.account.postgres_pool import (
    PostgresConfig,
    PostgresConnectionPool,
    read_postgres_config,
)
from formazione_api.account.repo_utenti import _parse_utc_datetime
from formazione_api.main import create_app

SEGRETO_TEST = "segreto_jwt_ordine22_test_1234567890"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
UUID_O22 = "44444444-5555-4666-8777-888888888888"

_DT_COLUMNS = {
    "creato_il", "aggiornato_il", "ultimo_accesso_il", "eliminato_il",
    "visto_il", "applicato_il", "scade_il", "iniziata_il", "consegnata_il",
}


def _crea_jwt(user_id: str = UUID_O22, email: str = "utente22@example.com") -> str:
    now = int(time.time())
    payload = {
        "sub": user_id, "email": email, "role": "authenticated",
        "aud": "authenticated", "iss": f"{SUPABASE_URL_TEST}/auth/v1",
        "iat": now, "exp": now + 3600, "is_anonymous": False,
    }
    return jwt.encode(payload, SEGRETO_TEST, algorithm="HS256")


class _MockPsycopgCursor:
    """Simula un cursore dict_row psycopg v3 su sqlite3 in memoria (ritorna datetime aware)."""

    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._cur = sqlite_conn.cursor()
        self.rowcount = 0

    @staticmethod
    def _adapt_sql(sql: str) -> str:
        q = sql.replace("%s", "?")
        q = re.sub(
            r"\bINTEGER\s+GENERATED\s+ALWAYS\s+AS\s+IDENTITY\s+PRIMARY\s+KEY\b",
            "INTEGER PRIMARY KEY AUTOINCREMENT", q, flags=re.IGNORECASE,
        )
        q = re.sub(r"\bADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\b", "ADD COLUMN", q, flags=re.IGNORECASE)
        return re.sub(r"\bTIMESTAMPTZ\b", "TEXT", q, flags=re.IGNORECASE)

    @staticmethod
    def _bind_param(val):
        if isinstance(val, datetime):
            return val.astimezone(timezone.utc).isoformat()
        return val

    @staticmethod
    def _hydrate_row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        # Simula psycopg v3 che restituisce datetime aware per colonne TIMESTAMPTZ
        for col in _DT_COLUMNS:
            val = out.get(col)
            if isinstance(val, str) and val:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
                out[col] = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return out

    def execute(self, sql: str, params=None):
        up = sql.strip().upper()
        if up.startswith(("DO $$", "REVOKE ", "DROP POLICY", "CREATE POLICY")) or (
            "ALTER TABLE" in up and any(k in up for k in ("ADD CONSTRAINT", "DROP CONSTRAINT", "ALTER COLUMN", "ROW LEVEL SECURITY"))
        ):
            self.rowcount = 0
            return
        adapted = self._adapt_sql(sql)
        if params is None:
            self._cur.execute(adapted)
        else:
            self._cur.execute(adapted, tuple(self._bind_param(p) for p in params))
        self.rowcount = self._cur.rowcount

    def fetchone(self):
        return self._hydrate_row(self._cur.fetchone())

    def fetchall(self):
        return [self._hydrate_row(r) for r in self._cur.fetchall()]

    def close(self):
        self._cur.close()


class _MockPsycopgConnection:
    """Simula una connessione psycopg v3 (autocommit property, cursor dict_row, commit/rollback)."""

    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._sqlite = sqlite_conn
        self.closed = False
        self.autocommit = True
        self.select1_pings = 0

    def cursor(self):
        outer = self
        base = _MockPsycopgCursor(self._sqlite)

        class _TrackingCursor(_MockPsycopgCursor):
            def execute(self, sql: str, params=None):
                if sql.strip().upper() == "SELECT 1":
                    outer.select1_pings += 1
                super().execute(sql, params)

        base._cur.close()
        return _TrackingCursor(self._sqlite)

    def commit(self):
        if self._sqlite.in_transaction:
            self._sqlite.execute("COMMIT")

    def rollback(self):
        if self._sqlite.in_transaction:
            self._sqlite.execute("ROLLBACK")

    def close(self):
        self.closed = True


def test_db_backend_env_selezione_postgres_e_invarianza_mysql_sqlite(monkeypatch):
    monkeypatch.delenv("DB_BACKEND", raising=False)
    monkeypatch.delenv("DB_ENGINE", raising=False)
    assert get_db_backend() == "sqlite"

    monkeypatch.setenv("DB_BACKEND", "postgres")
    assert get_db_backend() == "postgres"

    monkeypatch.setenv("DB_BACKEND", "mysql")
    assert get_db_backend() == "mysql"

    monkeypatch.delenv("DB_BACKEND", raising=False)
    monkeypatch.setenv("DB_ENGINE", "postgres")
    assert get_db_backend() == "postgres"

    monkeypatch.setenv("DB_BACKEND", "oracle")
    with pytest.raises(RuntimeError, match="DB_BACKEND non valido"):
        get_db_backend()


def test_read_postgres_config_da_database_url_supabase(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://postgres.ngzhvxopnoodsfivrbct:P%40ss%21Word@aws-0-eu-central-1.pooler.supabase.com:6543/postgres",
    )
    monkeypatch.setenv("POSTGRES_POOL_SIZE", "7")
    monkeypatch.delenv("POSTGRES_SSLMODE", raising=False)

    cfg = read_postgres_config()
    assert cfg == PostgresConfig(
        host="aws-0-eu-central-1.pooler.supabase.com",
        port=6543,
        database="postgres",
        user="postgres.ngzhvxopnoodsfivrbct",
        password="P@ss!Word",
        sslmode="require",
        pool_size=7,
    )

    monkeypatch.setenv(
        "DATABASE_URL",
        "postgres://usr:pwd@db.example.com:5432/medulla_pg?sslmode=verify-full",
    )
    cfg2 = read_postgres_config()
    assert cfg2.sslmode == "verify-full"
    assert cfg2.database == "medulla_pg"
    assert cfg2.port == 5432


def test_read_postgres_config_da_variabili_postgres(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_HOST", "db.supabase.co")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "postgres")
    monkeypatch.setenv("POSTGRES_USER", "postgres")
    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd_env_pg")
    monkeypatch.setenv("POSTGRES_POOL_SIZE", "4")
    monkeypatch.delenv("POSTGRES_SSLMODE", raising=False)

    cfg = read_postgres_config()
    assert cfg == PostgresConfig(
        host="db.supabase.co",
        port=5432,
        database="postgres",
        user="postgres",
        password="pwd_env_pg",
        sslmode="require",
        pool_size=4,
    )


def test_valida_config_avvio_postgres_non_espone_password(monkeypatch):
    segreto = "SUPER_SECRET_PG_PASS_999"
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("DB_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", f"postgresql://postgres.ref:{segreto}@127.0.0.1:1/postgres")
    postgres_pool.reset_postgres_pools()

    with pytest.raises(RuntimeError) as exc_info:
        valida_config_avvio()

    msg = str(exc_info.value)
    assert segreto not in msg
    assert "127.0.0.1" in msg
    assert "sslmode=require" in msg
    postgres_pool.reset_postgres_pools()


def test_translate_sql_for_postgres_dialetto_e_upsert():
    q_ign = translate_sql_for_postgres(
        "INSERT OR IGNORE INTO email_viste (email_norm_hash, primo_user_id, creato_il) VALUES (?, ?, ?)"
    )
    assert "INSERT INTO medulla_email_viste" in q_ign
    assert q_ign.endswith("ON CONFLICT DO NOTHING")
    assert "%s, %s, %s" in q_ign

    q_rep = translate_sql_for_postgres(
        "INSERT OR REPLACE INTO utenti_eliminati (user_id, eliminato_il) VALUES (?, ?)"
    )
    assert "INSERT INTO medulla_utenti_eliminati" in q_rep
    assert "ON CONFLICT (user_id) DO UPDATE SET eliminato_il = EXCLUDED.eliminato_il" in q_rep

    q_corsi = translate_sql_for_postgres(
        "INSERT OR REPLACE INTO corsi_utente (extraction_id, user_id, stato, creato_il, aggiornato_il) VALUES (?, ?, 'attivo', ?, ?)"
    )
    assert "medulla_corsi_utente (course_id, user_id, stato, creato_il, aggiornato_il)" in q_corsi
    assert "ON CONFLICT (user_id, course_id) DO UPDATE SET" in q_corsi

    q_bt = translate_sql_for_postgres("SELECT `user_id` FROM utenti WHERE user_id = ?")
    assert '"user_id"' in q_bt and "`" not in q_bt


def test_parse_utc_datetime_con_datetime_aware_postgres_e_naive():
    dt_plus2 = datetime(2026, 12, 14, 18, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    parsed_aware = _parse_utc_datetime(dt_plus2)
    assert parsed_aware.tzinfo == timezone.utc
    assert parsed_aware.hour == 16

    dt_naive = datetime(2026, 12, 14, 16, 0, 0)
    parsed_naive = _parse_utc_datetime(dt_naive)
    assert parsed_naive.tzinfo == timezone.utc
    assert parsed_naive.hour == 16

    formatted = format_postgres_datetime("2026-12-14T16:00:00Z")
    assert isinstance(formatted, datetime)
    assert formatted.tzinfo == timezone.utc


def test_migrazione_ddl_postgres_001_init_sql_esiste_ed_e_completa():
    ddl_path = Path(__file__).resolve().parents[1] / "migrations" / "postgres" / "001_init.sql"
    assert ddl_path.exists(), f"File DDL mancante: {ddl_path}"
    sql = ddl_path.read_text(encoding="utf-8")

    tabelle_attese = [
        "medulla_schema_version", "medulla_utenti", "medulla_corsi_utente",
        "medulla_rigenerazioni_corsi", "medulla_utenti_eliminati",
        "medulla_referral_accrediti", "medulla_referral_log",
        "medulla_email_viste", "medulla_accessi_recenti",
        "medulla_duelli", "medulla_duelli_giocate",
    ]
    for tbl in tabelle_attese:
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql
    assert "PRIMARY KEY (user_id, course_id)" in sql
    assert "tipo VARCHAR(16) NOT NULL DEFAULT 'corso'" in sql
    assert "GENERATED ALWAYS AS IDENTITY" in sql
    assert "TIMESTAMPTZ" in sql
    assert "ON CONFLICT (version) DO NOTHING" in sql
    assert "ENGINE=InnoDB" not in sql
    assert "CREATE TABLE IF NOT EXISTS M_Anag" not in sql


def test_postgres_connection_pool_riusa_connessioni_e_scarta_rotte():
    created: list[_MockPsycopgConnection] = []

    def factory(_cfg: PostgresConfig):
        raw_sq = sqlite3.connect(":memory:", isolation_level=None)
        raw_sq.row_factory = sqlite3.Row
        conn = _MockPsycopgConnection(raw_sq)
        created.append(conn)
        return conn

    cfg = PostgresConfig("db.supabase.co", 6543, "postgres", "postgres", "secret", "require", pool_size=2)
    pool = PostgresConnectionPool(cfg, connector=factory)

    c1 = pool.acquire()
    pool.release(c1)
    c2 = pool.acquire()
    assert c2 is c1
    assert c1.select1_pings == 1
    assert len(created) == 1

    pool.release(c2, broken=True)
    assert c2.closed is True

    c3 = pool.acquire()
    assert c3 is not c1
    assert len(created) == 2
    pool.release(c3)
    pool.close_all()
    assert c3.closed is True


def test_get_e_delete_account_me_su_postgres_mockato(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """Flusso completo GET /account/me + DELETE /account/me su DB_BACKEND=postgres mockato."""
    dati = tmp_path / "dati_postgres"
    dati.mkdir()

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL_TEST)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO_TEST)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    monkeypatch.setenv("DB_BACKEND", "postgres")
    monkeypatch.delenv("DB_ENGINE", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://postgres.testref:mock_pwd@aws-0-eu-central-1.pooler.supabase.com:6543/postgres",
    )
    postgres_pool.reset_postgres_pools()

    shared_sqlite = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    shared_sqlite.row_factory = sqlite3.Row

    def _mock_connector(_cfg: PostgresConfig):
        return _MockPsycopgConnection(shared_sqlite)

    mock_pool = PostgresConnectionPool(read_postgres_config(), connector=_mock_connector)
    monkeypatch.setattr(db_postgres, "get_postgres_pool", lambda config=None, connector=None: mock_pool)

    try:
        deleted_auth: list[str] = []

        class _FakeAuth:
            def delete_user(self, user_id: str) -> None:
                deleted_auth.append(user_id)

        app = create_app(str(dati))
        app.state.supabase_auth_admin = _FakeAuth()
        client = TestClient(app)
        headers = {
            "Authorization": f"Bearer {_crea_jwt()}",
            "X-Device-Id": "dev-postgres",
        }

        # 1. GET /account/me crea e legge profilo (con datetime aware restituiti dal cursore mockato)
        res_me = client.get("/account/me", headers=headers)
        assert res_me.status_code == 200, res_me.text
        body = res_me.json()
        assert body["user_id"] == UUID_O22
        assert body["email"] == "utente22@example.com"
        assert body["auth_required"] is True

        # Verifica che la seconda GET (aggiornamento/lettura con datetime aware) funzioni senza TypeError
        res_me_2 = client.get("/account/me", headers=headers)
        assert res_me_2.status_code == 200, res_me_2.text

        # Cartella file utente su disco
        user_dir = dati / "utenti" / UUID_O22
        user_dir.mkdir(parents=True, exist_ok=True)
        (user_dir / "sample.draft.json").write_text('{"id":"sample"}', encoding="utf-8")

        # 2. DELETE /account/me rimuove dati DB, cartella su disco ed elimina anche su Supabase Auth (2.5)
        res_del = client.delete("/account/me", headers=headers)
        assert res_del.status_code == 204, res_del.text
        assert not user_dir.exists()
        assert deleted_auth == [UUID_O22]

        # 3. Accesso successivo con lo stesso JWT viene rifiutato (401 ACCOUNT_DELETED)
        res_after = client.get("/account/me", headers=headers)
        assert res_after.status_code == 401
        assert res_after.json()["detail"]["code"] == "ACCOUNT_DELETED"
    finally:
        postgres_pool.reset_postgres_pools()
        shared_sqlite.close()
