-- Rollback fail-safe migrazione PostgreSQL 013 (schema version 16):
-- Blocca il rollback se esistono righe storiche protette (auto_dispatch = 0) ancora pendenti,
-- per impedire che tornino eleggibili a un invio automatico accidentale.

BEGIN;

DO $$
DECLARE
    cnt_protected INTEGER;
BEGIN
    SELECT COUNT(*) INTO cnt_protected
    FROM public.medulla_email_outbox
    WHERE auto_dispatch = 0 AND stato IN ('pending', 'retry_wait');

    IF cnt_protected > 0 THEN
        RAISE EXCEPTION 'Rollback 013 bloccato: presenti % righe storiche protette in medulla_email_outbox (auto_dispatch=0). Archiviare o marcare failed prima del rollback.', cnt_protected;
    END IF;
END $$;

DROP INDEX IF EXISTS idx_medulla_email_outbox_dispatch;

ALTER TABLE public.medulla_email_outbox
    DROP COLUMN IF EXISTS auto_dispatch;

DELETE FROM medulla_schema_version WHERE version = 16;

COMMIT;
