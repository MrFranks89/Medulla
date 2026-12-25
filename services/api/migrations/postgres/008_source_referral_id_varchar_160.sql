-- Migrazione PostgreSQL 008 (schema version 11 — locale, NON applicata online):
-- P1-01: amplia medulla_voucher.source_referral_id da VARCHAR(64) a VARCHAR(160)
-- per supportare il formato 'ref:<uuid-36>:<uuid-36>' (76 caratteri) senza StringDataRightTruncation.

BEGIN;

ALTER TABLE medulla_voucher
    ALTER COLUMN source_referral_id TYPE VARCHAR(160);

INSERT INTO medulla_schema_version (version, nome, applicato_il)
VALUES (11, '011_source_referral_id_varchar_160', NOW())
ON CONFLICT (version) DO NOTHING;

COMMIT;
