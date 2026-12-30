"""Eliminazione amministrativa completa, idempotente e riprendibile (Auth + Storage + DB + Audit)."""
from __future__ import annotations

import hashlib
import logging
import shutil
from pathlib import Path
from typing import Any

from .admin_user_ops import (
    AdminActionError,
    _email_norm,
    _now_iso,
    _registra_audit_admin,
    conta_admin_attivi,
    mappa_ruoli_admin_attivi,
    risolvi_info_admin,
)
from .db import DB_OPERATIONAL_ERRORS, db_transaction, open_db, resolve_db_path
from .modelli import Utente
from .repo_utenti import elimina_utente_completo
from .supabase_admin import (
    SupabaseAuthAdminClient,
    SupabaseAuthAdminError,
    create_supabase_auth_admin_client,
)


def _pulisci_storage_utente(store: Any, db_path: Path, user_id: str) -> int:
    """Elimina oggetti Storage remoto e file locali dell'utente; solleva eccezione se fallisce."""
    removed = 0
    conn = open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT object_key FROM storage_oggetti WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        keys = {str(r["object_key"]) for r in rows}
    except DB_OPERATIONAL_ERRORS:
        keys = set()
    finally:
        conn.close()

    if store.backend.is_remote:
        for remote_key in store.backend.list_keys(f"users/{user_id}/"):
            keys.add(str(remote_key))
        for key in sorted(keys):
            store.backend.delete(key)
            removed += 1
        store.cache.invalidate(user_id=user_id)

    user_store = store.per_utente(user_id)
    if user_store.root.exists() and user_store.root != store.base_root:
        shutil.rmtree(user_store.root)
    return removed


def _pulisci_db_e_anonimizza(conn: Any, user_id: str) -> None:
    """Elimina tutti i dati personali/operativi e pseudonimizza le sole scritture fiscali e anti-abuso."""
    elimina_utente_completo(conn, user_id)
    anon_id = f"anon_{hashlib.sha256(user_id.encode('utf-8')).hexdigest()[:16]}"
    anon_email = f"{anon_id}@deleted.invalid"
    for sql, params in (
        ("DELETE FROM storage_oggetti WHERE user_id = ?", (user_id,)),
        ("DELETE FROM quote_mensili WHERE user_id = ?", (user_id,)),
        ("DELETE FROM quiz_utilizzo_mensile WHERE user_id = ?", (user_id,)),
        ("DELETE FROM ocr_archivio WHERE user_id = ?", (user_id,)),
        ("DELETE FROM draft_jobs WHERE user_id = ?", (user_id,)),
        ("DELETE FROM generazione_lease WHERE user_id = ?", (user_id,)),
        ("UPDATE email_viste SET primo_user_id = ? WHERE primo_user_id = ?", (anon_id, user_id)),
        (
            """
            UPDATE email_outbox
            SET destinatario_email = ?, corpo_testo = '[Rimosso per eliminazione account]'
            WHERE transaction_id IN (SELECT transaction_id FROM transazioni_acquisto WHERE user_id = ?)
            """,
            (anon_email, user_id),
        ),
        ("UPDATE transazioni_acquisto SET user_id = ? WHERE user_id = ?", (anon_id, user_id)),
        ("UPDATE voucher SET proprietario_user_id = ? WHERE proprietario_user_id = ?", (anon_id, user_id)),
        ("UPDATE voucher SET beneficiario_user_id = ? WHERE beneficiario_user_id = ?", (anon_id, user_id)),
        ("UPDATE voucher SET invited_user_id = ? WHERE invited_user_id = ?", (anon_id, user_id)),
        ("UPDATE voucher_eventi SET attore_user_id = ? WHERE attore_user_id = ?", (anon_id, user_id)),
        ("UPDATE audit_cambi_piano SET user_id = ? WHERE user_id = ?", (anon_id, user_id)),
    ):
        try:
            conn.execute(sql, params)
        except DB_OPERATIONAL_ERRORS:
            pass


