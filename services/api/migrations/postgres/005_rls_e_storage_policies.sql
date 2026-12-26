-- Migrazione PostgreSQL/Supabase 005 (locale, NON applicata online):
-- M2: Row Level Security (RLS) su tutte le tabelle medulla_* e policy sul bucket privato Storage.
-- Architettura Medulla: accesso ai dati ESCLUSIVAMENTE server-side tramite backend FastAPI (service_role).
-- La chiave SUPABASE_SERVICE_ROLE_KEY non viene mai esposta al frontend.

BEGIN;

-- 1. Abilita RLS e revoca privilegi diretti a anon / authenticated su tutte le tabelle medulla_*
DO $$
DECLARE
    tbl TEXT;
    tabelle TEXT[] := ARRAY[
        'medulla_schema_version',
        'medulla_utenti',
        'medulla_corsi_utente',
        'medulla_rigenerazioni_corsi',
        'medulla_utenti_eliminati',
        'medulla_referral_accrediti',
        'medulla_referral_log',
        'medulla_email_viste',
        'medulla_accessi_recenti',
        'medulla_duelli',
        'medulla_duelli_giocate',
        'medulla_ocr_archivio',
        'medulla_storage_oggetti',
        'medulla_quote_mensili',
        'medulla_quiz_utilizzo_mensile',
        'medulla_transazioni_acquisto',
        'medulla_voucher',
        'medulla_voucher_eventi',
        'medulla_email_outbox',
        'medulla_generazione_lease',
        'medulla_audit_cambi_piano',
        'medulla_draft_jobs',
        'medulla_inviti',
        'medulla_ruoli_admin',
        'medulla_audit_admin',
        'medulla_eliminazioni_account_job'
    ];
BEGIN
    FOREACH tbl IN ARRAY tabelle LOOP
        IF to_regclass('public.' || tbl) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
            EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', tbl);
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon, authenticated', tbl);
            EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', 'deny_all_client_' || tbl, tbl);
            EXECUTE format(
                'CREATE POLICY %I ON public.%I AS RESTRICTIVE FOR ALL TO anon, authenticated USING (false) WITH CHECK (false)',
                'deny_all_client_' || tbl,
                tbl
            );
        END IF;
    END LOOP;
END $$;

-- 2. Protezione Storage Supabase: bucket privato obbligatorio e divieto assoluto a anon/authenticated
-- (impedisce enumerazione e download diretto tramite percorso noto tra utenti diversi).
DO $$
BEGIN
    IF to_regclass('storage.buckets') IS NOT NULL THEN
        UPDATE storage.buckets
        SET public = false
        WHERE id IN ('medulla-private', 'medulla-storage', 'medulla');
    END IF;

    IF to_regclass('storage.objects') IS NOT NULL THEN
        DROP POLICY IF EXISTS medulla_storage_deny_anon_auth ON storage.objects;
        CREATE POLICY medulla_storage_deny_anon_auth
            ON storage.objects
            AS RESTRICTIVE
            FOR ALL
            TO anon, authenticated
            USING (bucket_id NOT IN ('medulla-private', 'medulla-storage', 'medulla'))
            WITH CHECK (bucket_id NOT IN ('medulla-private', 'medulla-storage', 'medulla'));
    END IF;
END $$;

COMMIT;
