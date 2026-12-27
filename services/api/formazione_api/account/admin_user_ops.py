"""Operazioni amministrative controllate su utenti: cambio piano, ruoli admin ed eliminazione completa."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit_piano import registra_audit_piano
from .config import is_admin_email
from .db import DB_OPERATIONAL_ERRORS, db_transaction, open_db, resolve_db_path
from .modelli import Utente
from .policy import normalizza_piano


class AdminActionError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _email_norm(email: str | None) -> str:
    return (email or "").strip().lower()


def _registra_audit_admin(
    conn: Any,
    *,
    azione: str,
    target_user_id: str,
    target_email: str | None,
    attore: Utente,
    piano_precedente: str | None = None,
    piano_nuovo: str | None = None,
    motivo: str = "admin_manual",
    dettagli: dict[str, Any] | None = None,
    now_iso: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_admin (
            azione, target_user_id, target_email_norm, attore_user_id, attore_email,
            piano_precedente, piano_nuovo, motivo, dettagli_json, creato_il
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            azione,
            target_user_id,
            _email_norm(target_email) or None,
            attore.user_id,
            _email_norm(attore.email) or None,
            piano_precedente,
            piano_nuovo,
            motivo,
            json.dumps(dettagli or {}, ensure_ascii=False),
            now_iso or _now_iso(),
        ),
    )


def mappa_ruoli_admin_attivi(conn: Any) -> dict[str, dict[str, Any]]:
    try:
        rows = conn.execute("SELECT * FROM ruoli_admin WHERE attivo = 1").fetchall()
        return {str(r["user_id"]): dict(r) for r in rows}
    except DB_OPERATIONAL_ERRORS:
        return {}


def risolvi_info_admin(
    user_id: str,
    email: str | None,
    ruoli_attivi: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Risolve lo stato admin effettivo e la sua origine ('environment' o 'console')."""
    if is_admin_email(email):
        return {
            "is_admin": True,
            "admin_source": "environment",
            "admin_revocable": False,
            "admin_granted_by": None,
            "admin_granted_at": None,
        }
    ruolo = ruoli_attivi.get(user_id)
    if ruolo:
        return {
            "is_admin": True,
            "admin_source": "console",
            "admin_revocable": True,
            "admin_granted_by": ruolo.get("concesso_da_email") or ruolo.get("concesso_da_user_id"),
            "admin_granted_at": ruolo.get("concesso_il"),
        }
    return {
        "is_admin": False,
        "admin_source": None,
        "admin_revocable": False,
        "admin_granted_by": None,
        "admin_granted_at": None,
    }


def conta_admin_attivi(conn: Any) -> int:
    """Conta gli utenti attivi con privilegi admin (ADMIN_EMAILS o ruoli_admin attivo)."""
    ruoli = mappa_ruoli_admin_attivi(conn)
    rows = conn.execute("SELECT user_id, email FROM utenti").fetchall()
    attivi: set[str] = set()
    for r in rows:
        uid = str(r["user_id"])
        if is_admin_email(r["email"]) or uid in ruoli:
            attivi.add(uid)
    return len(attivi)


def cambia_piano_admin(
    db_target: Path | str | None,
    *,
    target_user_id: str,
    nuovo_piano: str,
    attore: Utente,
) -> dict[str, Any]:
    """Cambio piano manuale transazionale con audit ('admin_manual'), senza effetti commerciali."""
    target_piano = (nuovo_piano or "").strip().lower()
    if target_piano not in ("base", "pro", "ultra"):
        raise AdminActionError("INVALID_PLAN", "Piano non valido: ammessi solo base, pro o ultra.", 422)

    now = _now_iso()
    conn = open_db(resolve_db_path(db_target))
    try:
        with db_transaction(conn):
            row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (target_user_id,)).fetchone()
            if not row:
                try:
                    tomb = conn.execute(
                        "SELECT 1 FROM eliminazioni_account_job WHERE user_id = ? AND stato = 'completed'",
                        (target_user_id,),
                    ).fetchone()
                except DB_OPERATIONAL_ERRORS:
                    tomb = None
                if tomb:
                    raise AdminActionError("USER_DELETED", "Account già eliminato definitivamente: operazione non consentita.", 409)
                raise AdminActionError("USER_NOT_FOUND", "Utente non trovato.", 404)
            piano_prec = normalizza_piano(row["piano"])
            if piano_prec == target_piano:
                return {
                    "changed": False,
                    "user_id": target_user_id,
                    "piano_precedente": piano_prec,
                    "piano_nuovo": target_piano,
                    "motivo": "admin_manual",
                    "attore_email": _email_norm(attore.email) or attore.user_id,
                    "aggiornato_il": row["aggiornato_il"],
                }
            conn.execute(
                "UPDATE utenti SET piano = ?, aggiornato_il = ? WHERE user_id = ?",
                (target_piano, now, target_user_id),
            )
            dettagli = {
                "attore_user_id": attore.user_id,
                "attore_email": _email_norm(attore.email) or None,
                "origine": "admin_console",
            }
            registra_audit_piano(
                conn,
                user_id=target_user_id,
                piano_precedente=piano_prec,
                piano_nuovo=target_piano,
                motivo="admin_manual",
                transaction_id=None,
                evento_webhook_id=None,
                dettagli=dettagli,
                now_iso=now,
            )
            _registra_audit_admin(
                conn,
                azione="plan_change",
                target_user_id=target_user_id,
                target_email=row["email"],
                attore=attore,
                piano_precedente=piano_prec,
                piano_nuovo=target_piano,
                motivo="admin_manual",
                dettagli=dettagli,
                now_iso=now,
            )
            return {
                "changed": True,
                "user_id": target_user_id,
                "piano_precedente": piano_prec,
                "piano_nuovo": target_piano,
                "motivo": "admin_manual",
                "attore_email": _email_norm(attore.email) or attore.user_id,
                "aggiornato_il": now,
            }
    finally:
        conn.close()


