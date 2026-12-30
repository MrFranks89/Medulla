"""Eliminazione autonoma completa, idempotente e riprendibile per l'utente corrente (Punto 2.5)."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from .admin_user_delete import _pulisci_db_e_anonimizza, _pulisci_storage_utente
from .admin_user_ops import (
    AdminActionError,
    _email_norm,
    _now_iso,
    conta_admin_attivi,
    mappa_ruoli_admin_attivi,
    risolvi_info_admin,
)
from .db import db_transaction, open_db, resolve_db_path
from .modelli import Utente
from .supabase_admin import (
    SupabaseAuthAdminClient,
    SupabaseAuthAdminError,
    create_supabase_auth_admin_client,
)

logger = logging.getLogger("formazione_api.user_self_delete")

_DB_ERROR_MSG = (
    "Errore temporaneo durante la pulizia finale dell'account nel database. "
    "Riprova per completare l'eliminazione."
)


def _pseudo_email(email_norm: str, user_id: str) -> str:
    seed = email_norm or user_id
    return f"sha256:{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:16]}"


def _aggiorna_step_job(db_path: Path, user_id: str, campo_step: str) -> None:
    conn = open_db(db_path)
    try:
        with db_transaction(conn):
            conn.execute(
                f"UPDATE eliminazioni_account_job SET {campo_step} = 1, aggiornato_il = ? WHERE user_id = ?",
                (_now_iso(), user_id),
            )
    finally:
        conn.close()


def elimina_utente_self(
    db_target: Path | str | None,
    *,
    utente: Utente,
    store: Any,
    auth_admin_client: SupabaseAuthAdminClient | None = None,
) -> dict[str, Any]:
    """Percorso completo e riprendibile (Storage + Supabase Auth + DB) per il proprio account."""
    user_id = utente.user_id
    db_path = resolve_db_path(db_target)
    now = _now_iso()
    email_norm = _email_norm(utente.email)
    pseudo_email = _pseudo_email(email_norm, user_id)

    try:
        conn = open_db(db_path)
        try:
            with db_transaction(conn):
                u_row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
                j_row = conn.execute(
                    "SELECT * FROM eliminazioni_account_job WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                if j_row and j_row["stato"] == "completed":
                    return {"deleted": True, "idempotent": True, "user_id": user_id, "job": dict(j_row)}
                if j_row and j_row["richiesto_da_user_id"] and j_row["richiesto_da_user_id"] != user_id:
                    raise AdminActionError(
                        "ADMIN_DELETE_IN_PROGRESS",
                        "Eliminazione già presa in carico dall'amministratore.",
                        409,
                    )

                if u_row:
                    ruoli = mappa_ruoli_admin_attivi(conn)
                    info = risolvi_info_admin(user_id, u_row["email"], ruoli)
                    if info["admin_source"] == "environment":
                        raise AdminActionError(
                            "BOOTSTRAP_ADMIN_DELETE_FORBIDDEN",
                            "Impossibile eliminare un amministratore bootstrap configurato via ADMIN_EMAILS.",
                            409,
                        )
                    if info["is_admin"] and conta_admin_attivi(conn) <= 1:
                        raise AdminActionError(
                            "LAST_ADMIN_PROTECTED",
                            "Impossibile eliminare l'ultimo amministratore attivo del sistema.",
                            409,
                        )

                step_storage = int(j_row["step_storage_done"]) if j_row else 0
                step_auth = int(j_row["step_auth_done"]) if j_row else 0
                step_db = int(j_row["step_db_done"]) if j_row else 0
                tentativi = (int(j_row["tentativi"]) + 1) if j_row else 1
                creato_il = j_row["creato_il"] if j_row else now
                target_reg_il = (
                    (j_row["target_registrato_il"] if (j_row and "target_registrato_il" in j_row.keys()) else None)
                    or (u_row["creato_il"] if u_row else None)
                )
                target_piano = (
                    (j_row["target_piano"] if (j_row and "target_piano" in j_row.keys()) else None)
                    or ((u_row["piano"] or "base") if u_row else None)
                )

                # Non inserisce ancora utenti_eliminati: finché Storage/Auth/DB non sono completati,
                # le rotte normali restano bloccate dal job ma DELETE /account/me può riprendere.
                conn.execute(
                    """
                    INSERT OR REPLACE INTO eliminazioni_account_job (
                        user_id, target_email_norm, richiesto_da_user_id, richiesto_da_email,
                        stato, step_db_done, step_storage_done, step_auth_done,
                        ultimo_errore, tentativi, creato_il, aggiornato_il, completato_il,
                        target_registrato_il, target_piano
                    ) VALUES (?, ?, ?, NULL, 'in_progress', ?, ?, ?, NULL, ?, ?, ?, NULL, ?, ?)
                    """,
                    (
                        user_id, pseudo_email, user_id, step_db, step_storage, step_auth,
                        tentativi, creato_il, now, target_reg_il, target_piano,
                    ),
                )
        finally:
            conn.close()
    except AdminActionError:
        raise
    except Exception:
        logger.exception("Self-delete init DB error for user_id=%s", user_id)
        raise AdminActionError("DB_DELETE_FAILED", _DB_ERROR_MSG, 503) from None

    def _marca_fallimento(fase: str, code: str, msg: str, status_code: int) -> None:
        try:
            c_err = open_db(db_path)
            try:
                with db_transaction(c_err):
                    c_err.execute(
                        "UPDATE eliminazioni_account_job SET stato = 'failed', ultimo_errore = ?, aggiornato_il = ? WHERE user_id = ?",
                        (f"{fase}:{code}", _now_iso(), user_id),
                    )
            finally:
                c_err.close()
        except Exception:
            # Se il DB è temporaneamente non raggiungibile il job resta in_progress ma
            # resta comunque riprendibile su DELETE /account/me al ripristino del DB.
            logger.warning("Impossibile marcare job self-delete failed per user_id=%s fase=%s", user_id, fase)
        raise AdminActionError(code, msg, status_code) from None

    if not step_storage and store is not None:
        try:
            _pulisci_storage_utente(store, db_path, user_id)
        except Exception:
            logger.exception("Self-delete storage cleanup failed for user_id=%s", user_id)
            _marca_fallimento(
                "storage",
                "STORAGE_DELETE_FAILED",
                "Errore durante la rimozione dei tuoi file dallo Storage. Riprova per completare l'eliminazione.",
                502,
            )
        try:
            _aggiorna_step_job(db_path, user_id, "step_storage_done")
        except Exception:
            logger.exception("Self-delete step_storage_done update failed for user_id=%s", user_id)
            _marca_fallimento("db", "DB_DELETE_FAILED", _DB_ERROR_MSG, 503)

    if not step_auth:
        client = auth_admin_client or create_supabase_auth_admin_client()
        try:
            client.delete_user(user_id)
        except SupabaseAuthAdminError as exc:
            if exc.status_code != 404:
                _marca_fallimento("auth", exc.code, str(exc), exc.status_code)
        except Exception:
            logger.exception("Self-delete Supabase Auth cleanup failed for user_id=%s", user_id)
            _marca_fallimento(
                "auth",
                "AUTH_DELETE_FAILED",
                "Errore durante la rimozione dell'accesso su Supabase Auth.",
                502,
            )
        try:
            _aggiorna_step_job(db_path, user_id, "step_auth_done")
        except Exception:
            logger.exception("Self-delete step_auth_done update failed for user_id=%s", user_id)
            _marca_fallimento("db", "DB_DELETE_FAILED", _DB_ERROR_MSG, 503)

    try:
        c3 = open_db(db_path)
        try:
            with db_transaction(c3):
                if not step_db:
                    _pulisci_db_e_anonimizza(c3, user_id)
                done_iso = _now_iso()
                c3.execute(
                    """
                    UPDATE eliminazioni_account_job
                    SET step_db_done = 1, step_storage_done = 1, step_auth_done = 1,
                        target_email_norm = ?, stato = 'completed', ultimo_errore = NULL,
                        aggiornato_il = ?, completato_il = ?
                    WHERE user_id = ?
                    """,
                    (pseudo_email, done_iso, done_iso, user_id),
                )
                job_fin = dict(
                    c3.execute("SELECT * FROM eliminazioni_account_job WHERE user_id = ?", (user_id,)).fetchone()
                )
            return {"deleted": True, "idempotent": False, "user_id": user_id, "job": job_fin}
        finally:
            c3.close()
    except AdminActionError:
        raise
    except Exception:
        logger.exception("Self-delete final DB cleanup failed for user_id=%s", user_id)
        _marca_fallimento("db", "DB_DELETE_FAILED", _DB_ERROR_MSG, 503)
