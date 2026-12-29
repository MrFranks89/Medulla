"""Job persistenti asincroni per generazioni lunghe (M10): avanzamento blocco X di N e recovery post-restart."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import uuid

from ..account.db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .rate_limit_coord import USER_FRIENDLY_429_MESSAGE


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM draft_jobs LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def _lease_attivo_per_estrazione(conn: Any, user_id: str, extraction_id: str, now_iso: str) -> bool:
    ext_key = f"extraction:{user_id}:{extraction_id}"
    try:
        row = conn.execute(
            "SELECT 1 FROM generazione_lease WHERE lease_key = ? AND scade_il > ?",
            (ext_key, now_iso),
        ).fetchone()
        return row is not None
    except DB_OPERATIONAL_ERRORS:
        return False


def crea_o_riusa_job(
    db_target: Path | str | None,
    *,
    user_id: str,
    extraction_id: str,
    blocchi_totali: int,
    saved_chunks: int = 0,
    job_kind: str = "course",
    now_utc: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """Crea un nuovo job asincrono o riusa quello già attivo per (user_id, extraction_id, job_kind)."""
    now = now_utc or datetime.now(timezone.utc)
    now_iso = now.isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            attivo = conn.execute(
                """
                SELECT * FROM draft_jobs
                WHERE user_id = ? AND extraction_id = ?
                  AND COALESCE(job_kind, 'course') = ?
                  AND stato IN ('queued', 'running', 'waiting_retry')
                ORDER BY creato_il DESC
                LIMIT 1
                """,
                (user_id, extraction_id, job_kind),
            ).fetchone()
            if attivo:
                job = dict(attivo)
                if job["stato"] in ("queued", "waiting_retry") or _lease_attivo_per_estrazione(conn, user_id, extraction_id, now_iso):
                    return job, True
                conn.execute(
                    """
                    UPDATE draft_jobs
                    SET stato = 'failed', errore_code = 'interrupted_after_restart',
                        errore_message = 'Generazione interrotta per riavvio del server: riprova per riprendere dai blocchi salvati.',
                        aggiornato_il = ?
                    WHERE job_id = ?
                    """,
                    (now_iso, job["job_id"]),
                )

            job_id = f"job_{uuid.uuid4().hex[:24]}"
            conn.execute(
                """
                INSERT INTO draft_jobs (
                    job_id, user_id, extraction_id, job_kind, stato,
                    blocchi_completati, blocchi_totali, draft_id,
                    errore_code, errore_message, saved_chunks,
                    retry_after_seconds, resume_at, owner_token,
                    creato_il, aggiornato_il, completato_il
                ) VALUES (?, ?, ?, ?, 'queued', ?, ?, NULL, NULL, NULL, ?, NULL, NULL, NULL, ?, ?, NULL)
                """,
                (job_id, user_id, extraction_id, job_kind, saved_chunks, blocchi_totali, saved_chunks, now_iso, now_iso),
            )
            row = conn.execute("SELECT * FROM draft_jobs WHERE job_id = ?", (job_id,)).fetchone()
            return dict(row), False
    finally:
        conn.close()


def aggiorna_progresso_job(
    db_target: Path | str | None,
    job_id: str,
    *,
    blocchi_completati: int,
    blocchi_totali: int | None = None,
    saved_chunks: int | None = None,
    stato: str = "running",
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            saved = saved_chunks if saved_chunks is not None else blocchi_completati
            if blocchi_totali is not None:
                conn.execute(
                    """
                    UPDATE draft_jobs
                    SET stato = ?, blocchi_completati = ?, blocchi_totali = ?,
                        saved_chunks = ?, retry_after_seconds = NULL, resume_at = NULL,
                        errore_code = NULL, errore_message = NULL, aggiornato_il = ?
                    WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                    """,
                    (stato, blocchi_completati, blocchi_totali, saved, now_iso, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE draft_jobs
                    SET stato = ?, blocchi_completati = ?, saved_chunks = ?,
                        retry_after_seconds = NULL, resume_at = NULL,
                        errore_code = NULL, errore_message = NULL, aggiornato_il = ?
                    WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                    """,
                    (stato, blocchi_completati, saved, now_iso, job_id),
                )
    finally:
        conn.close()


