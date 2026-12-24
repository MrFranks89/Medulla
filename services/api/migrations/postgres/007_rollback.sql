-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 007 (schema version 10 — locale, NON applicata online).
--
-- AVVERTENZA OPERATIVA:
-- La migrazione 007 (schema v10) introduce stati e modalità Voucher v2 (5,00 EUR fissi) e destinatari
-- email ('voucher_owner') NON rappresentabili in modo non ambiguo nello schema legacy 002.
-- In particolare le modalità Pro v2 ('PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT') NON devono
-- MAI essere riconvertite automaticamente in 'regalo_pro_50pct' (regola diversa ed eliminata).
--
-- Questo script opera in un'unica transazione atomica e si interrompe con RAISE EXCEPTION prima di
-- eliminare qualsiasi constraint, dato o versione schema se rileva anche un solo record incompatibile.
-- In presenza di dati v2, il ripristino DEVE avvenire da backup precedentemente verificato oppure
-- tramite una migrazione forward dedicata.

BEGIN;

-- 1. Guardia fail-safe: blocca immediatamente il rollback se esistono dati/stati v2 non compatibili.
DO $$
DECLARE
    n_riservati INTEGER;
    n_modalita_pro_v2 INTEGER;
    n_email_voucher_owner INTEGER;
BEGIN
    SELECT COUNT(*)
    INTO n_riservati
    FROM medulla_voucher
    WHERE stato = 'riservato'
       OR reserved_for_payment_id IS NOT NULL;

    SELECT COUNT(*)
    INTO n_modalita_pro_v2
    FROM medulla_voucher
    WHERE modalita_uso IN ('PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT');

    SELECT COUNT(*)
    INTO n_email_voucher_owner
    FROM medulla_email_outbox
    WHERE tipo_destinatario = 'voucher_owner';

    IF n_riservati > 0 OR n_modalita_pro_v2 > 0 OR n_email_voucher_owner > 0 THEN
        RAISE EXCEPTION
            'Rollback 007 bloccato (fail-safe): rilevati dati v2 incompatibili con schema legacy '
            '(voucher riservati/prenotati=%, modalita Pro v2=%, email voucher_owner=%). '
            'Nessun constraint o dato è stato modificato. Ripristinare da backup verificato '
            'oppure applicare una migrazione forward dedicata.',
            n_riservati, n_modalita_pro_v2, n_email_voucher_owner;
    END IF;
END $$;

-- 2. Solo se la guardia sopra passa (database dimostrabilmente compatibile con schema 002 legacy):
--    rimozione dei constraint v2, ripristino default/valori univoci e ripristino di TUTTI i CHECK legacy
--    così lo schema non resta mai privo di validazione.
ALTER TABLE medulla_voucher DROP CONSTRAINT IF EXISTS chk_medulla_voucher_modalita_uso;
ALTER TABLE medulla_voucher DROP CONSTRAINT IF EXISTS chk_medulla_voucher_stato;
ALTER TABLE medulla_email_outbox DROP CONSTRAINT IF EXISTS chk_medulla_email_outbox_tipo_dest;

UPDATE medulla_voucher
SET modalita_uso = 'sconto_ultra_5eur'
WHERE modalita_uso = 'ULTRA_NEXT_MONTH_CREDIT';

ALTER TABLE medulla_voucher
    ALTER COLUMN sconto_percentuale SET DEFAULT 50;

ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_modalita_uso_legacy
    CHECK (modalita_uso IN ('sconto_ultra_5eur', 'regalo_pro_50pct'));

ALTER TABLE medulla_voucher
    ADD CONSTRAINT chk_medulla_voucher_stato_legacy
    CHECK (stato IN ('attivo', 'trasferito', 'riscattato', 'revocato', 'scaduto'));

ALTER TABLE medulla_email_outbox
    ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest_legacy
    CHECK (tipo_destinatario IN ('admin', 'buyer'));

DELETE FROM medulla_schema_version WHERE version = 10;

COMMIT;
