"""Migrazione 011 (P1-01): amplia source_referral_id a VARCHAR(160) per coppie di UUID canonici."""
from __future__ import annotations

# Su SQLite la colonna source_referral_id è già TEXT senza limite di lunghezza;
# la migrazione 011 mantiene allineato schema_version = 11 su tutti i backend.
SQLITE_MIGRAZIONE_011 = """
SELECT 1;
"""

POSTGRES_MIGRAZIONE_011: list[str] = [
    "ALTER TABLE medulla_voucher ALTER COLUMN source_referral_id TYPE VARCHAR(160)",
]

MYSQL_MIGRAZIONE_011: list[str] = [
    "ALTER TABLE medulla_voucher MODIFY COLUMN source_referral_id VARCHAR(160) NULL",
]
