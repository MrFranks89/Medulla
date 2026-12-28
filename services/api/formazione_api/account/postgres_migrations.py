"""Migrazioni DDL PostgreSQL runtime (versioni 001..004) con registro in medulla_schema_version."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .migrazioni_006 import POSTGRES_MIGRAZIONE_006
from .migrazioni_007 import POSTGRES_MIGRAZIONE_007
from .migrazioni_008 import POSTGRES_MIGRAZIONE_008
from .migrazioni_009 import POSTGRES_MIGRAZIONE_009
from .migrazioni_010 import POSTGRES_MIGRAZIONE_010
from .migrazioni_011 import POSTGRES_MIGRAZIONE_011
from .migrazioni_012 import POSTGRES_MIGRAZIONE_012
from .migrazioni_013 import POSTGRES_MIGRAZIONE_013
from .migrazioni_014 import POSTGRES_MIGRAZIONE_014
from .migrazioni_015 import POSTGRES_MIGRAZIONE_015
from .migrazioni_016 import POSTGRES_MIGRAZIONE_016

POSTGRES_MIGRAZIONE_001: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_utenti (
        user_id VARCHAR(64) PRIMARY KEY,
        email VARCHAR(255) NULL,
        email_norm_hash VARCHAR(64) NULL,
        nome_visualizzato VARCHAR(80) NULL,
        piano VARCHAR(32) NULL,
        limite_corsi INTEGER NULL,
        corsi_extra_referral INTEGER NOT NULL DEFAULT 0,
        codice_referral VARCHAR(32) UNIQUE NULL,
        creato_il TIMESTAMPTZ NOT NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        ultimo_accesso_il TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_corsi_utente (
        user_id VARCHAR(64) NOT NULL,
        course_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        creato_il TIMESTAMPTZ NOT NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (user_id, course_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_corsi_course ON medulla_corsi_utente (course_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_referral_accrediti (
        invitato_user_id VARCHAR(64) PRIMARY KEY,
        invitante_user_id VARCHAR(64) NOT NULL,
        codice VARCHAR(32) NOT NULL,
        creato_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_ref_invitante ON medulla_referral_accrediti (invitante_user_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_referral_log (
        id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        invitato_user_id VARCHAR(64) NOT NULL,
        invitante_user_id VARCHAR(64) NULL,
        codice VARCHAR(32) NOT NULL,
        esito VARCHAR(64) NOT NULL,
        segnali TEXT NOT NULL,
        creato_il TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_email_viste (
        email_norm_hash VARCHAR(64) PRIMARY KEY,
        primo_user_id VARCHAR(64) NOT NULL,
        creato_il TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_accessi_recenti (
        user_id VARCHAR(64) NOT NULL,
        device_hash VARCHAR(64) NULL,
        ip_hash VARCHAR(64) NULL,
        visto_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_accessi_user ON medulla_accessi_recenti (user_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_duelli (
        duello_id VARCHAR(64) PRIMARY KEY,
        modalita VARCHAR(32) NOT NULL DEFAULT 'asincrono',
        creatore_id VARCHAR(64) NOT NULL,
        avversario_id VARCHAR(64) NULL,
        codice_invito VARCHAR(32) UNIQUE NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        titolo_corso VARCHAR(255) NOT NULL,
        domande_snapshot TEXT NOT NULL,
        n_domande INTEGER NOT NULL,
        tempo_max_giocata_s INTEGER NOT NULL DEFAULT 900,
        creato_il TIMESTAMPTZ NOT NULL,
        scade_il TIMESTAMPTZ NOT NULL,
        stato_salvato VARCHAR(32) NOT NULL,
        esito_json TEXT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_duelli_creatore ON medulla_duelli (creatore_id)",
    "CREATE INDEX IF NOT EXISTS idx_medulla_duelli_avversario ON medulla_duelli (avversario_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_duelli_giocate (
        duello_id VARCHAR(64) NOT NULL,
        user_id VARCHAR(64) NOT NULL,
        iniziata_il TIMESTAMPTZ NULL,
        consegnata_il TIMESTAMPTZ NULL,
        risposte_json TEXT NULL,
        corrette INTEGER NULL,
        tempo_totale_ms INTEGER NULL,
        PRIMARY KEY (duello_id, user_id),
        CONSTRAINT fk_medulla_duelli_giocate FOREIGN KEY (duello_id)
            REFERENCES medulla_duelli (duello_id) ON DELETE CASCADE
    )
    """,
]

