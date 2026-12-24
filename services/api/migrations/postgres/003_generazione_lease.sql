-- Migrazione 003 (schema version 7) PostgreSQL/Supabase — Medulla
-- STATO: PREDISPOSTA IN LOCALE, NON APPLICATA ONLINE (richiede autorizzazione esplicita).
-- Contenuto: tabella medulla_generazione_lease per coordinamento concorrenza multi-istanza (B4).

BEGIN;

CREATE TABLE IF NOT EXISTS medulla_generazione_lease (
    lease_key VARCHAR(160) PRIMARY KEY,
    owner_token VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    stato VARCHAR(16) NOT NULL DEFAULT 'running',
    creato_il TIMESTAMPTZ NOT NULL,
    scade_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_gen_lease_scade ON medulla_generazione_lease (scade_il);
CREATE INDEX IF NOT EXISTS idx_medulla_gen_lease_owner ON medulla_generazione_lease (owner_token);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (7, '007_generazione_lease', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
