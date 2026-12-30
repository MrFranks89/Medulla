"""Repository per la persistenza e il provisioning degli utenti."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from typing import Any
from .db import DB_OPERATIONAL_ERRORS, db_transaction, is_db_connection, open_db
from .modelli import Utente


def normalizza_email(email: str) -> str:
    """Normalizza l'email: trim, lowercase, rimozione parte '+tag' nel local-part."""
    s = email.strip().lower()
    if "@" in s:
        local, domain = s.split("@", 1)
        if "+" in local:
            local = local.split("+", 1)[0]
        return f"{local}@{domain}"
    return s


def calcola_email_norm_hash(email: str | None) -> str | None:
    """Calcola lo SHA256 hex dell'email normalizzata."""
    if not email:
        return None
    norm = normalizza_email(email)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _parse_utc_datetime(val: str | datetime) -> datetime:
    """Converte una stringa ISO/MySQL DATETIME o un datetime in datetime aware UTC."""
    dt = val if isinstance(val, datetime) else datetime.fromisoformat(val)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _ha_ruolo_admin_attivo(conn: Any, user_id: str) -> bool:
    """Verifica live dal DB se l'utente ha un ruolo amministratore attivo concesso da console."""
    try:
        r = conn.execute(
            "SELECT 1 FROM ruoli_admin WHERE user_id = ? AND attivo = 1",
            (user_id,),
        ).fetchone()
        return r is not None
    except DB_OPERATIONAL_ERRORS:
        return False


def _riga_a_utente(r: sqlite3.Row, *, is_admin_ruolo: bool = False) -> Utente:
    """Converte una riga DB (SQLite, MySQL o PostgreSQL) nel modello Pydantic Utente."""
    return Utente(
        user_id=r["user_id"],
        email=r["email"],
        nome_visualizzato=r["nome_visualizzato"],
        piano=r["piano"],
        limite_corsi=r["limite_corsi"],
        corsi_extra_referral=r["corsi_extra_referral"],
        codice_referral=r["codice_referral"],
        is_admin_ruolo=is_admin_ruolo,
        creato_il=_parse_utc_datetime(r["creato_il"]),
        aggiornato_il=_parse_utc_datetime(r["aggiornato_il"]),
        ultimo_accesso_il=_parse_utc_datetime(r["ultimo_accesso_il"]),
    )


def get_or_create_utente(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
    email: str | None,
    referral_code: str | None = None,
    invite_token: str | None = None,
) -> Utente:
    """Provisioning lazy idempotente dell'utente in transazione BEGIN IMMEDIATE."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        with db_transaction(conn):
            riga = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
            adesso_dt = datetime.now(timezone.utc)
            adesso = adesso_dt.isoformat()
            email_hash = calcola_email_norm_hash(email)

            if riga:
                # Utente già esistente
                modificato = False
                nuova_email = riga["email"]
                nuovo_hash = riga["email_norm_hash"]

                if email and email != riga["email"]:
                    nuova_email = email
                    nuovo_hash = email_hash
                    modificato = True

                ultimo_dt = _parse_utc_datetime(riga["ultimo_accesso_il"])
                aggiorna_accesso = (adesso_dt - ultimo_dt).total_seconds() >= 600

                if modificato or aggiorna_accesso:
                    ultimo_accesso_str = adesso if aggiorna_accesso else riga["ultimo_accesso_il"]
                    aggiornato_str = adesso if modificato else riga["aggiornato_il"]
                    conn.execute(
                        """
                        UPDATE utenti
                        SET email = ?, email_norm_hash = ?, aggiornato_il = ?, ultimo_accesso_il = ?
                        WHERE user_id = ?
                        """,
                        (nuova_email, nuovo_hash, aggiornato_str, ultimo_accesso_str, user_id),
                    )
                    riga = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()

                return _riga_a_utente(riga, is_admin_ruolo=_ha_ruolo_admin_attivo(conn, user_id))

            # Nuovo utente
            conn.execute(
                """
                INSERT INTO utenti (
                    user_id, email, email_norm_hash, nome_visualizzato, piano,
                    limite_corsi, corsi_extra_referral, codice_referral,
                    creato_il, aggiornato_il, ultimo_accesso_il
                ) VALUES (?, ?, ?, NULL, NULL, NULL, 0, NULL, ?, ?, ?)
                """,
                (user_id, email, email_hash, adesso, adesso, adesso),
            )

            if email_hash:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO email_viste (email_norm_hash, primo_user_id, creato_il)
                    VALUES (?, ?, ?)
                    """,
                    (email_hash, user_id, adesso),
                )

            # Aggancio automatico invito pendente (Parte C7) con fallback coerente su referral_code
            try:
                from .inviti_repo import aggancia_invito_al_signup
                aggancia_invito_al_signup(
                    conn,
                    user_id=user_id,
                    email=email,
                    referral_code=referral_code,
                    invite_token=invite_token,
                )
            except ImportError:
                if referral_code:
                    from .referral_repo import applica_referral_automatico
                    applica_referral_automatico(conn, user_id, referral_code)

            riga = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
            return _riga_a_utente(riga, is_admin_ruolo=_ha_ruolo_admin_attivo(conn, user_id))
    finally:
        if close_on_exit:
            conn.close()


