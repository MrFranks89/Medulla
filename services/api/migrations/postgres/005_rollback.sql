-- Rollback migrazione PostgreSQL/Supabase 005 (NON eseguito online)
BEGIN;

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
            EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', 'deny_all_client_' || tbl, tbl);
            EXECUTE format('ALTER TABLE public.%I NO FORCE ROW LEVEL SECURITY', tbl);
            EXECUTE format('ALTER TABLE public.%I DISABLE ROW LEVEL SECURITY', tbl);
        END IF;
    END LOOP;

    IF to_regclass('storage.objects') IS NOT NULL THEN
        DROP POLICY IF EXISTS medulla_storage_deny_anon_auth ON storage.objects;
    END IF;
END $$;

COMMIT;