POSTGRES_MIGRAZIONE_002: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_rigenerazioni_corsi (
        user_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        rigenerazioni_usate INTEGER NOT NULL DEFAULT 0,
        max_rigenerazioni INTEGER NOT NULL DEFAULT 3,
        creato_il TIMESTAMPTZ NOT NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (user_id, extraction_id)
    )
    """,
]

POSTGRES_MIGRAZIONE_003: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_utenti_eliminati (
        user_id VARCHAR(64) PRIMARY KEY,
        eliminato_il TIMESTAMPTZ NOT NULL
    )
    """,
]

POSTGRES_MIGRAZIONE_004: list[str] = [
    """
    ALTER TABLE medulla_corsi_utente
    ADD COLUMN IF NOT EXISTS tipo VARCHAR(16) NOT NULL DEFAULT 'corso'
    """,
]

POSTGRES_MIGRAZIONE_005: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_ocr_archivio (
        id VARCHAR(64) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        document_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        nome_file VARCHAR(255) NOT NULL,
        percorso VARCHAR(512) NOT NULL,
        selezione VARCHAR(255) NOT NULL DEFAULT '',
        creato_il VARCHAR(40) NOT NULL
    )
    """,
]

POSTGRES_MIGRAZIONI: list[tuple[int, str, list[str]]] = [
    (1, "001_iniziale_tabelle_account_referral_duelli", POSTGRES_MIGRAZIONE_001),
    (2, "002_rigenerazioni_corsi", POSTGRES_MIGRAZIONE_002),
    (3, "003_utenti_eliminati", POSTGRES_MIGRAZIONE_003),
    (4, "004_corsi_utente_tipo", POSTGRES_MIGRAZIONE_004),
    (5, "005_ocr_archivio", POSTGRES_MIGRAZIONE_005),
    (6, "006_commerciale_persistenza_voucher_email", POSTGRES_MIGRAZIONE_006),
    (7, "007_generazione_lease", POSTGRES_MIGRAZIONE_007),
    (8, "008_voucher_v2_e_audit_piano", POSTGRES_MIGRAZIONE_008),
    (9, "009_outbox_lease_e_draft_jobs", POSTGRES_MIGRAZIONE_009),
    (10, "010_allineamento_constraint_voucher_email", POSTGRES_MIGRAZIONE_010),
    (11, "011_source_referral_id_varchar_160", POSTGRES_MIGRAZIONE_011),
    (12, "012_inviti_referral_e_outbox_invitee", POSTGRES_MIGRAZIONE_012),
    (13, "013_ruoli_admin_audit_e_eliminazioni", POSTGRES_MIGRAZIONE_013),
    (14, "014_eliminazioni_metadati_storici", POSTGRES_MIGRAZIONE_014),
    (15, "015_draft_jobs_waiting_retry_e_kind", POSTGRES_MIGRAZIONE_015),
    (16, "016_email_outbox_auto_dispatch", POSTGRES_MIGRAZIONE_016),
]


def applica_migrazioni_postgres(conn: Any) -> None:
    """Applica in sequenza le migrazioni PostgreSQL 001..004 in medulla_schema_version."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS medulla_schema_version (
            version INTEGER PRIMARY KEY,
            nome VARCHAR(128) NOT NULL,
            applicato_il TIMESTAMPTZ NOT NULL
        )
        """
    )
    righe = conn.execute("SELECT version FROM medulla_schema_version").fetchall()
    applicate = {int(r["version"]) for r in righe}

    for versione, nome, statements in POSTGRES_MIGRAZIONI:
        if versione in applicate:
            continue
        for stmt in statements:
            conn.execute(stmt)
        adesso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO medulla_schema_version (version, nome, applicato_il)
            VALUES (?, ?, ?)
            ON CONFLICT (version) DO NOTHING
            """,
            (versione, nome, adesso),
        )