def aggiorna_ruolo_admin(
    db_target: Path | str | None,
    *,
    target_user_id: str,
    grant: bool,
    attore: Utente,
) -> dict[str, Any]:
    """Promuove o revoca il ruolo amministratore persistente con protezioni anti-lockout."""
    now = _now_iso()
    conn = open_db(resolve_db_path(db_target))
    try:
        with db_transaction(conn):
            row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (target_user_id,)).fetchone()
            if not row:
                try:
                    tomb = conn.execute(
                        "SELECT 1 FROM eliminazioni_account_job WHERE user_id = ? AND stato = 'completed'",
                        (target_user_id,),
                    ).fetchone()
                except DB_OPERATIONAL_ERRORS:
                    tomb = None
                if tomb:
                    raise AdminActionError("USER_DELETED", "Account già eliminato definitivamente: operazione non consentita.", 409)
                raise AdminActionError("USER_NOT_FOUND", "Utente non trovato.", 404)
            ruoli = mappa_ruoli_admin_attivi(conn)
            info = risolvi_info_admin(target_user_id, row["email"], ruoli)

            if grant:
                if info["is_admin"]:
                    return {"changed": False, "user_id": target_user_id, **info}
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ruoli_admin (
                        user_id, email_norm, attivo, concesso_da_user_id, concesso_da_email,
                        concesso_il, revocato_da_user_id, revocato_il, aggiornato_il
                    ) VALUES (?, ?, 1, ?, ?, ?, NULL, NULL, ?)
                    """,
                    (
                        target_user_id,
                        _email_norm(row["email"]),
                        attore.user_id,
                        _email_norm(attore.email) or None,
                        now,
                        now,
                    ),
                )
                _registra_audit_admin(
                    conn,
                    azione="admin_grant",
                    target_user_id=target_user_id,
                    target_email=row["email"],
                    attore=attore,
                    dettagli={"source": "console"},
                    now_iso=now,
                )
                return {
                    "changed": True,
                    "user_id": target_user_id,
                    "is_admin": True,
                    "admin_source": "console",
                    "admin_revocable": True,
                    "admin_granted_by": _email_norm(attore.email) or attore.user_id,
                    "admin_granted_at": now,
                }

            # Revoca
            if target_user_id == attore.user_id:
                raise AdminActionError(
                    "SELF_ADMIN_REVOKE_FORBIDDEN",
                    "Non puoi revocare il tuo stesso ruolo amministratore.",
                    409,
                )
            if info["admin_source"] == "environment":
                raise AdminActionError(
                    "BOOTSTRAP_ADMIN_NOT_REVOCABLE",
                    "Questo amministratore è configurato via ADMIN_EMAILS e non può essere revocato dalla console.",
                    409,
                )
            if not info["is_admin"]:
                return {"changed": False, "user_id": target_user_id, **info}
            if conta_admin_attivi(conn) <= 1:
                raise AdminActionError(
                    "LAST_ADMIN_PROTECTED",
                    "Impossibile revocare l'ultimo amministratore attivo del sistema.",
                    409,
                )
            conn.execute(
                """
                UPDATE ruoli_admin
                SET attivo = 0, revocato_da_user_id = ?, revocato_il = ?, aggiornato_il = ?
                WHERE user_id = ?
                """,
                (attore.user_id, now, now, target_user_id),
            )
            _registra_audit_admin(
                conn,
                azione="admin_revoke",
                target_user_id=target_user_id,
                target_email=row["email"],
                attore=attore,
                dettagli={"previous_source": "console"},
                now_iso=now,
            )
            return {
                "changed": True,
                "user_id": target_user_id,
                "is_admin": False,
                "admin_source": None,
                "admin_revocable": False,
                "admin_granted_by": None,
                "admin_granted_at": None,
            }
    finally:
        conn.close()
