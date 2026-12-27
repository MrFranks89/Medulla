-- Migrazione PostgreSQL/Supabase 011 (schema version 14 — locale, NON applicata online):
-- Aggiunge metadati storici (target_registrato_il, target_piano) a medulla_eliminazioni_account_job
-- per visualizzare nella tabella admin i tombstone completati senza inventare date di registrazione.

BEGIN;

ALTER TABLE public.medulla_eliminazioni_account_job
    ADD COLUMN IF NOT EXISTS target_registrato_il TIMESTAMPTZ NULL;

ALTER TABLE public.medulla_eliminazioni_account_job
    ADD COLUMN IF NOT EXISTS target_piano VARCHAR(16) NULL;

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (14, '014_eliminazioni_metadati_storici', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
