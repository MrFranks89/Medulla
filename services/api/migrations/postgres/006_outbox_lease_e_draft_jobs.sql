-- Migrazione PostgreSQL 006 (locale, NON applicata online):
-- Lease atomico su medulla_email_outbox (M3) e tabella medulla_draft_jobs per generazione asincrona (M10).

BEGIN;

ALTER TABLE medulla_email_outbox ADD COLUMN IF NOT EXISTS locked_by VARCHAR(64) NULL;
ALTER TABLE medulla_email_outbox ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ NULL;
CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_worker
    ON medulla_email_outbox (stato, prossimo_tentativo_il, locked_until);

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
);

CREATE INDEX IF NOT EXISTS idx_medulla_draft_jobs_user_ext
    ON medulla_draft_jobs (user_id, extraction_id, creato_il);

COMMIT;
