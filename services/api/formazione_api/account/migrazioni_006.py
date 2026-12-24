"""Migrazione 006: persistenza oggetti, quote mensili, voucher, transazioni e outbox email."""
from __future__ import annotations

SQLITE_MIGRAZIONE_006 = """
CREATE TABLE IF NOT EXISTS storage_oggetti (
    object_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    suffix TEXT NOT NULL,
    kind TEXT NULL,
    document_id TEXT NULL,
    nome_file TEXT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_storage_oggetti_user_res ON storage_oggetti(user_id, resource_id);
CREATE INDEX IF NOT EXISTS idx_storage_oggetti_user_suf ON storage_oggetti(user_id, suffix);

CREATE TABLE IF NOT EXISTS quote_mensili (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    periodo_mese TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    tipo_evento TEXT NOT NULL CHECK (tipo_evento IN ('upload_base', 'corso_pro', 'corso_ultra', 'estrazione')),
    creato_il TEXT NOT NULL,
    UNIQUE (user_id, periodo_mese, resource_id)
);
CREATE INDEX IF NOT EXISTS idx_quote_mensili_user_mese ON quote_mensili(user_id, periodo_mese);

CREATE TABLE IF NOT EXISTS quiz_utilizzo_mensile (
    user_id TEXT NOT NULL,
    periodo_mese TEXT NOT NULL,
    quiz_usati INTEGER NOT NULL DEFAULT 0 CHECK (quiz_usati >= 0),
    aggiornato_il TEXT NOT NULL,
    PRIMARY KEY (user_id, periodo_mese)
);

CREATE TABLE IF NOT EXISTS transazioni_acquisto (
    transaction_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    piano TEXT NOT NULL CHECK (piano IN ('pro', 'ultra')),
    stato TEXT NOT NULL CHECK (stato IN ('pending', 'completed', 'failed', 'cancelled', 'refunded')),
    importo_listino_centesimi INTEGER NOT NULL CHECK (importo_listino_centesimi >= 0),
    sconto_centesimi INTEGER NOT NULL DEFAULT 0 CHECK (sconto_centesimi >= 0),
    importo_finale_centesimi INTEGER NOT NULL CHECK (importo_finale_centesimi >= 0),
    valuta TEXT NOT NULL DEFAULT 'EUR',
    voucher_id TEXT NULL,
    provider TEXT NOT NULL DEFAULT 'mock',
    evento_webhook_id TEXT UNIQUE NULL,
    periodo_mesi INTEGER NOT NULL DEFAULT 1 CHECK (periodo_mesi >= 1),
    creato_il TEXT NOT NULL,
    completato_il TEXT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transazioni_user ON transazioni_acquisto(user_id);

CREATE TABLE IF NOT EXISTS voucher (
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
    revocato_il TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_voucher_proprietario ON voucher(proprietario_user_id);
CREATE INDEX IF NOT EXISTS idx_voucher_beneficiario ON voucher(beneficiario_user_id);

CREATE TABLE IF NOT EXISTS voucher_eventi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id TEXT NOT NULL,
    tipo_evento TEXT NOT NULL,
    attore_user_id TEXT NULL,
    dettagli_json TEXT NOT NULL DEFAULT '{}',
    creato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_voucher_eventi_vid ON voucher_eventi(voucher_id);

CREATE TABLE IF NOT EXISTS email_outbox (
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
    inviato_il TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_email_outbox_stato ON email_outbox(stato, prossimo_tentativo_il);
"""

