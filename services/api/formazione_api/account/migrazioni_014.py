"""Migrazione 014: metadati storici registrazione/piano nei job di eliminazione account."""
from __future__ import annotations

SQLITE_MIGRAZIONE_014 = """
BEGIN IMMEDIATE;

ALTER TABLE eliminazioni_account_job ADD COLUMN target_registrato_il TEXT NULL;
ALTER TABLE eliminazioni_account_job ADD COLUMN target_piano TEXT NULL;

COMMIT;
"""

POSTGRES_MIGRAZIONE_014: list[str] = [
    "ALTER TABLE medulla_eliminazioni_account_job ADD COLUMN IF NOT EXISTS target_registrato_il TIMESTAMPTZ NULL",
    "ALTER TABLE medulla_eliminazioni_account_job ADD COLUMN IF NOT EXISTS target_piano VARCHAR(16) NULL",
]

MYSQL_MIGRAZIONE_014: list[str] = [
    "ALTER TABLE medulla_eliminazioni_account_job ADD COLUMN target_registrato_il DATETIME NULL",
    "ALTER TABLE medulla_eliminazioni_account_job ADD COLUMN target_piano VARCHAR(16) NULL",
]
