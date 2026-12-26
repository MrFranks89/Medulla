"""Implementazione PostgreSQL (psycopg v3) per lo strato dati Medulla con prefisso medulla_."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from .db_mysql import TABLE_MAP, _replace_placeholders, to_iso_string
from .migrazioni_006 import TABLE_PK_MAP_006
from .migrazioni_007 import TABLE_PK_MAP_007
from .migrazioni_008 import TABLE_PK_MAP_008
from .migrazioni_009 import TABLE_PK_MAP_009
from .migrazioni_012 import TABLE_PK_MAP_012
from .migrazioni_013 import TABLE_PK_MAP_013
from .postgres_pool import (
    PostgresConfig,
    PostgresConnectionPool,
    get_postgres_pool,
    read_postgres_config,
    reset_postgres_pools,
)

__all__ = [
    "PostgresConfig",
    "PostgresConnectionAdapter",
    "PostgresConnectionPool",
    "PostgresCursorAdapter",
    "applica_migrazioni_postgres",
    "format_postgres_datetime",
    "get_postgres_pool",
    "open_postgres_db",
    "read_postgres_config",
    "reset_postgres_pools",
    "translate_sql_for_postgres",
    "verifica_connessione_postgres",
]

_TABLE_PATTERN = re.compile(
    r"\b(" + "|".join(sorted(TABLE_MAP.keys(), key=len, reverse=True)) + r")\b"
)
_ISO_DT_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$"
)
_INSERT_OR_REPLACE_RE = re.compile(
    r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]+)\)\s*(VALUES\s*.+?)\s*;?\s*$",
    flags=re.IGNORECASE | re.DOTALL,
)
_TABLE_PK_MAP: dict[str, tuple[str, ...]] = {
    "medulla_schema_version": ("version",),
    "medulla_utenti": ("user_id",),
    "medulla_corsi_utente": ("user_id", "course_id"),
    "medulla_rigenerazioni_corsi": ("user_id", "extraction_id"),
    "medulla_utenti_eliminati": ("user_id",),
    "medulla_referral_accrediti": ("invitato_user_id",),
    "medulla_email_viste": ("email_norm_hash",),
    "medulla_duelli": ("duello_id",),
    "medulla_duelli_giocate": ("duello_id", "user_id"),
    **TABLE_PK_MAP_006,
    **TABLE_PK_MAP_007,
    **TABLE_PK_MAP_008,
    **TABLE_PK_MAP_009,
    **TABLE_PK_MAP_012,
    **TABLE_PK_MAP_013,
}


def format_postgres_datetime(value: Any) -> Any:
    """Normalizza stringhe ISO-8601 o datetime in datetime aware UTC per TIMESTAMPTZ."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if isinstance(value, str) and _ISO_DT_PATTERN.match(value):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return value


def _replace_backticks(sql: str) -> str:
    """Sostituisce i backtick MySQL con doppi apici PostgreSQL fuori dalle stringhe SQL."""
    out: list[str] = []
    in_quote = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < len(sql) and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "`" and not in_quote:
            out.append('"')
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def translate_sql_for_postgres(sql: str) -> str:
    """Traduce query SQLite standard in SQL compatibile PostgreSQL con prefisso medulla_."""
    q = _replace_backticks(_replace_placeholders(sql))
    q = _TABLE_PATTERN.sub(lambda m: TABLE_MAP[m.group(1)], q)

    if "medulla_corsi_utente" in q:
        q = re.sub(r"\bcu\.extraction_id\b", "cu.course_id", q)
        if "medulla_rigenerazioni_corsi" not in q and "medulla_duelli" not in q:
            q = re.sub(r"\bextraction_id\b", "course_id", q)

    if re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", q, flags=re.IGNORECASE):
        q = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", q, flags=re.IGNORECASE)
        q = q.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    else:
        m_rep = _INSERT_OR_REPLACE_RE.match(q)
        if m_rep:
            tbl, cols_raw, values_part = m_rep.group(1), m_rep.group(2), m_rep.group(3)
            cols = [c.strip().strip('"') for c in cols_raw.split(",") if c.strip()]
            pk_cols = _TABLE_PK_MAP.get(tbl, (cols[0],))
            update_cols = [c for c in cols if c not in pk_cols]
            conflict_target = ", ".join(pk_cols)
            if update_cols:
                updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)
                q = f"INSERT INTO {tbl} ({cols_raw}) {values_part} ON CONFLICT ({conflict_target}) DO UPDATE SET {updates}"
            else:
                q = f"INSERT INTO {tbl} ({cols_raw}) {values_part} ON CONFLICT ({conflict_target}) DO NOTHING"

    q = re.sub(r"\b(?:AUTO_INCREMENT|AUTOINCREMENT)\b", "GENERATED ALWAYS AS IDENTITY", q, flags=re.IGNORECASE)
    q = re.sub(r"\bDATETIME\b", "TIMESTAMPTZ", q, flags=re.IGNORECASE)
    return q


