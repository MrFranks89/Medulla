-- Migrazione PostgreSQL 013 (schema version 16 — locale, NON applicata online):
-- Protezione strutturale della coda email storica (Bloccante A / Rettifica A).
-- Aggiunge auto_dispatch (1 = eleggibile, 0 = storico non reinviabile automaticamente)
-- ed esegue backfill conservativo a 0 SOLO alla prima applicazione della versione 16,
-- così una eventuale riesecuzione manuale non blocca le nuove email legittime.

BEGIN;

ALTER TABLE public.medulla_email_outbox
    ADD COLUMN IF NOT EXISTS auto_dispatch SMALLINT NOT NULL DEFAULT 1;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM medulla_schema_version WHERE version = 16) THEN
        UPDATE public.medulla_email_outbox
        SET auto_dispatch = 0
        WHERE stato IN ('pending', 'retry_wait');
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_dispatch
    ON public.medulla_email_outbox (auto_dispatch, stato, prossimo_tentativo_il);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (16, '016_email_outbox_auto_dispatch', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
