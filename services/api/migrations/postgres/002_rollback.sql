-- Rollback controllato della migrazione 002 (schema version 6) PostgreSQL/Supabase.
-- ATTENZIONE: eseguire solo previa autorizzazione e backup completo del database.

BEGIN;

DROP TABLE IF EXISTS medulla_email_outbox;
DROP TABLE IF EXISTS medulla_voucher_eventi;
DROP TABLE IF EXISTS medulla_voucher;
DROP TABLE IF EXISTS medulla_transazioni_acquisto;
DROP TABLE IF EXISTS medulla_quiz_utilizzo_mensile;
DROP TABLE IF EXISTS medulla_quote_mensili;
DROP TABLE IF EXISTS medulla_storage_oggetti;

DELETE FROM medulla_schema_version WHERE version = 6;

COMMIT;
