"""Migrazione 015: stato waiting_retry e colonna job_kind su draft_jobs (corsi e mappe)."""
from __future__ import annotations

SQLITE_MIGRAZIONE_015 = """
BEGIN IMMEDIATE;

CREATE TABLE draft_jobs__v15 (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    extraction_id TEXT NOT NULL,
    job_kind TEXT NOT NULL DEFAULT 'course' CHECK (job_kind IN ('course', 'concept_tree')),
    stato TEXT NOT NULL CHECK (stato IN ('queued', 'running', 'waiting_retry', 'completed', 'failed', 'cancelled')),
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

INSERT INTO draft_jobs__v15 (
    job_id, user_id, extraction_id, job_kind, stato,
    blocchi_completati, blocchi_totali, draft_id,
    errore_code, errore_message, saved_chunks,
    retry_after_seconds, resume_at, owner_token,
    creato_il, aggiornato_il, completato_il
)
SELECT
    job_id, user_id, extraction_id, 'course', stato,
    blocchi_completati, blocchi_totali, draft_id,
    errore_code, errore_message, saved_chunks,
    retry_after_seconds, resume_at, owner_token,
    creato_il, aggiornato_il, completato_il
FROM draft_jobs;

DROP TABLE draft_jobs;
ALTER TABLE draft_jobs__v15 RENAME TO draft_jobs;
CREATE INDEX IF NOT EXISTS idx_draft_jobs_user_ext ON draft_jobs(user_id, extraction_id, creato_il);

COMMIT;
"""

POSTGRES_MIGRAZIONE_015: list[str] = [
    "ALTER TABLE medulla_draft_jobs ADD COLUMN IF NOT EXISTS job_kind VARCHAR(24) NOT NULL DEFAULT 'course'",
]

MYSQL_MIGRAZIONE_015: list[str] = [
    "ALTER TABLE medulla_draft_jobs ADD COLUMN job_kind VARCHAR(24) NOT NULL DEFAULT 'course'",
]