def aggiorna_nome_visualizzato(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
    nome: str,
) -> Utente:
    """Aggiorna il nome visualizzato dell'utente (1-40 caratteri)."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        with db_transaction(conn):
            adesso = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "UPDATE utenti SET nome_visualizzato = ?, aggiornato_il = ? WHERE user_id = ?",
                (nome, adesso, user_id),
            )
            riga = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
            if not riga:
                raise KeyError(f"Utente {user_id} non trovato.")
            return _riga_a_utente(riga, is_admin_ruolo=_ha_ruolo_admin_attivo(conn, user_id))
    finally:
        if close_on_exit:
            conn.close()


def ottieni_utente(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
) -> Utente | None:
    """Recupera un utente dal database tramite user_id."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        riga = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
        return _riga_a_utente(riga, is_admin_ruolo=_ha_ruolo_admin_attivo(conn, user_id)) if riga else None
    finally:
        if close_on_exit:
            conn.close()


def conta_corsi_utente(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
) -> int:
    """Conta i corsi attivi e riservati per l'utente specificato."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        r = conn.execute(
            "SELECT COUNT(*) AS c FROM corsi_utente WHERE user_id = ? AND stato IN ('riservato', 'attivo')",
            (user_id,),
        ).fetchone()
        return int(r["c"]) if r else 0
    finally:
        if close_on_exit:
            conn.close()


def is_utente_eliminato(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
) -> bool:
    """Verifica se l'utente è stato eliminato."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        r = conn.execute("SELECT 1 FROM utenti_eliminati WHERE user_id = ?", (user_id,)).fetchone()
        if r is not None:
            return True
        try:
            job = conn.execute(
                "SELECT 1 FROM eliminazioni_account_job WHERE user_id = ? AND stato IN ('in_progress', 'completed')",
                (user_id,),
            ).fetchone()
            return job is not None
        except DB_OPERATIONAL_ERRORS:
            return False
    finally:
        if close_on_exit:
            conn.close()


def puo_riprendere_self_delete(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
) -> bool:
    """True SOLO se esiste un job self-delete aperto (in_progress/failed) non ancora finalizzato."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        if conn.execute("SELECT 1 FROM utenti_eliminati WHERE user_id = ?", (user_id,)).fetchone() is not None:
            return False
        try:
            job = conn.execute(
                """
                SELECT 1 FROM eliminazioni_account_job
                WHERE user_id = ?
                  AND richiesto_da_user_id = ?
                  AND stato IN ('in_progress', 'failed')
                """,
                (user_id, user_id),
            ).fetchone()
            return job is not None
        except DB_OPERATIONAL_ERRORS:
            return False
    finally:
        if close_on_exit:
            conn.close()


def elimina_utente_completo(
    db_source: Path | str | sqlite3.Connection,
    user_id: str,
) -> None:
    """Elimina tutti i dati dell'utente dal database e registra l'id tra gli eliminati."""
    close_on_exit = False
    if is_db_connection(db_source):
        conn = db_source
    else:
        conn = open_db(db_source)
        close_on_exit = True

    try:
        with db_transaction(conn):
            conn.execute("DELETE FROM utenti WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM corsi_utente WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM accessi_recenti WHERE user_id = ?", (user_id,))
            conn.execute(
                "DELETE FROM referral_accrediti WHERE invitato_user_id = ? OR invitante_user_id = ?",
                (user_id, user_id),
            )
            conn.execute(
                "DELETE FROM referral_log WHERE invitato_user_id = ? OR invitante_user_id = ?",
                (user_id, user_id),
            )
            conn.execute("DELETE FROM duelli_giocate WHERE user_id = ?", (user_id,))
            conn.execute(
                "DELETE FROM duelli WHERE creatore_id = ? OR avversario_id = ?",
                (user_id, user_id),
            )
            conn.execute("DELETE FROM rigenerazioni_corsi WHERE user_id = ?", (user_id,))
            try:
                inviti_rows = conn.execute(
                    "SELECT invito_id, email_dedup_key FROM inviti WHERE invitante_user_id = ? OR invitato_user_id = ?",
                    (user_id, user_id),
                ).fetchall()
                for row in inviti_rows:
                    inv_id = row["invito_id"]
                    dedup_key = row["email_dedup_key"]
                    if dedup_key:
                        conn.execute(
                            "DELETE FROM email_outbox WHERE tipo_destinatario = 'invitee' AND (transaction_id = ? OR dedup_key = ?)",
                            (inv_id, dedup_key),
                        )
                    else:
                        conn.execute(
                            "DELETE FROM email_outbox WHERE tipo_destinatario = 'invitee' AND transaction_id = ?",
                            (inv_id,),
                        )
                conn.execute(
                    "DELETE FROM inviti WHERE invitante_user_id = ? OR invitato_user_id = ?",
                    (user_id, user_id),
                )
            except DB_OPERATIONAL_ERRORS:
                pass
            try:
                conn.execute("DELETE FROM ruoli_admin WHERE user_id = ?", (user_id,))
            except DB_OPERATIONAL_ERRORS:
                pass

            adesso = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT OR REPLACE INTO utenti_eliminati (user_id, eliminato_il) VALUES (?, ?)",
                (user_id, adesso),
            )
    finally:
        if close_on_exit:
            conn.close()

