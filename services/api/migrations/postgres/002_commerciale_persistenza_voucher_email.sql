-- Migrazione 002 (schema version 6) PostgreSQL/Supabase — Medulla
-- STATO: PREDISPOSTA IN LOCALE, NON APPLICATA ONLINE (richiede autorizzazione esplicita).
-- Contenuto: persistenza oggetti, quote mensili Base/Pro/Ultra, utilizzo quiz Base,
-- transazioni acquisto, voucher Ultra/Pro, audit immutabile voucher, outbox email.
-- Compatibile con account esistenti (piano NULL => default 'base') e con referral esistente.

BEGIN;

CREATE TABLE IF NOT EXISTS medulla_storage_oggetti (
    object_key VARCHAR(255) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    resource_id VARCHAR(64) NOT NULL,
    suffix VARCHAR(64) NOT NULL,
    kind VARCHAR(32) NULL,
    document_id VARCHAR(64) NULL,
    nome_file VARCHAR(255) NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    sha256 VARCHAR(64) NOT NULL DEFAULT '',
    creato_il TIMESTAMPTZ NOT NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_storage_user_res ON medulla_storage_oggetti (user_id, resource_id);
CREATE INDEX IF NOT EXISTS idx_medulla_storage_user_suf ON medulla_storage_oggetti (user_id, suffix);

CREATE TABLE IF NOT EXISTS medulla_quote_mensili (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    periodo_mese VARCHAR(7) NOT NULL,
    resource_id VARCHAR(64) NOT NULL,
    tipo_evento VARCHAR(32) NOT NULL CHECK (tipo_evento IN ('upload_base', 'corso_pro', 'corso_ultra', 'estrazione')),
    creato_il TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_medulla_quote_user_mese_res UNIQUE (user_id, periodo_mese, resource_id)
);
CREATE INDEX IF NOT EXISTS idx_medulla_quote_user_mese ON medulla_quote_mensili (user_id, periodo_mese);

CREATE TABLE IF NOT EXISTS medulla_quiz_utilizzo_mensile (
    user_id VARCHAR(64) NOT NULL,
    periodo_mese VARCHAR(7) NOT NULL,
    quiz_usati INTEGER NOT NULL DEFAULT 0 CHECK (quiz_usati >= 0),
    aggiornato_il TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (user_id, periodo_mese)
);

CREATE TABLE IF NOT EXISTS medulla_transazioni_acquisto (
    transaction_id VARCHAR(128) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    piano VARCHAR(16) NOT NULL CHECK (piano IN ('pro', 'ultra')),
    stato VARCHAR(16) NOT NULL CHECK (stato IN ('pending', 'completed', 'failed', 'cancelled', 'refunded')),
    importo_listino_centesimi INTEGER NOT NULL CHECK (importo_listino_centesimi >= 0),
    sconto_centesimi INTEGER NOT NULL DEFAULT 0 CHECK (sconto_centesimi >= 0),
    importo_finale_centesimi INTEGER NOT NULL CHECK (importo_finale_centesimi >= 0),
    valuta VARCHAR(8) NOT NULL DEFAULT 'EUR',
    voucher_id VARCHAR(64) NULL,
    provider VARCHAR(32) NOT NULL DEFAULT 'mock',
    evento_webhook_id VARCHAR(128) UNIQUE NULL,
    periodo_mesi INTEGER NOT NULL DEFAULT 1 CHECK (periodo_mesi >= 1),
    creato_il TIMESTAMPTZ NOT NULL,
    completato_il TIMESTAMPTZ NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_tx_user ON medulla_transazioni_acquisto (user_id);

CREATE TABLE IF NOT EXISTS medulla_voucher (
    voucher_id VARCHAR(64) PRIMARY KEY,
    codice VARCHAR(64) UNIQUE NOT NULL,
    proprietario_user_id VARCHAR(64) NOT NULL,
    beneficiario_user_id VARCHAR(64) NULL,
    origine_transaction_id VARCHAR(128) UNIQUE NOT NULL,
    modalita_uso VARCHAR(32) NULL CONSTRAINT chk_medulla_voucher_modalita_uso CHECK (modalita_uso IN ('ULTRA_NEXT_MONTH_CREDIT', 'PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT')),
    valore_centesimi INTEGER NOT NULL DEFAULT 500 CHECK (valore_centesimi >= 0),
    sconto_percentuale INTEGER NOT NULL DEFAULT 0 CHECK (sconto_percentuale BETWEEN 0 AND 100),
    stato VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_voucher_stato CHECK (stato IN ('attivo', 'riservato', 'trasferito', 'riscattato', 'revocato', 'scaduto')),
    scade_il TIMESTAMPTZ NULL,
    payment_discount_id VARCHAR(128) NULL,
    creato_il TIMESTAMPTZ NOT NULL,
    trasferito_il TIMESTAMPTZ NULL,
    riscattato_il TIMESTAMPTZ NULL,
    revocato_il TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_voucher_owner ON medulla_voucher (proprietario_user_id);
CREATE INDEX IF NOT EXISTS idx_medulla_voucher_ben ON medulla_voucher (beneficiario_user_id);

CREATE TABLE IF NOT EXISTS medulla_voucher_eventi (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    voucher_id VARCHAR(64) NOT NULL,
    tipo_evento VARCHAR(64) NOT NULL,
    attore_user_id VARCHAR(64) NULL,
    dettagli_json TEXT NOT NULL DEFAULT '{}',
    creato_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_voucher_ev_vid ON medulla_voucher_eventi (voucher_id);

CREATE TABLE IF NOT EXISTS medulla_email_outbox (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dedup_key VARCHAR(160) UNIQUE NOT NULL,
    transaction_id VARCHAR(128) NOT NULL,
    tipo_destinatario VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_email_outbox_tipo_dest CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner')),
    destinatario_email VARCHAR(255) NOT NULL,
    oggetto VARCHAR(255) NOT NULL,
    corpo_testo TEXT NOT NULL,
    stato VARCHAR(16) NOT NULL CHECK (stato IN ('pending', 'sent', 'retry_wait', 'failed')),
    tentativi INTEGER NOT NULL DEFAULT 0,
    max_tentativi INTEGER NOT NULL DEFAULT 5,
    ultimo_errore TEXT NULL,
    prossimo_tentativo_il TIMESTAMPTZ NULL,
    creato_il TIMESTAMPTZ NOT NULL,
    inviato_il TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_stato ON medulla_email_outbox (stato, prossimo_tentativo_il);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (6, '006_commerciale_persistenza_voucher_email', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
