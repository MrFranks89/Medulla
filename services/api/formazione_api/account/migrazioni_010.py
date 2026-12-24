"""Migrazione 010: allineamento reale constraint voucher v2 ed email_outbox su DB esistenti."""
from __future__ import annotations

SQLITE_MIGRAZIONE_010 = """
BEGIN IMMEDIATE;

CREATE TABLE voucher__new (
    voucher_id TEXT PRIMARY KEY,
    codice TEXT UNIQUE NOT NULL,
    proprietario_user_id TEXT NOT NULL,
    beneficiario_user_id TEXT NULL,
    origine_transaction_id TEXT UNIQUE NOT NULL,
    modalita_uso TEXT NULL CHECK (modalita_uso IN ('ULTRA_NEXT_MONTH_CREDIT', 'PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT')),
    valore_centesimi INTEGER NOT NULL DEFAULT 500 CHECK (valore_centesimi >= 0),
    sconto_percentuale INTEGER NOT NULL DEFAULT 0 CHECK (sconto_percentuale BETWEEN 0 AND 100),
    stato TEXT NOT NULL CHECK (stato IN ('attivo', 'riservato', 'trasferito', 'riscattato', 'revocato', 'scaduto')),
    scade_il TEXT NULL,
    payment_discount_id TEXT NULL,
    creato_il TEXT NOT NULL,
    trasferito_il TEXT NULL,
    riscattato_il TEXT NULL,
    revocato_il TEXT NULL,
    source_referral_id TEXT NULL,
    invited_user_id TEXT NULL,
    selected_mode TEXT NULL,
    target_billing_period TEXT NULL,
    reserved_for_payment_id TEXT NULL,
    idempotency_issue_key TEXT NULL,
    idempotency_redeem_key TEXT NULL
);

INSERT INTO voucher__new (
    voucher_id, codice, proprietario_user_id, beneficiario_user_id, origine_transaction_id,
    modalita_uso, valore_centesimi, sconto_percentuale, stato, scade_il, payment_discount_id,
    creato_il, trasferito_il, riscattato_il, revocato_il,
    source_referral_id, invited_user_id, selected_mode, target_billing_period,
    reserved_for_payment_id, idempotency_issue_key, idempotency_redeem_key
)
SELECT
    voucher_id, codice, proprietario_user_id, beneficiario_user_id, origine_transaction_id,
    CASE
        WHEN modalita_uso = 'sconto_ultra_5eur' THEN 'ULTRA_NEXT_MONTH_CREDIT'
        WHEN modalita_uso = 'regalo_pro_50pct' THEN NULL
        ELSE modalita_uso
    END,
    valore_centesimi,
    CASE WHEN sconto_percentuale = 50 AND modalita_uso = 'regalo_pro_50pct' THEN 0 ELSE sconto_percentuale END,
    stato, scade_il, payment_discount_id,
    creato_il, trasferito_il, riscattato_il, revocato_il,
    source_referral_id, invited_user_id, selected_mode, target_billing_period,
    reserved_for_payment_id, idempotency_issue_key, idempotency_redeem_key
FROM voucher;

DROP TABLE voucher;
ALTER TABLE voucher__new RENAME TO voucher;

CREATE INDEX IF NOT EXISTS idx_voucher_proprietario ON voucher(proprietario_user_id);
CREATE INDEX IF NOT EXISTS idx_voucher_beneficiario ON voucher(beneficiario_user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_voucher_idemp_issue
    ON voucher(idempotency_issue_key) WHERE idempotency_issue_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_voucher_idemp_redeem
    ON voucher(idempotency_redeem_key) WHERE idempotency_redeem_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_voucher_invited_user ON voucher(invited_user_id);

CREATE TABLE email_outbox__new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT UNIQUE NOT NULL,
    transaction_id TEXT NOT NULL,
    tipo_destinatario TEXT NOT NULL CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner')),
    destinatario_email TEXT NOT NULL,
    oggetto TEXT NOT NULL,
    corpo_testo TEXT NOT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('pending', 'sent', 'retry_wait', 'failed')),
    tentativi INTEGER NOT NULL DEFAULT 0,
    max_tentativi INTEGER NOT NULL DEFAULT 5,
    ultimo_errore TEXT NULL,
    prossimo_tentativo_il TEXT NULL,
    creato_il TEXT NOT NULL,
    inviato_il TEXT NULL,
    locked_by TEXT NULL,
    locked_until TEXT NULL
);

INSERT INTO email_outbox__new (
    id, dedup_key, transaction_id, tipo_destinatario, destinatario_email,
    oggetto, corpo_testo, stato, tentativi, max_tentativi,
    ultimo_errore, prossimo_tentativo_il, creato_il, inviato_il,
    locked_by, locked_until
)
SELECT
    id, dedup_key, transaction_id, tipo_destinatario, destinatario_email,
    oggetto, corpo_testo, stato, tentativi, max_tentativi,
    ultimo_errore, prossimo_tentativo_il, creato_il, inviato_il,
    locked_by, locked_until
FROM email_outbox;

DROP TABLE email_outbox;
ALTER TABLE email_outbox__new RENAME TO email_outbox;

CREATE INDEX IF NOT EXISTS idx_email_outbox_stato ON email_outbox(stato, prossimo_tentativo_il);
CREATE INDEX IF NOT EXISTS idx_email_outbox_worker
    ON email_outbox(stato, prossimo_tentativo_il, locked_until);

COMMIT;
"""

POSTGRES_MIGRAZIONE_010: list[str] = [
    """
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
    END $$
    """,
    "ALTER TABLE medulla_voucher ALTER COLUMN sconto_percentuale SET DEFAULT 0",
    "UPDATE medulla_voucher SET modalita_uso = 'ULTRA_NEXT_MONTH_CREDIT' WHERE modalita_uso = 'sconto_ultra_5eur'",
    "UPDATE medulla_voucher SET modalita_uso = NULL, sconto_percentuale = 0 WHERE modalita_uso = 'regalo_pro_50pct'",
    """
    ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_modalita_uso
    CHECK (modalita_uso IN ('ULTRA_NEXT_MONTH_CREDIT', 'PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT'))
    """,
    """
    ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_stato
    CHECK (stato IN ('attivo', 'riservato', 'trasferito', 'riscattato', 'revocato', 'scaduto'))
    """,
    """
    ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest
    CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner'))
    """,
]

MYSQL_MIGRAZIONE_010: list[str] = [
    "ALTER TABLE medulla_voucher MODIFY COLUMN sconto_percentuale INT NOT NULL DEFAULT 0",
    "UPDATE medulla_voucher SET modalita_uso = 'ULTRA_NEXT_MONTH_CREDIT' WHERE modalita_uso = 'sconto_ultra_5eur'",
    "UPDATE medulla_voucher SET modalita_uso = NULL, sconto_percentuale = 0 WHERE modalita_uso = 'regalo_pro_50pct'",
]