class PostgresCursorAdapter:
    """Adapter sottile sopra un cursore dict_row di psycopg v3."""

    def __init__(self, cursor: Any):
        self._cursor = cursor

    @staticmethod
    def _normalize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        normalized = {k: to_iso_string(v) for k, v in row.items()}
        if "course_id" in normalized and "extraction_id" not in normalized:
            normalized["extraction_id"] = normalized["course_id"]
        return normalized

    def fetchone(self) -> dict[str, Any] | None:
        return self._normalize_row(self._cursor.fetchone())

    def fetchall(self) -> list[dict[str, Any]]:
        return [self._normalize_row(r) for r in self._cursor.fetchall() if r is not None]

    @property
    def rowcount(self) -> int:
        return int(getattr(self._cursor, "rowcount", 0))


class PostgresConnectionAdapter:
    """Connessione PostgreSQL (con pool) compatibile con sqlite3.Connection nei repository."""

    engine = "postgres"

    def __init__(self, raw_conn: Any, pool: PostgresConnectionPool | None = None):
        self._conn = raw_conn
        self._pool = pool
        self._broken = False
        self._closed = False
        self.in_transaction = False
        self._ctx_depth = 0

    def __enter__(self) -> PostgresConnectionAdapter:
        if not self.in_transaction:
            self.begin_transaction()
        self._ctx_depth += 1
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._ctx_depth = max(0, self._ctx_depth - 1)
        if self._ctx_depth > 0 or not self.in_transaction:
            return
        if exc_type is None:
            self.commit()
        else:
            self.rollback()

    def _set_autocommit(self, enabled: bool) -> None:
        ac = getattr(self._conn, "autocommit", None)
        if callable(ac):
            ac(enabled)
        else:
            self._conn.autocommit = enabled

    def execute(self, sql: str, params: Iterable[Any] | None = None) -> PostgresCursorAdapter:
        translated = translate_sql_for_postgres(sql)
        cursor = self._conn.cursor()
        try:
            if params is None:
                cursor.execute(translated)
            else:
                bound = tuple(format_postgres_datetime(p) for p in params)
                cursor.execute(translated, bound)
        except Exception:
            if not self.in_transaction:
                self._broken = True
            raise
        return PostgresCursorAdapter(cursor)

    def begin_transaction(self) -> None:
        self._set_autocommit(False)
        if hasattr(self._conn, "begin") and callable(self._conn.begin):
            self._conn.begin()
        self.in_transaction = True

    def commit(self) -> None:
        self._conn.commit()
        self._set_autocommit(True)
        self.in_transaction = False

    def rollback(self) -> None:
        try:
            self._conn.rollback()
        except Exception:
            self._broken = True
        finally:
            try:
                self._set_autocommit(True)
            except Exception:
                self._broken = True
            self.in_transaction = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.in_transaction:
            self.rollback()
        if self._pool is not None:
            self._pool.release(self._conn, broken=self._broken)
        else:
            self._conn.close()


def open_postgres_db(
    config: PostgresConfig | None = None,
    connector: Callable[[PostgresConfig], Any] | None = None,
) -> PostgresConnectionAdapter:
    """Acquisisce una connessione PostgreSQL dal pool."""
    pool = get_postgres_pool(config, connector=connector)
    raw = pool.acquire()
    return PostgresConnectionAdapter(raw, pool=pool)


def applica_migrazioni_postgres(conn: PostgresConnectionAdapter) -> None:
    """Applica le migrazioni PostgreSQL in sequenza (implementazione completa in Blocco B)."""
    from .postgres_migrations import applica_migrazioni_postgres as _apply

    _apply(conn)


def verifica_connessione_postgres() -> None:
    """Verifica all'avvio la connessione a PostgreSQL senza mai esporre la password."""
    cfg = read_postgres_config()
    if not cfg.database:
        raise RuntimeError(
            f"Configurazione PostgreSQL non valida: database mancante (host={cfg.host}, port={cfg.port})."
        )
    conn = open_postgres_db(cfg)
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