POSTGRES_MIGRAZIONE_006: list[str] = [
    """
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
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_storage_user_res ON medulla_storage_oggetti (user_id, resource_id)",
    "CREATE INDEX IF NOT EXISTS idx_medulla_storage_user_suf ON medulla_storage_oggetti (user_id, suffix)",
    """
    CREATE TABLE IF NOT EXISTS medulla_quote_mensili (
        id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        periodo_mese VARCHAR(7) NOT NULL,
        resource_id VARCHAR(64) NOT NULL,
        tipo_evento VARCHAR(32) NOT NULL,
        creato_il TIMESTAMPTZ NOT NULL,
        CONSTRAINT uq_medulla_quote_user_mese_res UNIQUE (user_id, periodo_mese, resource_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_quote_user_mese ON medulla_quote_mensili (user_id, periodo_mese)",
    """
    CREATE TABLE IF NOT EXISTS medulla_quiz_utilizzo_mensile (
        user_id VARCHAR(64) NOT NULL,
        periodo_mese VARCHAR(7) NOT NULL,
        quiz_usati INTEGER NOT NULL DEFAULT 0,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (user_id, periodo_mese)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_transazioni_acquisto (
        transaction_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        piano VARCHAR(16) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        importo_listino_centesimi INTEGER NOT NULL,
        sconto_centesimi INTEGER NOT NULL DEFAULT 0,
        importo_finale_centesimi INTEGER NOT NULL,
        valuta VARCHAR(8) NOT NULL DEFAULT 'EUR',
        voucher_id VARCHAR(64) NULL,
        provider VARCHAR(32) NOT NULL DEFAULT 'mock',
        evento_webhook_id VARCHAR(128) UNIQUE NULL,
        periodo_mesi INTEGER NOT NULL DEFAULT 1,
        creato_il TIMESTAMPTZ NOT NULL,
        completato_il TIMESTAMPTZ NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_tx_user ON medulla_transazioni_acquisto (user_id)",
    """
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
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_voucher_owner ON medulla_voucher (proprietario_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_medulla_voucher_ben ON medulla_voucher (beneficiario_user_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_voucher_eventi (
        id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        voucher_id VARCHAR(64) NOT NULL,
        tipo_evento VARCHAR(64) NOT NULL,
        attore_user_id VARCHAR(64) NULL,
        dettagli_json TEXT NOT NULL DEFAULT '{}',
        creato_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_voucher_ev_vid ON medulla_voucher_eventi (voucher_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_email_outbox (
        id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        dedup_key VARCHAR(160) UNIQUE NOT NULL,
        transaction_id VARCHAR(128) NOT NULL,
        tipo_destinatario VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_email_outbox_tipo_dest CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner')),
        destinatario_email VARCHAR(255) NOT NULL,
        oggetto VARCHAR(255) NOT NULL,
        corpo_testo TEXT NOT NULL,
        stato VARCHAR(16) NOT NULL,
        tentativi INTEGER NOT NULL DEFAULT 0,
        max_tentativi INTEGER NOT NULL DEFAULT 5,
        ultimo_errore TEXT NULL,
        prossimo_tentativo_il TIMESTAMPTZ NULL,
        creato_il TIMESTAMPTZ NOT NULL,
        inviato_il TIMESTAMPTZ NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_stato ON medulla_email_outbox (stato, prossimo_tentativo_il)",
]

MYSQL_MIGRAZIONE_006: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_storage_oggetti (
        object_key VARCHAR(255) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        resource_id VARCHAR(64) NOT NULL,
        suffix VARCHAR(64) NOT NULL,
        kind VARCHAR(32) NULL,
        document_id VARCHAR(64) NULL,
        nome_file VARCHAR(255) NULL,
        size_bytes INT NOT NULL DEFAULT 0,
        sha256 VARCHAR(64) NOT NULL DEFAULT '',
        creato_il DATETIME NOT NULL,
        aggiornato_il DATETIME NOT NULL,
        INDEX idx_medulla_storage_user_res (user_id, resource_id),
        INDEX idx_medulla_storage_user_suf (user_id, suffix)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_quote_mensili (
        id INT PRIMARY KEY AUTO_INCREMENT,
        user_id VARCHAR(64) NOT NULL,
        periodo_mese VARCHAR(7) NOT NULL,
        resource_id VARCHAR(64) NOT NULL,
        tipo_evento VARCHAR(32) NOT NULL,
        creato_il DATETIME NOT NULL,
        UNIQUE (user_id, periodo_mese, resource_id),
        INDEX idx_medulla_quote_user_mese (user_id, periodo_mese)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_quiz_utilizzo_mensile (
        user_id VARCHAR(64) NOT NULL,
        periodo_mese VARCHAR(7) NOT NULL,
        quiz_usati INT NOT NULL DEFAULT 0,
        aggiornato_il DATETIME NOT NULL,
        PRIMARY KEY (user_id, periodo_mese)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_transazioni_acquisto (
        transaction_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(64) NOT NULL,
        piano VARCHAR(16) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        importo_listino_centesimi INT NOT NULL,
        sconto_centesimi INT NOT NULL DEFAULT 0,
        importo_finale_centesimi INT NOT NULL,
        valuta VARCHAR(8) NOT NULL DEFAULT 'EUR',
        voucher_id VARCHAR(64) NULL,
        provider VARCHAR(32) NOT NULL DEFAULT 'mock',
        evento_webhook_id VARCHAR(128) UNIQUE NULL,
        periodo_mesi INT NOT NULL DEFAULT 1,
        creato_il DATETIME NOT NULL,
        completato_il DATETIME NULL,
        aggiornato_il DATETIME NOT NULL,
        INDEX idx_medulla_tx_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_voucher (
        voucher_id VARCHAR(64) PRIMARY KEY,
        codice VARCHAR(64) UNIQUE NOT NULL,
        proprietario_user_id VARCHAR(64) NOT NULL,
        beneficiario_user_id VARCHAR(64) NULL,
        origine_transaction_id VARCHAR(128) UNIQUE NOT NULL,
        modalita_uso VARCHAR(32) NULL,
        valore_centesimi INT NOT NULL DEFAULT 500,
        sconto_percentuale INT NOT NULL DEFAULT 0,
        stato VARCHAR(16) NOT NULL,
        scade_il DATETIME NULL,
        payment_discount_id VARCHAR(128) NULL,
        creato_il DATETIME NOT NULL,
        trasferito_il DATETIME NULL,
        riscattato_il DATETIME NULL,
        revocato_il DATETIME NULL,
        INDEX idx_medulla_voucher_owner (proprietario_user_id),
        INDEX idx_medulla_voucher_ben (beneficiario_user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_voucher_eventi (
        id INT PRIMARY KEY AUTO_INCREMENT,
        voucher_id VARCHAR(64) NOT NULL,
        tipo_evento VARCHAR(64) NOT NULL,
        attore_user_id VARCHAR(64) NULL,
        dettagli_json TEXT NOT NULL,
        creato_il DATETIME NOT NULL,
        INDEX idx_medulla_voucher_ev_vid (voucher_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_email_outbox (
        id INT PRIMARY KEY AUTO_INCREMENT,
        dedup_key VARCHAR(160) UNIQUE NOT NULL,
        transaction_id VARCHAR(128) NOT NULL,
        tipo_destinatario VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_email_outbox_tipo_dest CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner')),
        destinatario_email VARCHAR(255) NOT NULL,
        oggetto VARCHAR(255) NOT NULL,
        corpo_testo TEXT NOT NULL,
        stato VARCHAR(16) NOT NULL,
        tentativi INT NOT NULL DEFAULT 0,
        max_tentativi INT NOT NULL DEFAULT 5,
        ultimo_errore TEXT NULL,
        prossimo_tentativo_il DATETIME NULL,
        creato_il DATETIME NOT NULL,
        inviato_il DATETIME NULL,
        INDEX idx_medulla_email_outbox_stato (stato, prossimo_tentativo_il)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

TABLE_MAP_006: dict[str, str] = {
    "storage_oggetti": "medulla_storage_oggetti",
    "quote_mensili": "medulla_quote_mensili",
    "quiz_utilizzo_mensile": "medulla_quiz_utilizzo_mensile",
    "transazioni_acquisto": "medulla_transazioni_acquisto",
    "voucher": "medulla_voucher",
    "voucher_eventi": "medulla_voucher_eventi",
    "email_outbox": "medulla_email_outbox",
}

TABLE_PK_MAP_006: dict[str, tuple[str, ...]] = {
    "medulla_storage_oggetti": ("object_key",),
    "medulla_quiz_utilizzo_mensile": ("user_id", "periodo_mese"),
    "medulla_transazioni_acquisto": ("transaction_id",),
    "medulla_voucher": ("voucher_id",),
}
