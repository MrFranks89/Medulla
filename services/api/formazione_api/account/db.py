"""Gestione connessione SQLite in modalità WAL, transazioni IMMEDIATE e migrazioni."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from .db_mysql import MySQLConnectionAdapter, applica_migrazioni_mysql, open_mysql_db
from .db_postgres import (
    PostgresConnectionAdapter,
    applica_migrazioni_postgres,
    open_postgres_db,
)
from .migrazioni_006 import SQLITE_MIGRAZIONE_006
from .migrazioni_007 import SQLITE_MIGRAZIONE_007
from .migrazioni_008 import SQLITE_MIGRAZIONE_008
from .migrazioni_009 import SQLITE_MIGRAZIONE_009
from .migrazioni_010 import SQLITE_MIGRAZIONE_010
from .migrazioni_011 import SQLITE_MIGRAZIONE_011
from .migrazioni_012 import SQLITE_MIGRAZIONE_012
from .migrazioni_013 import SQLITE_MIGRAZIONE_013
from .migrazioni_014 import SQLITE_MIGRAZIONE_014
from .migrazioni_015 import SQLITE_MIGRAZIONE_015
from .migrazioni_016 import SQLITE_MIGRAZIONE_016

_op_errors: list[type[BaseException]] = [sqlite3.OperationalError]
_int_errors: list[type[BaseException]] = [sqlite3.IntegrityError]
try:
    import pymysql
    _op_errors.extend([pymysql.err.OperationalError, pymysql.err.ProgrammingError])
    _int_errors.append(pymysql.err.IntegrityError)
except ImportError:
    pass
try:
    import psycopg
    _op_errors.extend([psycopg.OperationalError, psycopg.ProgrammingError])
    _int_errors.append(psycopg.IntegrityError)
except ImportError:
    pass
DB_OPERATIONAL_ERRORS: tuple[type[BaseException], ...] = tuple(_op_errors)
DB_INTEGRITY_ERRORS: tuple[type[BaseException], ...] = tuple(_int_errors)


def get_db_backend() -> str:
    """Restituisce il backend DB configurato ('sqlite', 'mysql' o 'postgres').

    Legge DB_BACKEND (Ordine 20/22), con ripiego su DB_ENGINE (M-05). Predefinito: 'sqlite'.
    """
    raw = os.getenv("DB_BACKEND")
    if raw is None or not raw.strip():
        raw = os.getenv("DB_ENGINE", "sqlite")
    val = raw.strip().lower() or "sqlite"
    if val not in {"sqlite", "mysql", "postgres"}:
        raise RuntimeError(
            f"DB_BACKEND non valido: {val!r}. Valori ammessi: 'sqlite', 'mysql', 'postgres'."
        )
    return val


def get_db_engine() -> str:
    """Alias retrocompatibile per get_db_backend()."""
    return get_db_backend()


def is_db_connection(obj: Any) -> bool:
    """True se obj è una connessione DB attiva (SQLite, MySQL o PostgreSQL adapter)."""
    return isinstance(obj, (sqlite3.Connection, MySQLConnectionAdapter, PostgresConnectionAdapter))

MIGRAZIONE_001 = """
CREATE TABLE IF NOT EXISTS utenti (
    user_id TEXT PRIMARY KEY,
    email TEXT NULL,
    email_norm_hash TEXT NULL,
    nome_visualizzato TEXT NULL,
    piano TEXT NULL,
    limite_corsi INTEGER NULL,
    corsi_extra_referral INTEGER NOT NULL DEFAULT 0 CHECK (corsi_extra_referral >= 0),
    codice_referral TEXT UNIQUE NULL,
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL,
    ultimo_accesso_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS corsi_utente (
    extraction_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('riservato','attivo','fallito','eliminato')),
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_corsi_utente_user ON corsi_utente(user_id);

CREATE TABLE IF NOT EXISTS referral_accrediti (
    invitato_user_id TEXT PRIMARY KEY,
    invitante_user_id TEXT NOT NULL,
    codice TEXT NOT NULL,
    creato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_referral_accrediti_invitante ON referral_accrediti(invitante_user_id);

CREATE TABLE IF NOT EXISTS referral_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invitato_user_id TEXT NOT NULL,
    invitante_user_id TEXT NULL,
    codice TEXT NOT NULL,
    esito TEXT NOT NULL,
    segnali TEXT NOT NULL,
    creato_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS email_viste (
    email_norm_hash TEXT PRIMARY KEY,
    primo_user_id TEXT NOT NULL,
    creato_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accessi_recenti (
    user_id TEXT NOT NULL,
    device_hash TEXT NULL,
    ip_hash TEXT NULL,
    visto_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_accessi_recenti_user ON accessi_recenti(user_id);

CREATE TABLE IF NOT EXISTS duelli (
    duello_id TEXT PRIMARY KEY,
    modalita TEXT NOT NULL DEFAULT 'asincrono',
    creatore_id TEXT NOT NULL,
    avversario_id TEXT NULL,
    codice_invito TEXT UNIQUE NOT NULL,
    extraction_id TEXT NOT NULL,
    titolo_corso TEXT NOT NULL,
    domande_snapshot TEXT NOT NULL,
    n_domande INTEGER NOT NULL CHECK (n_domande BETWEEN 5 AND 20),
    tempo_max_giocata_s INTEGER NOT NULL DEFAULT 900,
    creato_il TEXT NOT NULL,
    scade_il TEXT NOT NULL,
    stato_salvato TEXT NOT NULL CHECK (stato_salvato IN ('in_attesa','aperto','completato','annullato')),
    esito_json TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_duelli_creatore ON duelli(creatore_id);
CREATE INDEX IF NOT EXISTS idx_duelli_avversario ON duelli(avversario_id);

CREATE TABLE IF NOT EXISTS duelli_giocate (
    duello_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    iniziata_il TEXT NULL,
    consegnata_il TEXT NULL,
    risposte_json TEXT NULL,
    corrette INTEGER NULL,
    tempo_totale_ms INTEGER NULL,
    PRIMARY KEY (duello_id, user_id),
    FOREIGN KEY (duello_id) REFERENCES duelli(duello_id) ON DELETE CASCADE
);
"""

MIGRAZIONE_002 = """
CREATE TABLE IF NOT EXISTS rigenerazioni_corsi (
    extraction_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    rigenerazioni_usate INTEGER NOT NULL DEFAULT 0,
    max_rigenerazioni INTEGER NOT NULL DEFAULT 3,
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rigenerazioni_corsi_user ON rigenerazioni_corsi(user_id);
"""

MIGRAZIONE_003 = """
CREATE TABLE IF NOT EXISTS utenti_eliminati (
    user_id TEXT PRIMARY KEY,
    eliminato_il TEXT NOT NULL
);
"""

MIGRAZIONE_004 = """
ALTER TABLE corsi_utente ADD COLUMN tipo TEXT NOT NULL DEFAULT 'corso' CHECK (tipo IN ('corso', 'estrazione'));
"""

MIGRAZIONE_005 = """
CREATE TABLE ocr_archivio (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    extraction_id TEXT NOT NULL,
    nome_file TEXT NOT NULL,
    percorso TEXT NOT NULL,
    selezione TEXT NOT NULL DEFAULT '',
    creato_il TEXT NOT NULL
);
"""

MIGRAZIONI: list[tuple[int, str, str]] = [
    (1, "001_iniziale_tabelle_account_referral_duelli", MIGRAZIONE_001),
    (2, "002_rigenerazioni_corsi", MIGRAZIONE_002),
    (3, "003_utenti_eliminati", MIGRAZIONE_003),
    (4, "004_corsi_utente_tipo", MIGRAZIONE_004),
    (5, "005_ocr_archivio", MIGRAZIONE_005),
    (6, "006_commerciale_persistenza_voucher_email", SQLITE_MIGRAZIONE_006),
    (7, "007_generazione_lease", SQLITE_MIGRAZIONE_007),
    (8, "008_voucher_v2_e_audit_piano", SQLITE_MIGRAZIONE_008),
    (9, "009_outbox_lease_e_draft_jobs", SQLITE_MIGRAZIONE_009),
    (10, "010_allineamento_constraint_voucher_email", SQLITE_MIGRAZIONE_010),
    (11, "011_source_referral_id_varchar_160", SQLITE_MIGRAZIONE_011),
    (12, "012_inviti_referral_e_outbox_invitee", SQLITE_MIGRAZIONE_012),
    (13, "013_ruoli_admin_audit_e_eliminazioni", SQLITE_MIGRAZIONE_013),
    (14, "014_eliminazioni_metadati_storici", SQLITE_MIGRAZIONE_014),
    (15, "015_draft_jobs_waiting_retry_e_kind", SQLITE_MIGRAZIONE_015),
    (16, "016_email_outbox_auto_dispatch", SQLITE_MIGRAZIONE_016),
]


def resolve_db_path(target: Path | str | None = None) -> Path:
    """Risolve il percorso assoluto del database accounts.sqlite3."""
    if target is None:
        data_dir = os.getenv("FORMAZIONE_DATA_DIR")
        if data_dir:
            base = Path(data_dir)
        else:
            base = Path(__file__).resolve().parents[4] / "var" / "api"
        return base / "accounts.sqlite3"
    p = Path(target)
    if p.is_dir() or p.suffix != ".sqlite3":
        return p / "accounts.sqlite3"
    return p


def open_db(
    db_path: Path | str | None = None,
) -> sqlite3.Connection | MySQLConnectionAdapter | PostgresConnectionAdapter:
    """Apre una connessione DB secondo DB_BACKEND ('sqlite', 'mysql' o 'postgres')."""
    backend = get_db_engine()
    if backend == "mysql":
        return open_mysql_db()
    if backend == "postgres":
        return open_postgres_db()
    path = Path(db_path) if db_path is not None else resolve_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def db_transaction(
    conn: sqlite3.Connection | MySQLConnectionAdapter | PostgresConnectionAdapter,
) -> Generator[sqlite3.Connection | MySQLConnectionAdapter | PostgresConnectionAdapter, None, None]:
    """Context manager transazionale compatibile con SQLite, MySQL e PostgreSQL."""
    if isinstance(conn, (MySQLConnectionAdapter, PostgresConnectionAdapter)):
        is_outer = not conn.in_transaction
        if is_outer:
            conn.begin_transaction()
        try:
            yield conn
            if is_outer:
                conn.commit()
        except Exception:
            if is_outer:
                conn.rollback()
            raise
        return

    is_outer = not conn.in_transaction
    if is_outer:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        if is_outer:
            conn.execute("COMMIT")
    except Exception:
        if is_outer:
            conn.execute("ROLLBACK")
        raise


def _ha_file_corso_su_disco(base_dir: Path, user_id: str, extraction_id: str) -> bool:
    """Verifica se per l'ID esiste course.json o draft.json su disco (locale o per utente)."""
    candidati = [
        base_dir / f"{extraction_id}.course.json",
        base_dir / f"{extraction_id}.draft.json",
        base_dir / "utenti" / user_id / f"{extraction_id}.course.json",
        base_dir / "utenti" / user_id / f"{extraction_id}.draft.json",
        base_dir / "users" / user_id / f"{extraction_id}.course.json",
        base_dir / "users" / user_id / f"{extraction_id}.draft.json",
    ]
    return any(p.exists() for p in candidati)


def _classifica_tipo_corsi_esistenti(conn: sqlite3.Connection) -> None:
    """Backfill migrazione 004: marca come 'estrazione' le righe prive di course.json/draft.json."""
    db_file = ""
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if row["name"] == "main":
                db_file = row["file"] or ""
                break
    except Exception:
        return
    if not db_file:
        return
    base_dir = Path(db_file).parent
    if not base_dir.exists():
        return
    righe = conn.execute("SELECT extraction_id, user_id FROM corsi_utente").fetchall()
    for r in righe:
        ext_id = r["extraction_id"]
        uid = r["user_id"]
        if not _ha_file_corso_su_disco(base_dir, uid, ext_id):
            conn.execute(
                "UPDATE corsi_utente SET tipo = 'estrazione' WHERE extraction_id = ?",
                (ext_id,),
            )


def applica_migrazioni(
    conn: sqlite3.Connection | MySQLConnectionAdapter | PostgresConnectionAdapter,
) -> None:
    """Applica in sequenza le migrazioni numerate mancanti (SQLite, MySQL o PostgreSQL)."""
    if isinstance(conn, MySQLConnectionAdapter):
        applica_migrazioni_mysql(conn)
        return
    if isinstance(conn, PostgresConnectionAdapter):
        applica_migrazioni_postgres(conn)
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY,
            nome TEXT NOT NULL,
            applicato_il TEXT NOT NULL
        );
        """
    )
    righe = conn.execute("SELECT version FROM schema_version").fetchall()
    applicate = {int(r["version"]) for r in righe}

    for versione, nome, sql in MIGRAZIONI:
        if versione not in applicate:
            conn.executescript(sql)
            if versione == 4:
                _classifica_tipo_corsi_esistenti(conn)
            adesso = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO schema_version (version, nome, applicato_il) VALUES (?, ?, ?)",
                (versione, nome, adesso),
            )


def inizializza_db(db_path: Path | str | None = None) -> None:
    """Inizializza il database (SQLite o MySQL) e applica le migrazioni."""
    conn = open_db(db_path)
    try:
        applica_migrazioni(conn)
    finally:
        conn.close()