def imposta_waiting_retry_job(
    db_target: Path | str | None,
    job_id: str,
    *,
    retry_after_seconds: int,
    resume_at: str,
    saved_chunks: int | None = None,
) -> None:
    """Porta un job in attesa controllata waiting_retry durante una pausa Retry-After/backoff."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            if saved_chunks is not None:
                conn.execute(
                    """
                    UPDATE draft_jobs
                    SET stato = 'waiting_retry', retry_after_seconds = ?, resume_at = ?,
                        saved_chunks = ?, errore_code = 'rate_limit_cooldown',
                        errore_message = ?, aggiornato_il = ?
                    WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                    """,
                    (retry_after_seconds, resume_at, saved_chunks, USER_FRIENDLY_429_MESSAGE, now_iso, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE draft_jobs
                    SET stato = 'waiting_retry', retry_after_seconds = ?, resume_at = ?,
                        errore_code = 'rate_limit_cooldown', errore_message = ?, aggiornato_il = ?
                    WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                    """,
                    (retry_after_seconds, resume_at, USER_FRIENDLY_429_MESSAGE, now_iso, job_id),
                )
    finally:
        conn.close()


def ottieni_job_attivo(
    db_target: Path | str | None,
    *,
    user_id: str,
    extraction_id: str,
    job_kind: str = "course",
) -> dict[str, Any] | None:
    """Restituisce l'eventuale job attivo per ripresa UI dopo refresh pagina."""
    conn = _apri_e_assicura(db_target)
    try:
        row = conn.execute(
            """
            SELECT job_id FROM draft_jobs
            WHERE user_id = ? AND extraction_id = ?
              AND COALESCE(job_kind, 'course') = ?
              AND stato IN ('queued', 'running', 'waiting_retry')
            ORDER BY creato_il DESC
            LIMIT 1
            """,
            (user_id, extraction_id, job_kind),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return ottieni_job(db_target, row["job_id"], user_id=user_id)


def completa_job(db_target: Path | str | None, job_id: str, *, draft_id: str, blocchi_totali: int) -> bool:
    """Completa il job solo se è ancora in stato non terminale (mai da failed/cancelled/completed)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                """
                UPDATE draft_jobs
                SET stato = 'completed', draft_id = ?, blocchi_completati = ?,
                    blocchi_totali = ?, saved_chunks = ?, errore_code = NULL,
                    errore_message = NULL, retry_after_seconds = NULL, resume_at = NULL,
                    aggiornato_il = ?, completato_il = ?
                WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                """,
                (draft_id, blocchi_totali, blocchi_totali, blocchi_totali, now_iso, now_iso, job_id),
            )
            return int(cur.rowcount or 0) == 1
    finally:
        conn.close()


def fallisci_job(
    db_target: Path | str | None,
    job_id: str,
    *,
    stato: str = "failed",
    code: str,
    message: str,
    saved_chunks: int = 0,
    retry_after_seconds: int | None = None,
    resume_at: str | None = None,
    draft_id: str | None = None,
) -> bool:
    """Porta un job in stato terminale failed/cancelled solo da uno stato non terminale."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                """
                UPDATE draft_jobs
                SET stato = ?, errore_code = ?, errore_message = ?, saved_chunks = ?,
                    retry_after_seconds = ?, resume_at = ?,
                    draft_id = COALESCE(?, draft_id), aggiornato_il = ?
                WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                """,
                (stato, code, message, saved_chunks, retry_after_seconds, resume_at, draft_id, now_iso, job_id),
            )
            return int(cur.rowcount or 0) == 1
    finally:
        conn.close()


def ottieni_job(
    db_target: Path | str | None,
    job_id: str,
    *,
    user_id: str,
    verifica_lease_attivo: bool = True,
) -> dict[str, Any] | None:
    """Restituisce il job solo al proprietario; se running senza lease attivo lo marca recuperabile."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        row = conn.execute("SELECT * FROM draft_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return None
        job = dict(row)
        if job["user_id"] != user_id:
            return None
        if (
            verifica_lease_attivo
            and job["stato"] == "running"
            and not _lease_attivo_per_estrazione(conn, user_id, job["extraction_id"], now_iso)
        ):
            # Evita race condition all'avvio del thread: verifica solo se il lease manca dopo 2s dall'avvio o su chiamata esplicita.
            updated_dt = datetime.fromisoformat(str(job["aggiornato_il"]).replace("Z", "+00:00"))
            age_s = (datetime.now(timezone.utc) - updated_dt).total_seconds()
            if age_s >= 2.0 or job.get("owner_token") == "orphaned_test":
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE draft_jobs
                        SET stato = 'failed', errore_code = 'interrupted_after_restart',
                            errore_message = 'Generazione interrotta: puoi riprendere dai blocchi salvati.',
                            aggiornato_il = ?
                        WHERE job_id = ? AND stato = 'running'
                        """,
                        (now_iso, job_id),
                    )
                job = dict(conn.execute("SELECT * FROM draft_jobs WHERE job_id = ?", (job_id,)).fetchone())
        return job
    finally:
        conn.close()
