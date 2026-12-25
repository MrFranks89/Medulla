"""Migrazione 008: Voucher v2 (Ultra->Pro 5 EUR fissi) e tabella audit_cambi_piano."""
from __future__ import annotations

SQLITE_MIGRAZIONE_008 = """
CREATE TABLE IF NOT EXISTS audit_cambi_piano (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    piano_precedente TEXT NULL,
    piano_nuovo TEXT NOT NULL,
    motivo TEXT NOT NULL,
    transaction_id TEXT NULL,
    evento_webhook_id TEXT NULL,
    dettagli_json TEXT NOT NULL DEFAULT '{}',
    creato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_cambi_piano_user ON audit_cambi_piano(user_id, creato_il);

ALTER TABLE voucher ADD COLUMN source_referral_id TEXT NULL;
ALTER TABLE voucher ADD COLUMN invited_user_id TEXT NULL;
ALTER TABLE voucher ADD COLUMN selected_mode TEXT NULL;
ALTER TABLE voucher ADD COLUMN target_billing_period TEXT NULL;
ALTER TABLE voucher ADD COLUMN reserved_for_payment_id TEXT NULL;
ALTER TABLE voucher ADD COLUMN idempotency_issue_key TEXT NULL;
ALTER TABLE voucher ADD COLUMN idempotency_redeem_key TEXT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_voucher_idemp_issue
    ON voucher(idempotency_issue_key) WHERE idempotency_issue_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_voucher_idemp_redeem
    ON voucher(idempotency_redeem_key) WHERE idempotency_redeem_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_voucher_invited_user ON voucher(invited_user_id);

ALTER TABLE transazioni_acquisto ADD COLUMN billing_period TEXT NULL;
ALTER TABLE transazioni_acquisto ADD COLUMN voucher_mode TEXT NULL;
"""

POSTGRES_MIGRAZIONE_008: list[str] = [
    """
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
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_audit_piano_user ON medulla_audit_cambi_piano (user_id, creato_il)",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS source_referral_id VARCHAR(160) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS invited_user_id VARCHAR(64) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS selected_mode VARCHAR(48) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS target_billing_period VARCHAR(16) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS reserved_for_payment_id VARCHAR(128) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS idempotency_issue_key VARCHAR(160) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN IF NOT EXISTS idempotency_redeem_key VARCHAR(160) NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_voucher_idemp_issue ON medulla_voucher (idempotency_issue_key) WHERE idempotency_issue_key IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_voucher_idemp_redeem ON medulla_voucher (idempotency_redeem_key) WHERE idempotency_redeem_key IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_medulla_voucher_invited ON medulla_voucher (invited_user_id)",
    "ALTER TABLE medulla_transazioni_acquisto ADD COLUMN IF NOT EXISTS billing_period VARCHAR(16) NULL",
    "ALTER TABLE medulla_transazioni_acquisto ADD COLUMN IF NOT EXISTS voucher_mode VARCHAR(48) NULL",
]

MYSQL_MIGRAZIONE_008: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_audit_cambi_piano (
        id INT PRIMARY KEY AUTO_INCREMENT,
        user_id VARCHAR(64) NOT NULL,
        piano_precedente VARCHAR(32) NULL,
        piano_nuovo VARCHAR(32) NOT NULL,
        motivo VARCHAR(64) NOT NULL,
        transaction_id VARCHAR(128) NULL,
        evento_webhook_id VARCHAR(128) NULL,
        dettagli_json TEXT NOT NULL,
        creato_il DATETIME NOT NULL,
        INDEX idx_medulla_audit_piano_user (user_id, creato_il)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    "ALTER TABLE medulla_voucher ADD COLUMN source_referral_id VARCHAR(160) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN invited_user_id VARCHAR(64) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN selected_mode VARCHAR(48) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN target_billing_period VARCHAR(16) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN reserved_for_payment_id VARCHAR(128) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN idempotency_issue_key VARCHAR(160) NULL",
    "ALTER TABLE medulla_voucher ADD COLUMN idempotency_redeem_key VARCHAR(160) NULL",
    "CREATE UNIQUE INDEX idx_medulla_voucher_idemp_issue ON medulla_voucher (idempotency_issue_key)",
    "CREATE UNIQUE INDEX idx_medulla_voucher_idemp_redeem ON medulla_voucher (idempotency_redeem_key)",
    "ALTER TABLE medulla_transazioni_acquisto ADD COLUMN billing_period VARCHAR(16) NULL",
    "ALTER TABLE medulla_transazioni_acquisto ADD COLUMN voucher_mode VARCHAR(48) NULL",
]

TABLE_MAP_008: dict[str, str] = {
    "audit_cambi_piano": "medulla_audit_cambi_piano",
}

TABLE_PK_MAP_008: dict[str, tuple[str, ...]] = {
    "medulla_audit_cambi_piano": ("id",),
}
