-- Migrazione PostgreSQL/Supabase 010 (schema version 13 — locale, NON applicata online):
-- Gestione utenti amministratore: medulla_ruoli_admin, medulla_audit_admin (append-only),
-- medulla_eliminazioni_account_job (job idempotente riprendibile) + RLS forzata e revoche.

BEGIN;

CREATE TABLE IF NOT EXISTS public.medulla_ruoli_admin (
    user_id VARCHAR(64) PRIMARY KEY,
    email_norm VARCHAR(255) NOT NULL,
    attivo INTEGER NOT NULL DEFAULT 1 CONSTRAINT chk_medulla_ruoli_admin_attivo CHECK (attivo IN (0, 1)),
    concesso_da_user_id VARCHAR(64) NULL,
    concesso_da_email VARCHAR(255) NULL,
    concesso_il TIMESTAMPTZ NOT NULL,
    revocato_da_user_id VARCHAR(64) NULL,
    revocato_il TIMESTAMPTZ NULL,
    aggiornato_il TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_medulla_ruoli_admin_attivo
    ON public.medulla_ruoli_admin (attivo, user_id);

CREATE TABLE IF NOT EXISTS public.medulla_audit_admin (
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
);

CREATE INDEX IF NOT EXISTS idx_medulla_audit_admin_target
    ON public.medulla_audit_admin (target_user_id, creato_il);

CREATE TABLE IF NOT EXISTS public.medulla_eliminazioni_account_job (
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
);

-- RLS forzata, revoca privilegi e policy restrittive su tutte e 3 le nuove tabelle
ALTER TABLE public.medulla_ruoli_admin ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.medulla_ruoli_admin FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.medulla_ruoli_admin FROM anon, authenticated;
DROP POLICY IF EXISTS deny_all_client_medulla_ruoli_admin ON public.medulla_ruoli_admin;
CREATE POLICY deny_all_client_medulla_ruoli_admin
    ON public.medulla_ruoli_admin
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false);

ALTER TABLE public.medulla_audit_admin ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.medulla_audit_admin FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.medulla_audit_admin FROM anon, authenticated;
DROP POLICY IF EXISTS deny_all_client_medulla_audit_admin ON public.medulla_audit_admin;
CREATE POLICY deny_all_client_medulla_audit_admin
    ON public.medulla_audit_admin
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false);

ALTER TABLE public.medulla_eliminazioni_account_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.medulla_eliminazioni_account_job FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.medulla_eliminazioni_account_job FROM anon, authenticated;
DROP POLICY IF EXISTS deny_all_client_medulla_eliminazioni_account_job ON public.medulla_eliminazioni_account_job;
CREATE POLICY deny_all_client_medulla_eliminazioni_account_job
    ON public.medulla_eliminazioni_account_job
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (false) WITH CHECK (false);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (13, '013_ruoli_admin_audit_e_eliminazioni', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
