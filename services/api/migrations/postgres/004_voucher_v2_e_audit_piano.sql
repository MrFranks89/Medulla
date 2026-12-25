-- Migrazione PostgreSQL 004 (locale, NON applicata online):
-- Voucher v2 (Ultra -> Pro 5,00 EUR fissi, zero 50%) e audit cambi piano (P1 rimborsi/chargeback).

BEGIN;

CREATE TABLE IF NOT EXISTS medulla_audit_cambi_piano (
    id BIGSERIAL PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    piano_precedente VARCHAR(32) NULL,
    piano_nuovo VARCHAR(32) NOT NULL,
    motivo VARCHAR(64) NOT NULL,
    transaction_id VARCHAR(128) NULL,
    evento_webhook_id VARCHAR(128) NULL,
    dettagli_json TEXT NOT NULL DEFAULT '{}',
    creato_il TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_medulla_audit_piano_user
    ON medulla_audit_cambi_piano (user_id, creato_il);

ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS source_referral_id VARCHAR(160) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS invited_user_id VARCHAR(64) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS selected_mode VARCHAR(48) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS target_billing_period VARCHAR(16) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS reserved_for_payment_id VARCHAR(128) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS idempotency_issue_key VARCHAR(160) NULL;
ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS idempotency_redeem_key VARCHAR(160) NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_voucher_idemp_issue
    ON medulla_voucher (idempotency_issue_key)
    WHERE idempotency_issue_key IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_voucher_idemp_redeem
    ON medulla_voucher (idempotency_redeem_key)
    WHERE idempotency_redeem_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_medulla_voucher_invited
    ON medulla_voucher (invited_user_id);

ALTER TABLE medulla_transazioni_acquisto ADD COLUMN IF NOT EXISTS billing_period VARCHAR(16) NULL;
ALTER TABLE medulla_transazioni_acquisto ADD COLUMN IF NOT EXISTS voucher_mode VARCHAR(48) NULL;

COMMIT;
