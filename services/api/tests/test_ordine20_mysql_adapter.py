"""Test Ordine n. 20 Blocco A: DB_BACKEND, pool MySQL con mock, 001_init.sql, GET/DELETE /account/me su entrambi i backend."""
from __future__ import annotations

import logging
import re
import sqlite3
import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account import db_mysql, mysql_pool
from formazione_api.account.db import get_db_backend
from formazione_api.account.mysql_pool import MySQLConfig, MySQLConnectionPool, read_mysql_config
from formazione_api.main import create_app

SEGRETO_TEST = "segreto_jwt_ordine20_test_1234567890"
SUPABASE_URL_TEST = "https://progetto-test.supabase.co"
UUID_O20 = "33333333-4444-4555-8666-777777777777"


def _crea_jwt(user_id: str = UUID_O20, email: str = "utente20@example.com") -> str:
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


class _MockPyMySQLCursor:
    """Cursore DictCursor simulato sopra sqlite3 in memoria (traduce DDL/DML MySQL → SQLite)."""

    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._conn = sqlite_conn
        self._cur = sqlite_conn.cursor()
        self.rowcount = 0

    @staticmethod
    def _adapt_sql(sql: str) -> str:
        q = sql.replace("%s", "?")
        q = re.sub(r"\bINSERT\s+IGNORE\s+INTO\b", "INSERT OR IGNORE INTO", q, flags=re.IGNORECASE)
        q = re.sub(r"\bENGINE\s*=\s*InnoDB[^;]*", "", q, flags=re.IGNORECASE)
        q = re.sub(r"\bAUTO_INCREMENT\b", "AUTOINCREMENT", q, flags=re.IGNORECASE)
        q = re.sub(r"\bINT\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "INTEGER PRIMARY KEY AUTOINCREMENT", q, flags=re.IGNORECASE)
        q = re.sub(r"\bUNIQUE\s+KEY\s+\w+\s*\(([^)]+)\)", r"UNIQUE (\1)", q, flags=re.IGNORECASE)
        q = re.sub(r",\s*INDEX\s+\w+\s*\([^)]+\)", "", q, flags=re.IGNORECASE)
        return q

    def execute(self, sql: str, params=None):
        stripped = sql.strip().upper()
        if stripped.startswith("ALTER TABLE") and ("MODIFY COLUMN" in stripped or "DROP CHECK" in stripped):
            self.rowcount = 0
            return
        if stripped.startswith("ALTER TABLE") and "ADD CONSTRAINT CHK_MEDULLA_EMAIL_OUTBOX_TIPO_DEST" in stripped:
            # Simula l'aggiornamento CHECK su SQLite ricostruendo medulla_email_outbox con 'invitee'
            ddl_row = self._conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='medulla_email_outbox'"
            ).fetchone()
            if ddl_row and "'invitee'" not in ddl_row[0]:
                new_ddl = ddl_row[0].replace(
                    "('admin', 'buyer', 'voucher_owner')",
                    "('admin', 'buyer', 'voucher_owner', 'invitee')",
                ).replace("medulla_email_outbox", "medulla_email_outbox__v12", 1)
                self._conn.execute(new_ddl)
                self._conn.execute("INSERT INTO medulla_email_outbox__v12 SELECT * FROM medulla_email_outbox")
                self._conn.execute("DROP TABLE medulla_email_outbox")
                self._conn.execute("ALTER TABLE medulla_email_outbox__v12 RENAME TO medulla_email_outbox")
            self.rowcount = 0
            return
        adapted = self._adapt_sql(sql)
        if params is None:
            self._cur.execute(adapted)
        else:
            self._cur.execute(adapted, tuple(params))
        self.rowcount = self._cur.rowcount

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(r) for r in self._cur.fetchall()]


class _MockPyMySQLConnection:
    """Simula una connessione PyMySQL (DictCursor, autocommit, begin/commit/rollback, ping)."""

    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._sqlite = sqlite_conn
        self.closed = False
        self.ping_count = 0

    def cursor(self):
        return _MockPyMySQLCursor(self._sqlite)

    def autocommit(self, enabled: bool):
        pass

    def begin(self):
        if not self._sqlite.in_transaction:
            self._sqlite.execute("BEGIN")

    def commit(self):
        if self._sqlite.in_transaction:
            self._sqlite.execute("COMMIT")

    def rollback(self):
        if self._sqlite.in_transaction:
            self._sqlite.execute("ROLLBACK")

    def ping(self, reconnect: bool = True):
        self.ping_count += 1
        if self.closed:
            raise RuntimeError("Connection closed")

    def close(self):
        self.closed = True


