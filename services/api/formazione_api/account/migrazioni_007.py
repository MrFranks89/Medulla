"""Migrazione 007: tabella generazione_lease per coordinamento concorrenza multi-istanza (B4)."""
from __future__ import annotations

SQLITE_MIGRAZIONE_007 = """
CREATE TABLE IF NOT EXISTS generazione_lease (
    lease_key TEXT PRIMARY KEY,
    owner_token TEXT NOT NULL,
    user_id TEXT NOT NULL,
    extraction_id TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'running',
    creato_il TEXT NOT NULL,
    scade_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_generazione_lease_scade ON generazione_lease(scade_il);
CREATE INDEX IF NOT EXISTS idx_generazione_lease_owner ON generazione_lease(owner_token);
"""

POSTGRES_MIGRAZIONE_007: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_generazione_lease (
        lease_key VARCHAR(160) PRIMARY KEY,
        owner_token VARCHAR(64) NOT NULL,
        user_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL DEFAULT 'running',
        creato_il TIMESTAMPTZ NOT NULL,
        scade_il TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_medulla_gen_lease_scade ON medulla_generazione_lease (scade_il)",
    "CREATE INDEX IF NOT EXISTS idx_medulla_gen_lease_owner ON medulla_generazione_lease (owner_token)",
]

MYSQL_MIGRAZIONE_007: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS medulla_generazione_lease (
        lease_key VARCHAR(160) PRIMARY KEY,
        owner_token VARCHAR(64) NOT NULL,
        user_id VARCHAR(64) NOT NULL,
        extraction_id VARCHAR(64) NOT NULL,
        stato VARCHAR(16) NOT NULL DEFAULT 'running',
        creato_il DATETIME NOT NULL,
        scade_il DATETIME NOT NULL,
        INDEX idx_medulla_gen_lease_scade (scade_il),
        INDEX idx_medulla_gen_lease_owner (owner_token)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

TABLE_MAP_007: dict[str, str] = {
    "generazione_lease": "medulla_generazione_lease",
}

TABLE_PK_MAP_007: dict[str, tuple[str, ...]] = {
    "medulla_generazione_lease": ("lease_key",),
}
