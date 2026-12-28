"""Stato operativo sanificato del servizio email e conteggi outbox per la console amministratore."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from .auth import utente_corrente
from .db import DB_OPERATIONAL_ERRORS, open_db, resolve_db_path
from .email_outbox import sanifica_errore_email
from .modelli import Utente
from .policy import richiedi_admin

router = APIRouter(prefix="/admin", tags=["admin-email-status"])


def stato_operativo_email(db_target: Path | str | None) -> dict[str, Any]:
    """Restituisce lo stato operativo del provider email e i conteggi outbox senza alcun segreto."""
    raw_kind = os.getenv("EMAIL_PROVIDER", "noop").strip().lower()
    provider = raw_kind if raw_kind else "noop"
    missing: list[str] = []

    if provider == "noop":
        config_complete = False
        operational = False
        missing = ["EMAIL_PROVIDER"]
    elif provider == "mock":
        config_complete = True
        operational = True
    elif provider == "smtp":
        if not os.getenv("SMTP_HOST", "").strip():
            missing.append("SMTP_HOST")
        if not os.getenv("EMAIL_FROM", "").strip():
            missing.append("EMAIL_FROM")
        config_complete = len(missing) == 0
        operational = config_complete
    elif provider == "resend":
        if not os.getenv("RESEND_API_KEY", "").strip():
            missing.append("RESEND_API_KEY")
        if not os.getenv("EMAIL_FROM", "").strip():
            missing.append("EMAIL_FROM")
        config_complete = len(missing) == 0
        operational = config_complete
    else:
        provider = "unsupported"
        config_complete = False
        operational = False
        missing = ["EMAIL_PROVIDER"]

    counts = {"pending": 0, "retry_wait": 0, "failed": 0, "sent": 0}
    historical_blocked_count = 0
    last_error: str | None = None

    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            rows = conn.execute(
                "SELECT stato, COUNT(*) AS tot FROM email_outbox GROUP BY stato"
            ).fetchall()
            for r in rows:
                st = str(r["stato"] or "")
                if st in counts:
                    counts[st] = int(r["tot"] or 0)
            blk_row = conn.execute(
                """
                SELECT COUNT(*) AS tot FROM email_outbox
                WHERE auto_dispatch = 0 AND stato IN ('pending', 'retry_wait')
                """
            ).fetchone()
            if blk_row:
                historical_blocked_count = int(blk_row["tot"] or 0)
            err_row = conn.execute(
                """
                SELECT ultimo_errore FROM email_outbox
                WHERE ultimo_errore IS NOT NULL AND ultimo_errore != ''
                ORDER BY id DESC LIMIT 1
                """
            ).fetchone()
            if err_row and err_row["ultimo_errore"]:
                last_error = sanifica_errore_email(str(err_row["ultimo_errore"]))
        except DB_OPERATIONAL_ERRORS:
            pass
    finally:
        conn.close()

    return {
        "provider": provider,
        "config_complete": config_complete,
        "connectivity_verified": False,
        "operational": operational,
        "missing_env_vars": missing,
        "last_error": last_error,
        "outbox_counts": counts,
        "historical_blocked_count": historical_blocked_count,
        "historical_queue_auto_resend": False,
    }


@router.get("/email-status")
def get_admin_email_status(
    request: Request,
    response: Response,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Stato operativo email e coda outbox (solo amministratore, zero segreti)."""
    richiedi_admin(utente)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    return stato_operativo_email(base_dir)
