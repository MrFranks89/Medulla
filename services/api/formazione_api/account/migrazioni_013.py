"""Migrazione 013: ruoli_admin, audit_admin append-only ed eliminazioni_account_job."""
from __future__ import annotations

SQLITE_MIGRAZIONE_013 = """
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS ruoli_admin (
    user_id TEXT PRIMARY KEY,
    email_norm TEXT NOT NULL,
    attivo INTEGER NOT NULL DEFAULT 1 CHECK (attivo IN (0, 1)),
    concesso_da_user_id TEXT NULL,
    concesso_da_email TEXT NULL,
    concesso_il TEXT NOT NULL,
    revocato_da_user_id TEXT NULL,
    revocato_il TEXT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ruoli_admin_attivo ON ruoli_admin(attivo, user_id);

CREATE TABLE IF NOT EXISTS audit_admin (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    azione TEXT NOT NULL CHECK (azione IN (
        'plan_change', 'admin_grant', 'admin_revoke',
        'user_delete_start', 'user_delete_complete', 'user_delete_failed'
    )),
    target_user_id TEXT NOT NULL,
    target_email_norm TEXT NULL,
    attore_user_id TEXT NOT NULL,
    attore_email TEXT NULL,
    piano_precedente TEXT NULL,
    piano_nuovo TEXT NULL,
    motivo TEXT NOT NULL DEFAULT 'admin_manual',
    dettagli_json TEXT NOT NULL DEFAULT '{}',
    creato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_admin_target ON audit_admin(target_user_id, creato_il);

CREATE TABLE IF NOT EXISTS eliminazioni_account_job (
    user_id TEXT PRIMARY KEY,
    target_email_norm TEXT NOT NULL,
    richiesto_da_user_id TEXT NOT NULL,
    richiesto_da_email TEXT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('in_progress', 'completed', 'failed')),
    step_db_done INTEGER NOT NULL DEFAULT 0 CHECK (step_db_done IN (0, 1)),
    step_storage_done INTEGER NOT NULL DEFAULT 0 CHECK (step_storage_done IN (0, 1)),
    step_auth_done INTEGER NOT NULL DEFAULT 0 CHECK (step_auth_done IN (0, 1)),
    ultimo_errore TEXT NULL,
    tentativi INTEGER NOT NULL DEFAULT 1 CHECK (tentativi >= 1),
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL,
    completato_il TEXT NULL
);

COMMIT;
"""

