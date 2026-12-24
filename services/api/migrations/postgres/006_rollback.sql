-- Rollback migrazione PostgreSQL 006 (NON eseguito online)
BEGIN;

DROP INDEX IF EXISTS idx_medulla_email_outbox_worker;
ALTER TABLE medulla_email_outbox DROP COLUMN IF EXISTS locked_by;
ALTER TABLE medulla_email_outbox DROP COLUMN IF EXISTS locked_until;

DROP TABLE IF EXISTS medulla_draft_jobs;

COMMIT;
