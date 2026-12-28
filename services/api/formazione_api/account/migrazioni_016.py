"""Migrazione v16: colonna auto_dispatch su email_outbox con backfill conservativo righe storiche."""
from __future__ import annotations

SQLITE_MIGRAZIONE_016 = """
ALTER TABLE email_outbox ADD COLUMN auto_dispatch INTEGER NOT NULL DEFAULT 1;
UPDATE email_outbox SET auto_dispatch = 0 WHERE stato IN ('pending', 'retry_wait');
CREATE INDEX IF NOT EXISTS idx_email_outbox_dispatch
    ON email_outbox(auto_dispatch, stato, prossimo_tentativo_il);
"""

POSTGRES_MIGRAZIONE_016: tuple[str, ...] = (
    "ALTER TABLE medulla_email_outbox ADD COLUMN IF NOT EXISTS auto_dispatch SMALLINT NOT NULL DEFAULT 1",
    "UPDATE medulla_email_outbox SET auto_dispatch = 0 WHERE stato IN ('pending', 'retry_wait')",
    "CREATE INDEX IF NOT EXISTS idx_medulla_email_outbox_dispatch ON medulla_email_outbox(auto_dispatch, stato, prossimo_tentativo_il)",
)

MYSQL_MIGRAZIONE_016: tuple[str, ...] = (
    "ALTER TABLE medulla_email_outbox ADD COLUMN auto_dispatch TINYINT(1) NOT NULL DEFAULT 1",
    "UPDATE medulla_email_outbox SET auto_dispatch = 0 WHERE stato IN ('pending', 'retry_wait')",
    "CREATE INDEX idx_medulla_email_outbox_dispatch ON medulla_email_outbox(auto_dispatch, stato, prossimo_tentativo_il)",
)
