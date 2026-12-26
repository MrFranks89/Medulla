-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 010 (schema version 13 — locale, NON applicata online).
-- Interrompe la transazione con RAISE EXCEPTION se esistono ruoli admin, record audit o job eliminazione.

BEGIN;

DO $$
DECLARE
    n_ruoli INTEGER;
    n_audit INTEGER;
    n_jobs INTEGER;
BEGIN
    SELECT COUNT(*) INTO n_ruoli FROM public.medulla_ruoli_admin;
    SELECT COUNT(*) INTO n_audit FROM public.medulla_audit_admin;
    SELECT COUNT(*) INTO n_jobs FROM public.medulla_eliminazioni_account_job;

    IF n_ruoli > 0 OR n_audit > 0 OR n_jobs > 0 THEN
        RAISE EXCEPTION
            'Rollback 010 bloccato (fail-safe): presenti % ruoli admin, % record audit e % job eliminazione. '
            'Ripristinare da backup verificato o usare una migrazione forward.',
            n_ruoli, n_audit, n_jobs;
    END IF;
END $$;

DROP TABLE IF EXISTS public.medulla_eliminazioni_account_job;
DROP TABLE IF EXISTS public.medulla_audit_admin;
DROP TABLE IF EXISTS public.medulla_ruoli_admin;

DELETE FROM medulla_schema_version WHERE version = 13;

COMMIT;
