-- Migrazione PostgreSQL/Supabase 009 (schema version 12 — locale, NON applicata online):
-- Parte C: tabella medulla_inviti per inviti WhatsApp/Email collegati alla futura registrazione,
-- aggiornamento CHECK medulla_email_outbox ('invitee') e protezione RLS forzata + revoche.

BEGIN;

CREATE TABLE IF NOT EXISTS medulla_inviti (
    invito_id VARCHAR(64) PRIMARY KEY,
    invitante_user_id VARCHAR(64) NOT NULL,
    email_invitata_norm VARCHAR(255) NULL,
    codice_referral VARCHAR(32) NOT NULL,
    token_hash VARCHAR(64) UNIQUE NOT NULL,
    canale VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_inviti_canale CHECK (canale IN ('email', 'whatsapp')),
    stato VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_inviti_stato CHECK (stato IN ('pending', 'registered', 'expired', 'cancelled')),
    invitato_user_id VARCHAR(64) NULL,
    email_stato VARCHAR(24) NULL CONSTRAINT chk_medulla_inviti_email_stato CHECK (email_stato IN ('pending', 'sent', 'retry_wait', 'failed', 'not_applicable')),
    email_dedup_key VARCHAR(160) NULL,
    creato_il TIMESTAMPTZ NOT NULL,
    scade_il TIMESTAMPTZ NOT NULL,
    registrato_il TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_medulla_inviti_email_stato
    ON medulla_inviti (email_invitata_norm, stato);

CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_inviti_owner_email_pending
    ON medulla_inviti (invitante_user_id, email_invitata_norm)
    WHERE stato = 'pending' AND email_invitata_norm IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_medulla_inviti_owner_creato
    ON medulla_inviti (invitante_user_id, creato_il);

DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'medulla_email_outbox'::regclass
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%tipo_destinatario%'
    LOOP
        EXECUTE format('ALTER TABLE medulla_email_outbox DROP CONSTRAINT IF EXISTS %I', r.conname);
    END LOOP;
END $$;

ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest
    CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner', 'invitee'));

-- RLS forzata, revoca privilegi e policy restrittiva su public.medulla_inviti
ALTER TABLE public.medulla_inviti ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.medulla_inviti FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.medulla_inviti FROM anon, authenticated;
DROP POLICY IF EXISTS deny_all_client_medulla_inviti ON public.medulla_inviti;
CREATE POLICY deny_all_client_medulla_inviti
    ON public.medulla_inviti
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (false)
    WITH CHECK (false);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (12, '012_inviti_referral_e_outbox_invitee', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
