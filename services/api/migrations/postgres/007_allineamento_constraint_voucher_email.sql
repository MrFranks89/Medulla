-- Migrazione PostgreSQL 007 (schema version 10 — locale, NON applicata online):
-- Allinea in modo sicuro e idempotente i CHECK constraint su medulla_voucher e medulla_email_outbox
-- per database già creati con lo schema 002 legacy (modalità 50%, stato senza 'riservato',
-- tipo_destinatario senza 'voucher_owner', sconto_percentuale DEFAULT 50).

BEGIN;

DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'medulla_voucher'::regclass
          AND c.contype = 'c'
          AND (
              pg_get_constraintdef(c.oid) ILIKE '%modalita_uso%'
              OR pg_get_constraintdef(c.oid) ILIKE '%stato%'
          )
    LOOP
        EXECUTE format('ALTER TABLE medulla_voucher DROP CONSTRAINT IF EXISTS %I', r.conname);
    END LOOP;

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

ALTER TABLE medulla_voucher
    ALTER COLUMN sconto_percentuale SET DEFAULT 0;

UPDATE medulla_voucher
SET modalita_uso = 'ULTRA_NEXT_MONTH_CREDIT'
WHERE modalita_uso = 'sconto_ultra_5eur';

UPDATE medulla_voucher
SET modalita_uso = NULL, sconto_percentuale = 0
WHERE modalita_uso = 'regalo_pro_50pct';

ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_modalita_uso
    CHECK (modalita_uso IN ('ULTRA_NEXT_MONTH_CREDIT', 'PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT'));

ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_stato
    CHECK (stato IN ('attivo', 'riservato', 'trasferito', 'riscattato', 'revocato', 'scaduto'));

ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest
    CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner'));

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (10, '010_allineamento_constraint_voucher_email', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