def elimina_utente_admin(
    db_target: Path | str | None,
    *,
    target_user_id: str,
    confirm_email: str,
    attore: Utente,
    store: Any,
    auth_admin_client: SupabaseAuthAdminClient | None = None,
) -> dict[str, Any]:
    """Eliminazione completa idempotente e riprendibile (Auth + Storage + DB + Audit)."""
    if target_user_id == attore.user_id:
        raise AdminActionError(
            "SELF_DELETE_FORBIDDEN",
            "Non puoi eliminare il tuo stesso account dalla console amministratore.",
            409,
        )

    db_path = resolve_db_path(db_target)
    conf_norm = _email_norm(confirm_email)
    now = _now_iso()

    conn = open_db(db_path)
    try:
        with db_transaction(conn):
            u_row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (target_user_id,)).fetchone()
            j_row = conn.execute(
                "SELECT * FROM eliminazioni_account_job WHERE user_id = ?",
                (target_user_id,),
            ).fetchone()
            if not u_row and not j_row:
                raise AdminActionError("USER_NOT_FOUND", "Utente non trovato.", 404)

            expected_email = _email_norm(u_row["email"] if u_row else j_row["target_email_norm"])
            if not expected_email or conf_norm != expected_email:
                raise AdminActionError(
                    "CONFIRM_EMAIL_MISMATCH",
                    "L'indirizzo email di conferma non corrisponde esattamente all'account selezionato.",
                    422,
                )

            if j_row and j_row["stato"] == "completed":
                return {"deleted": True, "idempotent": True, "user_id": target_user_id, "job": dict(j_row)}

            if u_row:
                ruoli = mappa_ruoli_admin_attivi(conn)
                info = risolvi_info_admin(target_user_id, u_row["email"], ruoli)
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

            step_auth = int(j_row["step_auth_done"]) if j_row else 0
            step_storage = int(j_row["step_storage_done"]) if j_row else 0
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

            conn.execute(
                "INSERT OR REPLACE INTO utenti_eliminati (user_id, eliminato_il) VALUES (?, ?)",
                (target_user_id, now),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO eliminazioni_account_job (
                    user_id, target_email_norm, richiesto_da_user_id, richiesto_da_email,
                    stato, step_db_done, step_storage_done, step_auth_done,
                    ultimo_errore, tentativi, creato_il, aggiornato_il, completato_il,
                    target_registrato_il, target_piano
                ) VALUES (?, ?, ?, ?, 'in_progress', ?, ?, ?, NULL, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    target_user_id, expected_email, attore.user_id, _email_norm(attore.email) or None,
                    step_db, step_storage, step_auth, tentativi, creato_il, now,
                    target_reg_il, target_piano,
                ),
            )
            _registra_audit_admin(
                conn,
                azione="user_delete_start",
                target_user_id=target_user_id,
                target_email=expected_email,
                attore=attore,
                dettagli={"tentativo": tentativi},
                now_iso=now,
            )
    finally:
        conn.close()

    def _marca_fallimento(fase: str, code: str, msg: str, status_code: int) -> None:
        try:
            c_err = open_db(db_path)
            try:
                with db_transaction(c_err):
                    ts = _now_iso()
                    c_err.execute(
                        "UPDATE eliminazioni_account_job SET stato = 'failed', ultimo_errore = ?, aggiornato_il = ? WHERE user_id = ?",
                        (f"{fase}:{code}", ts, target_user_id),
                    )
                    _registra_audit_admin(
                        c_err,
                        azione="user_delete_failed",
                        target_user_id=target_user_id,
                        target_email=expected_email,
                        attore=attore,
                        dettagli={"fase": fase, "code": code},
                        now_iso=ts,
                    )
            finally:
                c_err.close()
        except Exception:
            logging.getLogger("formazione_api.admin_user_delete").warning(
                "Impossibile aggiornare job admin-delete a failed per target_user_id=%s fase=%s",
                target_user_id,
                fase,
            )
        raise AdminActionError(code, msg, status_code) from None

    if not step_auth:
        client = auth_admin_client or create_supabase_auth_admin_client()
        try:
            client.delete_user(target_user_id)
        except SupabaseAuthAdminError as exc:
            _marca_fallimento("auth", exc.code, str(exc), exc.status_code)
        except Exception:
            _marca_fallimento("auth", "AUTH_DELETE_FAILED", "Errore durante la rimozione su Supabase Auth.", 502)
        c1 = open_db(db_path)
        try:
            with db_transaction(c1):
                c1.execute(
                    "UPDATE eliminazioni_account_job SET step_auth_done = 1, aggiornato_il = ? WHERE user_id = ?",
                    (_now_iso(), target_user_id),
                )
        finally:
            c1.close()

    if not step_storage:
        try:
            _pulisci_storage_utente(store, db_path, target_user_id)
        except Exception:
            _marca_fallimento(
                "storage",
                "STORAGE_DELETE_FAILED",
                "Errore durante la rimozione dei file dallo Storage privato. Riprova per completare.",
                502,
            )
        c2 = open_db(db_path)
        try:
            with db_transaction(c2):
                c2.execute(
                    "UPDATE eliminazioni_account_job SET step_storage_done = 1, aggiornato_il = ? WHERE user_id = ?",
                    (_now_iso(), target_user_id),
                )
        finally:
            c2.close()

    try:
        c3 = open_db(db_path)
        try:
            with db_transaction(c3):
                if not step_db:
                    _pulisci_db_e_anonimizza(c3, target_user_id)
                done_iso = _now_iso()
                c3.execute(
                    """
                    UPDATE eliminazioni_account_job
                    SET step_db_done = 1, stato = 'completed', ultimo_errore = NULL,
                        aggiornato_il = ?, completato_il = ?
                    WHERE user_id = ?
                    """,
                    (done_iso, done_iso, target_user_id),
                )
                _registra_audit_admin(
                    c3,
                    azione="user_delete_complete",
                    target_user_id=target_user_id,
                    target_email=expected_email,
                    attore=attore,
                    dettagli={"step_auth_done": 1, "step_storage_done": 1, "step_db_done": 1},
                    now_iso=done_iso,
                )
                job_fin = dict(
                    c3.execute(
                        "SELECT * FROM eliminazioni_account_job WHERE user_id = ?",
                        (target_user_id,),
                    ).fetchone()
                )
            return {"deleted": True, "idempotent": False, "user_id": target_user_id, "job": job_fin}
        finally:
            c3.close()
    except AdminActionError:
        raise
    except Exception:
        logging.getLogger("formazione_api.admin_user_delete").exception(
            "Admin delete final DB cleanup failed for target_user_id=%s", target_user_id
        )
        _marca_fallimento(
            "db",
            "DB_DELETE_FAILED",
            "Errore temporaneo durante la pulizia finale dell'account nel database. Riprova per completare.",
            503,
        )
