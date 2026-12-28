-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 012 (schema version 15 — locale, NON applicata online).
-- Interrompe con RAISE EXCEPTION se esistono job concept_tree o in stato waiting_retry.

BEGIN;

DO $$
DECLARE
    n_non_compat INTEGER;
BEGIN
    SELECT COUNT(*) INTO n_non_compat
    FROM public.medulla_draft_jobs
    WHERE job_kind != 'course' OR stato = 'waiting_retry';

    IF n_non_compat > 0 THEN
        RAISE EXCEPTION
            'Rollback 012 bloccato (fail-safe): presenti % job concept_tree o waiting_retry. '
            'Ripristinare da backup verificato o usare una migrazione forward.',
            n_non_compat;
    END IF;
END $$;

ALTER TABLE public.medulla_draft_jobs DROP COLUMN IF EXISTS job_kind;

DELETE FROM medulla_schema_version WHERE version = 15;

COMMIT;
