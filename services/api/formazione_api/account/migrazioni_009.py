"""Migrazione 009: lease atomico su email_outbox (M3) e tabella draft_jobs asincroni (M10)."""
from __future__ import annotations

SQLITE_MIGRAZIONE_009 = """
ALTER TABLE email_outbox ADD COLUMN locked_by TEXT NULL;
ALTER TABLE email_outbox ADD COLUMN locked_until TEXT NULL;
CREATE INDEX IF NOT EXISTS idx_email_outbox_worker
    ON email_outbox(stato, prossimo_tentativo_il, locked_until);

CREATE TABLE IF NOT EXISTS draft_jobs (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    extraction_id TEXT NOT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
    blocchi_completati INTEGER NOT NULL DEFAULT 0,
    blocchi_totali INTEGER NOT NULL DEFAULT 0,
    draft_id TEXT NULL,
    errore_code TEXT NULL,
    errore_message TEXT NULL,
    saved_chunks INTEGER NOT NULL DEFAULT 0,
    retry_after_seconds INTEGER NULL,
    resume_at TEXT NULL,
    owner_token TEXT NULL,
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL,
    completato_il TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_draft_jobs_user_ext ON draft_jobs(user_id, extraction_id, creato_il);
"""

POSTGRES_MIGRAZIONE_009: list[str] = [
    "ALTER TABLE medulla_email_outbox ADD COLUMN IF NOT EXISTS locked_by VARCHAR(64) NULL",
    "ALTER TABLE medulla_email_outbox ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ NULL",
    "CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_worker ON medulla_email_outbox (stato, prossimo_tentativo_il, locked_until)",
    """
    CREATE TABLE IF NOT EXISTS medulla_draft_jobs (
        job_id VARCHAR(64) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        blocchi_completati INTEGER NOT NULL DEFAULT 0,
        blocchi_totali INTEGER NOT NULL DEFAULT 0,
        draft_id VARCHAR(64) NULL,
        errore_code VARCHAR(64) NULL,
        errore_message TEXT NULL,
        saved_chunks INTEGER NOT NULL DEFAULT 0,
        retry_after_seconds INTEGER NULL,
        resume_at TIMESTAMPTZ NULL,
        owner_token VARCHAR(64) NULL,
        creato_il TIMESTAMPTZ NOT NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        completato_il TIMESTAMPTZ NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_draft_jobs_user_ext ON medulla_draft_jobs (user_id, extraction_id, creato_il)",
]

MYSQL_MIGRAZIONE_009: list[str] = [
    "ALTER TABLE medulla_email_outbox ADD COLUMN locked_by VARCHAR(64) NULL",
    "ALTER TABLE medulla_email_outbox ADD COLUMN locked_until DATETIME NULL",
    """
    CREATE TABLE IF NOT EXISTS medulla_draft_jobs (
        job_id VARCHAR(64) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        blocchi_completati INT NOT NULL DEFAULT 0,
        blocchi_totali INT NOT NULL DEFAULT 0,
        draft_id VARCHAR(64) NULL,
        errore_code VARCHAR(64) NULL,
        errore_message TEXT NULL,
        saved_chunks INT NOT NULL DEFAULT 0,
        retry_after_seconds INT NULL,
        resume_at DATETIME NULL,
        owner_token VARCHAR(64) NULL,
        creato_il DATETIME NOT NULL,
        aggiornato_il DATETIME NOT NULL,
        completato_il DATETIME NULL,
        INDEX idx_medulla_draft_jobs_user_ext (user_id, extraction_id, creato_il)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

TABLE_MAP_009: dict[str, str] = {
    "draft_jobs": "medulla_draft_jobs",
}

TABLE_PK_MAP_009: dict[str, tuple[str, ...]] = {
    "medulla_draft_jobs": ("job_id",),
}
