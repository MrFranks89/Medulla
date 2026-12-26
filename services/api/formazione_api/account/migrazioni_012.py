"""Migrazione 012 (Parte C): tabella inviti (medulla_inviti) e tipo_destinatario 'invitee' su outbox."""
from __future__ import annotations

SQLITE_MIGRAZIONE_012 = """
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS inviti (
    invito_id TEXT PRIMARY KEY,
    invitante_user_id TEXT NOT NULL,
    email_invitata_norm TEXT NULL,
    codice_referral TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    canale TEXT NOT NULL CHECK (canale IN ('email', 'whatsapp')),
    stato TEXT NOT NULL CHECK (stato IN ('pending', 'registered', 'expired', 'cancelled')),
    invitato_user_id TEXT NULL,
    email_stato TEXT NULL CHECK (email_stato IN ('pending', 'sent', 'retry_wait', 'failed', 'not_applicable')),
    email_dedup_key TEXT NULL,
    creato_il TEXT NOT NULL,
    scade_il TEXT NOT NULL,
    registrato_il TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_inviti_email_stato
    ON inviti(email_invitata_norm, stato);
CREATE UNIQUE INDEX IF NOT EXISTS idx_inviti_invitante_email_pending
    ON inviti(invitante_user_id, email_invitata_norm)
    WHERE stato = 'pending' AND email_invitata_norm IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_inviti_invitante_creato
    ON inviti(invitante_user_id, creato_il);

CREATE TABLE email_outbox__v12 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT UNIQUE NOT NULL,
    transaction_id TEXT NOT NULL,
    tipo_destinatario TEXT NOT NULL CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner', 'invitee')),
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

INSERT INTO email_outbox__v12 (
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
ALTER TABLE email_outbox__v12 RENAME TO email_outbox;

CREATE INDEX IF NOT EXISTS idx_email_outbox_stato ON email_outbox(stato, prossimo_tentativo_il);
CREATE INDEX IF NOT EXISTS idx_email_outbox_worker
    ON email_outbox(stato, prossimo_tentativo_il, locked_until);

COMMIT;
"""

POSTGRES_MIGRAZIONE_012: list[str] = [
    """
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
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_inviti_email_stato ON medulla_inviti (email_invitata_norm, stato)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_medulla_inviti_owner_email_pending ON medulla_inviti (invitante_user_id, email_invitata_norm) WHERE stato = 'pending' AND email_invitata_norm IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_medulla_inviti_owner_creato ON medulla_inviti (invitante_user_id, creato_il)",
    """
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
    END $$
    """,
    """
    ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest
    CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner', 'invitee'))
    """,
    "ALTER TABLE public.medulla_inviti ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.medulla_inviti FORCE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.medulla_inviti FROM anon, authenticated",
    "DROP POLICY IF EXISTS deny_all_client_medulla_inviti ON public.medulla_inviti",
    """
    CREATE POLICY deny_all_client_medulla_inviti
    ON public.medulla_inviti
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (false)
    WITH CHECK (false)
    """,
]

MYSQL_MIGRAZIONE_012: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_inviti (
        invito_id VARCHAR(64) PRIMARY KEY,
        invitante_user_id VARCHAR(64) NOT NULL,
        email_invitata_norm VARCHAR(255) NULL,
        codice_referral VARCHAR(32) NOT NULL,
        token_hash VARCHAR(64) UNIQUE NOT NULL,
        canale VARCHAR(16) NOT NULL,
        stato VARCHAR(16) NOT NULL,
        invitato_user_id VARCHAR(64) NULL,
        email_stato VARCHAR(24) NULL,
        email_dedup_key VARCHAR(160) NULL,
        creato_il DATETIME NOT NULL,
        scade_il DATETIME NOT NULL,
        registrato_il DATETIME NULL,
        pending_email_key VARCHAR(255) GENERATED ALWAYS AS (
            CASE WHEN stato = 'pending' THEN email_invitata_norm ELSE NULL END
        ) STORED,
        UNIQUE KEY uq_medulla_inviti_owner_email_pending (invitante_user_id, pending_email_key),
        INDEX idx_medulla_inviti_email_stato (email_invitata_norm, stato),
        INDEX idx_medulla_inviti_owner_creato (invitante_user_id, creato_il)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    "ALTER TABLE medulla_email_outbox DROP CHECK chk_medulla_email_outbox_tipo_dest",
    (
        "ALTER TABLE medulla_email_outbox "
        "ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest "
        "CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner', 'invitee'))"
    ),
]

TABLE_MAP_012: dict[str, str] = {
    "inviti": "medulla_inviti",
}

TABLE_PK_MAP_012: dict[str, tuple[str, ...]] = {
    "medulla_inviti": ("invito_id",),
}
