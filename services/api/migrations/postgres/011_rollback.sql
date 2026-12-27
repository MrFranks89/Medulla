-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 011 (schema version 14 — locale, NON applicata online).
-- Interrompe la transazione con RAISE EXCEPTION se esistono metadati storici valorizzati nei job.

BEGIN;

DO $$
DECLARE
    n_valorizzati INTEGER;
BEGIN
    SELECT COUNT(*) INTO n_valorizzati
    FROM public.medulla_eliminazioni_account_job
    WHERE target_registrato_il IS NOT NULL OR target_piano IS NOT NULL;

    IF n_valorizzati > 0 THEN
        RAISE EXCEPTION
            'Rollback 011 bloccato (fail-safe): presenti % job con metadati storici valorizzati. '
            'Ripristinare da backup verificato o usare una migrazione forward.',
            n_valorizzati;
    END IF;
END $$;

ALTER TABLE public.medulla_eliminazioni_account_job DROP COLUMN IF EXISTS target_piano;
ALTER TABLE public.medulla_eliminazioni_account_job DROP COLUMN IF EXISTS target_registrato_il;

DELETE FROM medulla_schema_version WHERE version = 14;

COMMIT;