def test_db_backend_env_selezione_e_fallback(monkeypatch):
    monkeypatch.delenv("DB_BACKEND", raising=False)
    monkeypatch.delenv("DB_ENGINE", raising=False)
    assert get_db_backend() == "sqlite"

    monkeypatch.setenv("DB_BACKEND", "mysql")
    assert get_db_backend() == "mysql"

    monkeypatch.setenv("DB_BACKEND", "sqlite")
    monkeypatch.setenv("DB_ENGINE", "mysql")
    # DB_BACKEND ha precedenza su DB_ENGINE
    assert get_db_backend() == "sqlite"

    monkeypatch.delenv("DB_BACKEND", raising=False)
    assert get_db_backend() == "mysql"

    monkeypatch.setenv("DB_BACKEND", "oracle")
    with pytest.raises(RuntimeError, match="DB_BACKEND non valido"):
        get_db_backend()


def test_read_mysql_config_supporta_mysql_db_e_pool_size(monkeypatch):
    monkeypatch.setenv("MYSQL_HOST", "db.aruba.internal")
    monkeypatch.setenv("MYSQL_PORT", "3307")
    monkeypatch.setenv("MYSQL_DB", "aruba_medulla")
    monkeypatch.setenv("MYSQL_DATABASE", "fallback_ignored")
    monkeypatch.setenv("MYSQL_USER", "usr_medulla")
    monkeypatch.setenv("MYSQL_PASSWORD", "pwd_env_only")
    monkeypatch.setenv("MYSQL_POOL_SIZE", "8")

    cfg = read_mysql_config()
    assert cfg == MySQLConfig(
        host="db.aruba.internal",
        port=3307,
        database="aruba_medulla",
        user="usr_medulla",
        password="pwd_env_only",
        pool_size=8,
    )


def test_migrazione_ddl_mysql_001_init_sql_esiste_ed_e_completa():
    ddl_path = Path(__file__).resolve().parents[1] / "migrations" / "mysql" / "001_init.sql"
    assert ddl_path.exists(), f"File DDL mancante: {ddl_path}"
    sql = ddl_path.read_text(encoding="utf-8")

    tabelle_attese = [
        "medulla_schema_version",
        "medulla_utenti",
        "medulla_corsi_utente",
        "medulla_rigenerazioni_corsi",
        "medulla_utenti_eliminati",
        "medulla_referral_accrediti",
        "medulla_referral_log",
        "medulla_email_viste",
        "medulla_accessi_recenti",
        "medulla_duelli",
        "medulla_duelli_giocate",
    ]
    for tbl in tabelle_attese:
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql
    assert "PRIMARY KEY (user_id, course_id)" in sql
    assert "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4" in sql
    assert "CREATE TABLE IF NOT EXISTS M_Anag" not in sql
    assert "CREATE TABLE IF NOT EXISTS M_corsi" not in sql


def test_mysql_connection_pool_riusa_connessioni_e_scarta_rotte():
    created: list[_MockPyMySQLConnection] = []

    def factory(_cfg: MySQLConfig):
        raw_sq = sqlite3.connect(":memory:", isolation_level=None)
        raw_sq.row_factory = sqlite3.Row
        conn = _MockPyMySQLConnection(raw_sq)
        created.append(conn)
        return conn

    cfg = MySQLConfig("127.0.0.1", 3306, "medulla", "medulla", "secret", pool_size=2)
    pool = MySQLConnectionPool(cfg, connector=factory)

    c1 = pool.acquire()
    pool.release(c1)
    c2 = pool.acquire()
    # Ha riusato la connessione dal pool chiamando ping
    assert c2 is c1
    assert c1.ping_count == 1
    assert len(created) == 1

    # Connessione marcata rotta viene chiusa e non rimessa nel pool
    pool.release(c2, broken=True)
    assert c2.closed is True

    c3 = pool.acquire()
    assert c3 is not c1
    assert len(created) == 2
    pool.release(c3)
    pool.close_all()
    assert c3.closed is True


