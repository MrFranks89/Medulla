-- Rollback controllato della migrazione 003 (schema version 7) PostgreSQL/Supabase.
-- ATTENZIONE: eseguire solo previa autorizzazione e backup del database.

BEGIN;

DROP TABLE IF EXISTS medulla_generazione_lease;
DELETE FROM medulla_schema_version WHERE version = 7;

COMMIT;
