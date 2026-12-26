-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 009 (schema version 12 — locale, NON applicata online).
-- Interrompe la transazione con RAISE EXCEPTION se esistono inviti o email 'invitee'.

BEGIN;

DO $$
DECLARE
    n_inviti INTEGER;
    n_email_invitee INTEGER;
BEGIN
    SELECT COUNT(*) INTO n_inviti FROM medulla_inviti;
    SELECT COUNT(*) INTO n_email_invitee FROM medulla_email_outbox WHERE tipo_destinatario = 'invitee';

    IF n_inviti > 0 OR n_email_invitee > 0 THEN
        RAISE EXCEPTION
            'Rollback 009 bloccato (fail-safe): presenti % inviti e % email invitee. '
            'Ripristinare da backup verificato o usare una migrazione forward.',
            n_inviti, n_email_invitee;
    END IF;
END $$;

DROP TABLE IF EXISTS public.medulla_inviti;

ALTER TABLE medulla_email_outbox DROP CONSTRAINT IF EXISTS chk_medulla_email_outbox_tipo_dest;
ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest
    CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner'));

DELETE FROM medulla_schema_version WHERE version = 12;

COMMIT;
