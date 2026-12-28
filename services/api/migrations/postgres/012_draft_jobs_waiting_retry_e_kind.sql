-- Migrazione PostgreSQL/Supabase 012 (schema version 15 — locale, NON applicata online):
-- Aggiunge job_kind ('course' | 'concept_tree') e supporto stato waiting_retry su medulla_draft_jobs.

BEGIN;

ALTER TABLE public.medulla_draft_jobs
    ADD COLUMN IF NOT EXISTS job_kind VARCHAR(24) NOT NULL DEFAULT 'course';

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (15, '015_draft_jobs_waiting_retry_e_kind', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
