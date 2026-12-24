-- Rollback migrazione PostgreSQL 004 (NON eseguito online)
BEGIN;

DROP INDEX IF EXISTS idx_medulla_voucher_idemp_issue;
DROP INDEX IF EXISTS idx_medulla_voucher_idemp_redeem;
DROP INDEX IF EXISTS idx_medulla_voucher_invited;

ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS source_referral_id;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS invited_user_id;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS selected_mode;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS target_billing_period;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS reserved_for_payment_id;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS idempotency_issue_key;
ALTER TABLE medulla_voucher DROP COLUMN IF EXISTS idempotency_redeem_key;

ALTER TABLE medulla_transazioni_acquisto DROP COLUMN IF EXISTS billing_period;
ALTER TABLE medulla_transazioni_acquisto DROP COLUMN IF EXISTS voucher_mode;

DROP TABLE IF EXISTS medulla_audit_cambi_piano;

COMMIT;
