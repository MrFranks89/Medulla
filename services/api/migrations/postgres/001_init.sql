-- Migrazione DDL iniziale PostgreSQL (Supabase) per Medulla.
-- Traduzione fedele e idempotente delle 11 tabelle medulla_* dallo schema MySQL (versioni 001-004).
-- Esecuzione idempotente:
--   psql "$DATABASE_URL" -f services/api/migrations/postgres/001_init.sql

CREATE TABLE IF NOT EXISTS medulla_schema_version (
    version INTEGER PRIMARY KEY,
    nome VARCHAR(128) NOT NULL,
    applicato_il TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS medulla_utenti (
    user_id VARCHAR(64) PRIMARY KEY,
    email VARCHAR(255) NULL,
    email_norm_hash VARCHAR(64) NULL,
    nome_visualizzato VARCHAR(80) NULL,
    piano VARCHAR(32) NULL,
    limite_corsi INTEGER NULL,
    corsi_extra_referral INTEGER NOT NULL DEFAULT 0,
    codice_referral VARCHAR(32) UNIQUE NULL,
    creato_il TIMESTAMPTZ NOT NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL,
    ultimo_accesso_il TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS medulla_corsi_utente (
    user_id VARCHAR(64) NOT NULL,
    course_id VARCHAR(64) NOT NULL,
    stato VARCHAR(16) NOT NULL,
    tipo VARCHAR(16) NOT NULL DEFAULT 'corso',
    creato_il TIMESTAMPTZ NOT NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (user_id, course_id)
);
CREATE INDEX IF NOT EXISTS idx_medulla_corsi_course ON medulla_corsi_utente (course_id);

CREATE TABLE IF NOT EXISTS medulla_rigenerazioni_corsi (
    user_id VARCHAR(64) NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    rigenerazioni_usate INTEGER NOT NULL DEFAULT 0,
    max_rigenerazioni INTEGER NOT NULL DEFAULT 3,
    creato_il TIMESTAMPTZ NOT NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (user_id, extraction_id)
);

CREATE TABLE IF NOT EXISTS medulla_utenti_eliminati (
    user_id VARCHAR(64) PRIMARY KEY,
    eliminato_il TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS medulla_referral_accrediti (
    invitato_user_id VARCHAR(64) PRIMARY KEY,
    invitante_user_id VARCHAR(64) NOT NULL,
    codice VARCHAR(32) NOT NULL,
    creato_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_ref_invitante ON medulla_referral_accrediti (invitante_user_id);

CREATE TABLE IF NOT EXISTS medulla_referral_log (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invitato_user_id VARCHAR(64) NOT NULL,
    invitante_user_id VARCHAR(64) NULL,
    codice VARCHAR(32) NOT NULL,
    esito VARCHAR(64) NOT NULL,
    segnali TEXT NOT NULL,
    creato_il TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS medulla_email_viste (
    email_norm_hash VARCHAR(64) PRIMARY KEY,
    primo_user_id VARCHAR(64) NOT NULL,
    creato_il TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS medulla_accessi_recenti (
    user_id VARCHAR(64) NOT NULL,
    device_hash VARCHAR(64) NULL,
    ip_hash VARCHAR(64) NULL,
    visto_il TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_accessi_user ON medulla_accessi_recenti (user_id);

CREATE TABLE IF NOT EXISTS medulla_duelli (
    duello_id VARCHAR(64) PRIMARY KEY,
    modalita VARCHAR(32) NOT NULL DEFAULT 'asincrono',
    creatore_id VARCHAR(64) NOT NULL,
    avversario_id VARCHAR(64) NULL,
    codice_invito VARCHAR(32) UNIQUE NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    titolo_corso VARCHAR(255) NOT NULL,
    domande_snapshot TEXT NOT NULL,
    n_domande INTEGER NOT NULL,
    tempo_max_giocata_s INTEGER NOT NULL DEFAULT 900,
    creato_il TIMESTAMPTZ NOT NULL,
    scade_il TIMESTAMPTZ NOT NULL,
    stato_salvato VARCHAR(32) NOT NULL,
    esito_json TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_medulla_duelli_creatore ON medulla_duelli (creatore_id);
CREATE INDEX IF NOT EXISTS idx_medulla_duelli_avversario ON medulla_duelli (avversario_id);

CREATE TABLE IF NOT EXISTS medulla_duelli_giocate (
    duello_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    iniziata_il TIMESTAMPTZ NULL,
    consegnata_il TIMESTAMPTZ NULL,
    risposte_json TEXT NULL,
    corrette INTEGER NULL,
    tempo_totale_ms INTEGER NULL,
    PRIMARY KEY (duello_id, user_id),
    CONSTRAINT fk_medulla_duelli_giocate FOREIGN KEY (duello_id)
        REFERENCES medulla_duelli (duello_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS medulla_ocr_archivio (
    id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    document_id VARCHAR(64) NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    nome_file VARCHAR(255) NOT NULL,
    percorso VARCHAR(512) NOT NULL,
    selezione VARCHAR(255) NOT NULL DEFAULT '',
    creato_il VARCHAR(40) NOT NULL
);

INSERT INTO medulla_schema_version (version, nome, applicato_il) VALUES
    (1, '001_iniziale_tabelle_account_referral_duelli', NOW()),
    (2, '002_rigenerazioni_corsi', NOW()),
    (3, '003_utenti_eliminati', NOW()),
    (4, '004_corsi_utente_tipo', NOW()),
    (5, '005_ocr_archivio', NOW())
ON CONFLICT (version) DO NOTHING;
