-- Rollback PROTETTO (fail-safe) Migrazione PostgreSQL 008 (schema version 11 — locale, NON applicata online).
-- Interrompe la transazione con RAISE EXCEPTION se esistono righe con source_referral_id > 64 caratteri.

BEGIN;

DO $$
DECLARE
    n_lunghi INTEGER;
BEGIN
    SELECT COUNT(*)
    INTO n_lunghi
    FROM medulla_voucher
    WHERE source_referral_id IS NOT NULL
      AND LENGTH(source_referral_id) > 64;

    IF n_lunghi > 0 THEN
        RAISE EXCEPTION
            'Rollback 008 bloccato (fail-safe): rilevati % voucher con source_referral_id > 64 caratteri. '
            'Nessuna modifica applicata. Ripristinare da backup verificato o usare una migrazione forward.',
            n_lunghi;
    END IF;
END $$;

ALTER TABLE medulla_voucher
    ALTER COLUMN source_referral_id TYPE VARCHAR(64);

DELETE FROM medulla_schema_version WHERE version = 11;

COMMIT;
