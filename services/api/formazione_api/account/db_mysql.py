"""Implementazione MySQL (PyMySQL) per lo strato dati Medulla con prefisso tabelle medulla_."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from .migrazioni_006 import MYSQL_MIGRAZIONE_006, TABLE_MAP_006
from .migrazioni_007 import MYSQL_MIGRAZIONE_007, TABLE_MAP_007
from .migrazioni_008 import MYSQL_MIGRAZIONE_008, TABLE_MAP_008
from .migrazioni_009 import MYSQL_MIGRAZIONE_009, TABLE_MAP_009
from .migrazioni_010 import MYSQL_MIGRAZIONE_010
from .migrazioni_011 import MYSQL_MIGRAZIONE_011
from .migrazioni_012 import MYSQL_MIGRAZIONE_012, TABLE_MAP_012
from .migrazioni_013 import MYSQL_MIGRAZIONE_013, TABLE_MAP_013
from .migrazioni_014 import MYSQL_MIGRAZIONE_014
from .migrazioni_015 import MYSQL_MIGRAZIONE_015
from .migrazioni_016 import MYSQL_MIGRAZIONE_016
from .mysql_pool import MySQLConfig, MySQLConnectionPool, get_mysql_pool, read_mysql_config, reset_mysql_pools

logger = logging.getLogger("formazione_api.account")

TABLE_MAP: dict[str, str] = {
    "schema_version": "medulla_schema_version",
    "utenti": "medulla_utenti",
    "corsi_utente": "medulla_corsi_utente",
    "rigenerazioni_corsi": "medulla_rigenerazioni_corsi",
    "utenti_eliminati": "medulla_utenti_eliminati",
    "referral_accrediti": "medulla_referral_accrediti",
    "referral_log": "medulla_referral_log",
    "email_viste": "medulla_email_viste",
    "accessi_recenti": "medulla_accessi_recenti",
    "duelli": "medulla_duelli",
    "duelli_giocate": "medulla_duelli_giocate",
    "ocr_archivio": "medulla_ocr_archivio",
    **TABLE_MAP_006,
    **TABLE_MAP_007,
    **TABLE_MAP_008,
    **TABLE_MAP_009,
    **TABLE_MAP_012,
    **TABLE_MAP_013,
}

_TABLE_PATTERN = re.compile(
    r"\b(" + "|".join(sorted(TABLE_MAP.keys(), key=len, reverse=True)) + r")\b"
)
_ISO_DT_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$"
)

MYSQL_MIGRAZIONE_001: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_utenti (
        user_id VARCHAR(64) PRIMARY KEY,
        email VARCHAR(255) NULL,
        email_norm_hash VARCHAR(64) NULL,
        nome_visualizzato VARCHAR(80) NULL,
        piano VARCHAR(32) NULL,
        limite_corsi INT NULL,
        corsi_extra_referral INT NOT NULL DEFAULT 0,
        codice_referral VARCHAR(32) UNIQUE NULL,
        creato_il DATETIME NOT NULL,
        aggiornato_il DATETIME NOT NULL,
        ultimo_accesso_il DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_corsi_utente (
        user_id VARCHAR(64) NOT NULL,
        course_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        creato_il DATETIME NOT NULL,
        aggiornato_il DATETIME NOT NULL,
        PRIMARY KEY (user_id, course_id),
        INDEX idx_medulla_corsi_course (course_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_referral_accrediti (
        invitato_user_id VARCHAR(64) PRIMARY KEY,
        invitante_user_id VARCHAR(64) NOT NULL,
        codice VARCHAR(32) NOT NULL,
        creato_il DATETIME NOT NULL,
        INDEX idx_medulla_ref_invitante (invitante_user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_referral_log (
        id INT PRIMARY KEY AUTO_INCREMENT,
        invitato_user_id VARCHAR(64) NOT NULL,
        invitante_user_id VARCHAR(64) NULL,
        codice VARCHAR(32) NOT NULL,
        esito VARCHAR(64) NOT NULL,
        segnali TEXT NOT NULL,
        creato_il DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_email_viste (
        email_norm_hash VARCHAR(64) PRIMARY KEY,
        primo_user_id VARCHAR(64) NOT NULL,
        creato_il DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_accessi_recenti (
        user_id VARCHAR(64) NOT NULL,
        device_hash VARCHAR(64) NULL,
        ip_hash VARCHAR(64) NULL,
        visto_il DATETIME NOT NULL,
        INDEX idx_medulla_accessi_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_duelli (
        duello_id VARCHAR(64) PRIMARY KEY,
        modalita VARCHAR(32) NOT NULL DEFAULT 'asincrono',
        creatore_id VARCHAR(64) NOT NULL,
        avversario_id VARCHAR(64) NULL,
        codice_invito VARCHAR(32) UNIQUE NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        titolo_corso VARCHAR(255) NOT NULL,
        domande_snapshot LONGTEXT NOT NULL,
        n_domande INT NOT NULL,
        tempo_max_giocata_s INT NOT NULL DEFAULT 900,
        creato_il DATETIME NOT NULL,
        scade_il DATETIME NOT NULL,
        stato_salvato VARCHAR(32) NOT NULL,
        esito_json LONGTEXT NULL,
        INDEX idx_medulla_duelli_creatore (creatore_id),
        INDEX idx_medulla_duelli_avversario (avversario_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_duelli_giocate (
        duello_id VARCHAR(64) NOT NULL,
        user_id VARCHAR(64) NOT NULL,
        iniziata_il DATETIME NULL,
        consegnata_il DATETIME NULL,
        risposte_json LONGTEXT NULL,
        corrette INT NULL,
        tempo_totale_ms INT NULL,
        PRIMARY KEY (duello_id, user_id),
        CONSTRAINT fk_medulla_duelli_giocate FOREIGN KEY (duello_id)
            REFERENCES medulla_duelli(duello_id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

MYSQL_MIGRAZIONE_002: list[str] = [
    """CREATE TABLE IF NOT EXISTS medulla_rigenerazioni_corsi (
        user_id VARCHAR(64) NOT NULL, extraction_id VARCHAR(64) NOT NULL,
        rigenerazioni_usate INT NOT NULL DEFAULT 0, max_rigenerazioni INT NOT NULL DEFAULT 3,
        creato_il DATETIME NOT NULL, aggiornato_il DATETIME NOT NULL,
        PRIMARY KEY (user_id, extraction_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
]
MYSQL_MIGRAZIONE_003: list[str] = [
    """CREATE TABLE IF NOT EXISTS medulla_utenti_eliminati (
        user_id VARCHAR(64) PRIMARY KEY, eliminato_il DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
]
MYSQL_MIGRAZIONE_004: list[str] = [
    "ALTER TABLE medulla_corsi_utente ADD COLUMN tipo VARCHAR(16) NOT NULL DEFAULT 'corso'",
]
MYSQL_MIGRAZIONE_005: list[str] = [
    """CREATE TABLE IF NOT EXISTS medulla_ocr_archivio (
        id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL,
        document_id VARCHAR(64) NOT NULL, extraction_id VARCHAR(64) NOT NULL,
        nome_file VARCHAR(255) NOT NULL, percorso VARCHAR(512) NOT NULL,
        selezione VARCHAR(255) NOT NULL DEFAULT '', creato_il VARCHAR(40) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
]

MYSQL_MIGRAZIONI: list[tuple[int, str, list[str]]] = [
    (1, "001_iniziale_tabelle_account_referral_duelli", MYSQL_MIGRAZIONE_001),
    (2, "002_rigenerazioni_corsi", MYSQL_MIGRAZIONE_002),
    (3, "003_utenti_eliminati", MYSQL_MIGRAZIONE_003),
    (4, "004_corsi_utente_tipo", MYSQL_MIGRAZIONE_004),
    (5, "005_ocr_archivio", MYSQL_MIGRAZIONE_005),
    (6, "006_commerciale_persistenza_voucher_email", MYSQL_MIGRAZIONE_006),
    (7, "007_generazione_lease", MYSQL_MIGRAZIONE_007),
    (8, "008_voucher_v2_e_audit_piano", MYSQL_MIGRAZIONE_008),
    (9, "009_outbox_lease_e_draft_jobs", MYSQL_MIGRAZIONE_009),
    (10, "010_allineamento_constraint_voucher_email", MYSQL_MIGRAZIONE_010),
    (11, "011_source_referral_id_varchar_160", MYSQL_MIGRAZIONE_011),
    (12, "012_inviti_referral_e_outbox_invitee", MYSQL_MIGRAZIONE_012),
    (13, "013_ruoli_admin_audit_e_eliminazioni", MYSQL_MIGRAZIONE_013),
    (14, "014_eliminazioni_metadati_storici", MYSQL_MIGRAZIONE_014),
    (15, "015_draft_jobs_waiting_retry_e_kind", MYSQL_MIGRAZIONE_015),
    (16, "016_email_outbox_auto_dispatch", MYSQL_MIGRAZIONE_016),
]


def format_mysql_datetime(value: Any) -> Any:
    """Converte stringhe ISO-8601 o datetime UTC nel formato DATETIME MySQL."""
    if isinstance(value, datetime):
        dt = value.astimezone(timezone.utc) if value.tzinfo else value
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, str) and _ISO_DT_PATTERN.match(value):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    return value


def to_iso_string(value: Any) -> Any:
    """Converte un datetime restituito da PyMySQL in stringa ISO-8601 UTC."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).isoformat()
        return value.astimezone(timezone.utc).isoformat()
    return value


def _replace_placeholders(sql: str) -> str:
    """Sostituisce i segnaposto `?` con `%s` fuori dalle stringhe SQL tra apici singoli."""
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
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def translate_sql_for_mysql(sql: str) -> str:
    """Traduce query SQLite standard in SQL compatibile MySQL con prefisso medulla_."""
    q = _replace_placeholders(sql)
    q = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT IGNORE INTO", q, flags=re.IGNORECASE)
    q = re.sub(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", "REPLACE INTO", q, flags=re.IGNORECASE)
    q = _TABLE_PATTERN.sub(lambda m: TABLE_MAP[m.group(1)], q)
    # Su medulla_corsi_utente la colonna chiave si chiama course_id (PK composta user_id, course_id).
    if "medulla_corsi_utente" in q:
        q = re.sub(r"\bcu\.extraction_id\b", "cu.course_id", q)
        if "medulla_rigenerazioni_corsi" not in q and "medulla_duelli" not in q:
            q = re.sub(r"\bextraction_id\b", "course_id", q)
    return q


class MySQLCursorAdapter:
    """Adapter sottile sopra un cursore DictCursor di PyMySQL."""

    def __init__(self, cursor: Any, rows: list[dict[str, Any]] | None = None):
        self._cursor = cursor
        self._rows = rows

    def _normalize_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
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


class MySQLConnectionAdapter:
    """Connessione MySQL (con supporto pool) compatibile con sqlite3.Connection nei repo."""

    engine = "mysql"

    def __init__(self, raw_conn: Any, pool: MySQLConnectionPool | None = None):
        self._conn = raw_conn
        self._pool = pool
        self._broken = False
        self._closed = False
        self.in_transaction = False
        self._ctx_depth = 0

    def __enter__(self) -> MySQLConnectionAdapter:
        if not self.in_transaction:
            self.begin_transaction()
        self._ctx_depth += 1
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._ctx_depth = max(0, self._ctx_depth - 1)
        if self._ctx_depth == 0 and self.in_transaction:
            self.commit() if exc_type is None else self.rollback()

    def execute(self, sql: str, params: Iterable[Any] | None = None) -> MySQLCursorAdapter:
        translated = translate_sql_for_mysql(sql)
        cursor = self._conn.cursor()
        try:
            if params is None:
                cursor.execute(translated)
            else:
                bound = tuple(format_mysql_datetime(p) for p in params)
                cursor.execute(translated, bound)
        except Exception:
            if not self.in_transaction:
                self._broken = True
            raise
        return MySQLCursorAdapter(cursor)

    def begin_transaction(self) -> None:
        self._conn.autocommit(False)
        self._conn.begin()
        self.in_transaction = True

    def commit(self) -> None:
        self._conn.commit()
        self._conn.autocommit(True)
        self.in_transaction = False

    def rollback(self) -> None:
        try:
            self._conn.rollback()
        except Exception:
            self._broken = True
        finally:
            try:
                self._conn.autocommit(True)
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


def open_mysql_db(config: MySQLConfig | None = None, connector: Callable[[MySQLConfig], Any] | None = None) -> MySQLConnectionAdapter:
    """Acquisisce una connessione MySQL dal pool (utf8mb4, DictCursor)."""
    pool = get_mysql_pool(config, connector=connector)
    return MySQLConnectionAdapter(pool.acquire(), pool=pool)


def applica_migrazioni_mysql(conn: MySQLConnectionAdapter) -> None:
    """Applica in sequenza le migrazioni MySQL 001..004 nella tabella medulla_schema_version."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS medulla_schema_version (
            version INT PRIMARY KEY,
            nome VARCHAR(128) NOT NULL,
            applicato_il DATETIME NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
    )
    righe = conn.execute("SELECT version FROM medulla_schema_version").fetchall()
    applicate = {int(r["version"]) for r in righe}

    for versione, nome, statements in MYSQL_MIGRAZIONI:
        if versione in applicate:
            continue
        for stmt in statements:
            conn.execute(stmt)
        adesso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO medulla_schema_version (version, nome, applicato_il) VALUES (?, ?, ?)",
            (versione, nome, adesso),
        )


def verifica_connessione_mysql() -> None:
    """Verifica all'avvio la connessione a MySQL senza mai esporre la password."""
    cfg = read_mysql_config()
    if not cfg.database:
        raise RuntimeError(
            f"Configurazione MySQL non valida: MYSQL_DATABASE mancante (host={cfg.host}, port={cfg.port})."
        )
    conn = open_mysql_db(cfg)
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