@pytest.mark.parametrize("backend", ["sqlite", "mysql"])
def test_get_e_delete_account_me_funzionano_su_entrambi_i_backend(
    backend: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """Gate Blocco A: GET /account/me e DELETE /account/me su sqlite e su mysql (pool mockato)."""
    dati = tmp_path / f"dati_{backend}"
    dati.mkdir()

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL_TEST)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO_TEST)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    monkeypatch.setenv("DB_BACKEND", backend)
    monkeypatch.delenv("DB_ENGINE", raising=False)

    shared_sqlite = None
    if backend == "mysql":
        monkeypatch.setenv("MYSQL_HOST", "127.0.0.1")
        monkeypatch.setenv("MYSQL_PORT", "3306")
        monkeypatch.setenv("MYSQL_DB", "medulla_mock")
        monkeypatch.setenv("MYSQL_USER", "medulla")
        monkeypatch.setenv("MYSQL_PASSWORD", "test_only_password")
        mysql_pool.reset_mysql_pools()

        shared_sqlite = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        shared_sqlite.row_factory = sqlite3.Row

        def _mock_connector(_cfg: MySQLConfig):
            return _MockPyMySQLConnection(shared_sqlite)

        mock_pool = MySQLConnectionPool(read_mysql_config(), connector=_mock_connector)
        monkeypatch.setattr(db_mysql, "get_mysql_pool", lambda config=None, connector=None: mock_pool)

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
            "X-Device-Id": f"dev-{backend}",
        }

        # 1. GET /account/me crea/legge il profilo utente
        res_me = client.get("/account/me", headers=headers)
        assert res_me.status_code == 200, res_me.text
        body = res_me.json()
        assert body["user_id"] == UUID_O20
        assert body["email"] == "utente20@example.com"
        assert body["auth_required"] is True

        # Crea una cartella file utente su disco per verificare che DELETE la rimuova
        user_dir = dati / "utenti" / UUID_O20
        user_dir.mkdir(parents=True, exist_ok=True)
        (user_dir / "sample.draft.json").write_text('{"id":"sample"}', encoding="utf-8")

        if backend == "mysql" and shared_sqlite is not None:
            # Verifica comportamentale vincolo unico pending (invitante_user_id, pending_email_key)
            shared_sqlite.execute(
                "INSERT INTO medulla_inviti (invito_id, invitante_user_id, email_invitata_norm, "
                "codice_referral, token_hash, canale, stato, email_stato, email_dedup_key, creato_il, scade_il) "
                "VALUES ('inv-m1', ?, 'dup@example.com', 'REF-M1', 'tok-m1', 'email', 'pending', 'sent', "
                "'invite:inv-m1', '2026-12-26 10:00:00', '2027-01-25 10:00:00')",
                (UUID_O20,),
            )
            with pytest.raises(sqlite3.IntegrityError):
                shared_sqlite.execute(
                    "INSERT INTO medulla_inviti (invito_id, invitante_user_id, email_invitata_norm, "
                    "codice_referral, token_hash, canale, stato, email_stato, email_dedup_key, creato_il, scade_il) "
                    "VALUES ('inv-m2', ?, 'dup@example.com', 'REF-M1', 'tok-m2', 'email', 'pending', 'pending', "
                    "'invite:inv-m2', '2026-12-26 10:01:00', '2027-01-25 10:01:00')",
                    (UUID_O20,),
                )
            shared_sqlite.execute(
                "INSERT INTO medulla_email_outbox (dedup_key, transaction_id, tipo_destinatario, "
                "destinatario_email, oggetto, corpo_testo, stato, tentativi, max_tentativi, creato_il) "
                "VALUES ('invite:inv-m1', 'inv-m1', 'invitee', 'dup@example.com', 'Invito', 'Corpo', "
                "'sent', 1, 5, '2026-12-26 10:00:00')"
            )

        # 2. DELETE /account/me rimuove dati DB, cartella su disco ed elimina anche su Supabase Auth (2.5)
        res_del = client.delete("/account/me", headers=headers)
        assert res_del.status_code == 204, res_del.text
        assert not user_dir.exists()
        assert deleted_auth == [UUID_O20]
        if backend == "mysql" and shared_sqlite is not None:
            assert shared_sqlite.execute(
                "SELECT COUNT(*) FROM medulla_inviti WHERE invitante_user_id = ? OR invitato_user_id = ?",
                (UUID_O20, UUID_O20),
            ).fetchone()[0] == 0
            assert shared_sqlite.execute(
                "SELECT COUNT(*) FROM medulla_email_outbox WHERE tipo_destinatario = 'invitee'"
            ).fetchone()[0] == 0

        # 3. Accesso successivo con lo stesso JWT viene rifiutato (401 ACCOUNT_DELETED)
        res_after = client.get("/account/me", headers=headers)
        assert res_after.status_code == 401
        assert res_after.json()["detail"]["code"] == "ACCOUNT_DELETED"
    finally:
        mysql_pool.reset_mysql_pools()
        if shared_sqlite is not None:
            shared_sqlite.close()