POSTGRES_MIGRAZIONE_013: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_ruoli_admin (
        user_id VARCHAR(64) PRIMARY KEY,
        email_norm VARCHAR(255) NOT NULL,
        attivo INTEGER NOT NULL DEFAULT 1 CONSTRAINT chk_medulla_ruoli_admin_attivo CHECK (attivo IN (0, 1)),
        concesso_da_user_id VARCHAR(64) NULL,
        concesso_da_email VARCHAR(255) NULL,
        concesso_il TIMESTAMPTZ NOT NULL,
        revocato_da_user_id VARCHAR(64) NULL,
        revocato_il TIMESTAMPTZ NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_ruoli_admin_attivo ON medulla_ruoli_admin (attivo, user_id)",
    """
    CREATE TABLE IF NOT EXISTS medulla_audit_admin (
        id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        azione VARCHAR(32) NOT NULL CONSTRAINT chk_medulla_audit_admin_azione CHECK (azione IN (
            'plan_change', 'admin_grant', 'admin_revoke',
            'user_delete_start', 'user_delete_complete', 'user_delete_failed'
        )),
        target_user_id VARCHAR(64) NOT NULL,
        target_email_norm VARCHAR(255) NULL,
        attore_user_id VARCHAR(64) NOT NULL,
        attore_email VARCHAR(255) NULL,
        piano_precedente VARCHAR(16) NULL,
        piano_nuovo VARCHAR(16) NULL,
        motivo VARCHAR(64) NOT NULL DEFAULT 'admin_manual',
        dettagli_json TEXT NOT NULL DEFAULT '{}',
        creato_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_audit_admin_target ON medulla_audit_admin (target_user_id, creato_il)",
    """
    CREATE TABLE IF NOT EXISTS medulla_eliminazioni_account_job (
        user_id VARCHAR(64) PRIMARY KEY,
        target_email_norm VARCHAR(255) NOT NULL,
        richiesto_da_user_id VARCHAR(64) NOT NULL,
        richiesto_da_email VARCHAR(255) NULL,
        stato VARCHAR(16) NOT NULL CONSTRAINT chk_medulla_elim_job_stato CHECK (stato IN ('in_progress', 'completed', 'failed')),
        step_db_done INTEGER NOT NULL DEFAULT 0 CONSTRAINT chk_medulla_elim_db CHECK (step_db_done IN (0, 1)),
        step_storage_done INTEGER NOT NULL DEFAULT 0 CONSTRAINT chk_medulla_elim_storage CHECK (step_storage_done IN (0, 1)),
        step_auth_done INTEGER NOT NULL DEFAULT 0 CONSTRAINT chk_medulla_elim_auth CHECK (step_auth_done IN (0, 1)),
        ultimo_errore TEXT NULL,
        tentativi INTEGER NOT NULL DEFAULT 1 CONSTRAINT chk_medulla_elim_tentativi CHECK (tentativi >= 1),
        creato_il TIMESTAMPTZ NOT NULL,
        aggiornato_il TIMESTAMPTZ NOT NULL,
        completato_il TIMESTAMPTZ NULL
    )
    """,
    "ALTER TABLE public.medulla_ruoli_admin ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.medulla_ruoli_admin FORCE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.medulla_ruoli_admin FROM anon, authenticated",
    "DROP POLICY IF EXISTS deny_all_client_medulla_ruoli_admin ON public.medulla_ruoli_admin",
    """
    CREATE POLICY deny_all_client_medulla_ruoli_admin
    ON public.medulla_ruoli_admin
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false)
    """,
    "ALTER TABLE public.medulla_audit_admin ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.medulla_audit_admin FORCE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.medulla_audit_admin FROM anon, authenticated",
    "DROP POLICY IF EXISTS deny_all_client_medulla_audit_admin ON public.medulla_audit_admin",
    """
    CREATE POLICY deny_all_client_medulla_audit_admin
    ON public.medulla_audit_admin
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false)
    """,
    "ALTER TABLE public.medulla_eliminazioni_account_job ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.medulla_eliminazioni_account_job FORCE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.medulla_eliminazioni_account_job FROM anon, authenticated",
    "DROP POLICY IF EXISTS deny_all_client_medulla_eliminazioni_account_job ON public.medulla_eliminazioni_account_job",
    """
    CREATE POLICY deny_all_client_medulla_eliminazioni_account_job
    ON public.medulla_eliminazioni_account_job
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false)
    """,
]

MYSQL_MIGRAZIONE_013: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_ruoli_admin (
        user_id VARCHAR(64) PRIMARY KEY,
        email_norm VARCHAR(255) NOT NULL,
        attivo TINYINT NOT NULL DEFAULT 1,
        concesso_da_user_id VARCHAR(64) NULL,
        concesso_da_email VARCHAR(255) NULL,
        concesso_il DATETIME NOT NULL,
        revocato_da_user_id VARCHAR(64) NULL,
        revocato_il DATETIME NULL,
        aggiornato_il DATETIME NOT NULL,
        INDEX idx_medulla_ruoli_admin_attivo (attivo, user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_audit_admin (
        id INT PRIMARY KEY AUTO_INCREMENT,
        azione VARCHAR(32) NOT NULL,
        target_user_id VARCHAR(64) NOT NULL,
        target_email_norm VARCHAR(255) NULL,
        attore_user_id VARCHAR(64) NOT NULL,
        attore_email VARCHAR(255) NULL,
        piano_precedente VARCHAR(16) NULL,
        piano_nuovo VARCHAR(16) NULL,
        motivo VARCHAR(64) NOT NULL DEFAULT 'admin_manual',
        dettagli_json TEXT NOT NULL,
        creato_il DATETIME NOT NULL,
        INDEX idx_medulla_audit_admin_target (target_user_id, creato_il)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS medulla_eliminazioni_account_job (
        user_id VARCHAR(64) PRIMARY KEY,
        target_email_norm VARCHAR(255) NOT NULL,
        richiesto_da_user_id VARCHAR(64) NOT NULL,
        richiesto_da_email VARCHAR(255) NULL,
        stato VARCHAR(16) NOT NULL,
        step_db_done TINYINT NOT NULL DEFAULT 0,
        step_storage_done TINYINT NOT NULL DEFAULT 0,
        step_auth_done TINYINT NOT NULL DEFAULT 0,
        ultimo_errore TEXT NULL,
        tentativi INT NOT NULL DEFAULT 1,
        creato_il DATETIME NOT NULL,
        aggiornato_il DATETIME NOT NULL,
        completato_il DATETIME NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

TABLE_MAP_013: dict[str, str] = {
    "ruoli_admin": "medulla_ruoli_admin",
    "audit_admin": "medulla_audit_admin",
    "eliminazioni_account_job": "medulla_eliminazioni_account_job",
}

TABLE_PK_MAP_013: dict[str, tuple[str, ...]] = {
    "medulla_ruoli_admin": ("user_id",),
    "medulla_eliminazioni_account_job": ("user_id",),
}
