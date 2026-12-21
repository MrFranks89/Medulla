-- Migrazione DDL iniziale MySQL per Medulla (Aruba / produzione).
-- Tabelle InnoDB utf8mb4 con prefisso medulla_ per coesistere senza collisioni
-- con eventuali tabelle esistenti sullo stesso database (es. M_Anag, M_corsi).
-- Esecuzione idempotente:
--   mysql -h "$MYSQL_HOST" -u "$MYSQL_USER" -p "$MYSQL_DB" < services/api/migrations/mysql/001_init.sql

CREATE TABLE IF NOT EXISTS medulla_schema_version (
    version INT PRIMARY KEY,
    nome VARCHAR(128) NOT NULL,
    applicato_il DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_utenti (
    user_id VARCHAR(64) PRIMARY KEY,
    email VARCHAR(255) NULL,
    email_norm_hash VARCHAR(64) NULL,
    nome_visualizzato VARCHAR(80) NULL,
    piano VARCHAR(32) NULL,
    limite_corsi INT NULL,
    corsi_extra_referral INT NOT NULL DEFAULT 0,
    codice_referral VARCHAR(32) UNIQUE NULL,
    creato_il DATETIME NOT NULL,
    aggiornato_il DATETIME NOT NULL,
    ultimo_accesso_il DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_corsi_utente (
    user_id VARCHAR(64) NOT NULL,
    course_id VARCHAR(64) NOT NULL,
    stato VARCHAR(16) NOT NULL,
    tipo VARCHAR(16) NOT NULL DEFAULT 'corso',
    creato_il DATETIME NOT NULL,
    aggiornato_il DATETIME NOT NULL,
    PRIMARY KEY (user_id, course_id),
    INDEX idx_medulla_corsi_course (course_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_rigenerazioni_corsi (
    user_id VARCHAR(64) NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    rigenerazioni_usate INT NOT NULL DEFAULT 0,
    max_rigenerazioni INT NOT NULL DEFAULT 3,
    creato_il DATETIME NOT NULL,
    aggiornato_il DATETIME NOT NULL,
    PRIMARY KEY (user_id, extraction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_utenti_eliminati (
    user_id VARCHAR(64) PRIMARY KEY,
    eliminato_il DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_referral_accrediti (
    invitato_user_id VARCHAR(64) PRIMARY KEY,
    invitante_user_id VARCHAR(64) NOT NULL,
    codice VARCHAR(32) NOT NULL,
    creato_il DATETIME NOT NULL,
    INDEX idx_medulla_ref_invitante (invitante_user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_referral_log (
    id INT PRIMARY KEY AUTO_INCREMENT,
    invitato_user_id VARCHAR(64) NOT NULL,
    invitante_user_id VARCHAR(64) NULL,
    codice VARCHAR(32) NOT NULL,
    esito VARCHAR(64) NOT NULL,
    segnali TEXT NOT NULL,
    creato_il DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_email_viste (
    email_norm_hash VARCHAR(64) PRIMARY KEY,
    primo_user_id VARCHAR(64) NOT NULL,
    creato_il DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_accessi_recenti (
    user_id VARCHAR(64) NOT NULL,
    device_hash VARCHAR(64) NULL,
    ip_hash VARCHAR(64) NULL,
    visto_il DATETIME NOT NULL,
    INDEX idx_medulla_accessi_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_duelli (
    duello_id VARCHAR(64) PRIMARY KEY,
    modalita VARCHAR(32) NOT NULL DEFAULT 'asincrono',
    creatore_id VARCHAR(64) NOT NULL,
    avversario_id VARCHAR(64) NULL,
    codice_invito VARCHAR(32) UNIQUE NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    titolo_corso VARCHAR(255) NOT NULL,
    domande_snapshot LONGTEXT NOT NULL,
    n_domande INT NOT NULL,
    tempo_max_giocata_s INT NOT NULL DEFAULT 900,
    creato_il DATETIME NOT NULL,
    scade_il DATETIME NOT NULL,
    stato_salvato VARCHAR(32) NOT NULL,
    esito_json LONGTEXT NULL,
    INDEX idx_medulla_duelli_creatore (creatore_id),
    INDEX idx_medulla_duelli_avversario (avversario_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_duelli_giocate (
    duello_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    iniziata_il DATETIME NULL,
    consegnata_il DATETIME NULL,
    risposte_json LONGTEXT NULL,
    corrette INT NULL,
    tempo_totale_ms INT NULL,
    PRIMARY KEY (duello_id, user_id),
    CONSTRAINT fk_medulla_duelli_giocate FOREIGN KEY (duello_id)
        REFERENCES medulla_duelli(duello_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS medulla_ocr_archivio (
    id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    document_id VARCHAR(64) NOT NULL,
    extraction_id VARCHAR(64) NOT NULL,
    nome_file VARCHAR(255) NOT NULL,
    percorso VARCHAR(512) NOT NULL,
    selezione VARCHAR(255) NOT NULL DEFAULT '',
    creato_il VARCHAR(40) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO medulla_schema_version (version, nome, applicato_il) VALUES
    (1, '001_iniziale_tabelle_account_referral_duelli', UTC_TIMESTAMP()),
    (2, '002_rigenerazioni_corsi', UTC_TIMESTAMP()),
    (3, '003_utenti_eliminati', UTC_TIMESTAMP()),
    (4, '004_corsi_utente_tipo', UTC_TIMESTAMP()),
    (5, '005_ocr_archivio', UTC_TIMESTAMP());
