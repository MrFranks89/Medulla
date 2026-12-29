"""Liveness per singolo job di generazione (owner_token + heartbeat su draft_jobs)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import threading
from typing import Any, Generator
import uuid

from ..account.db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path

logger = logging.getLogger("formazione_api.job_liveness")

ACTIVE_JOB_STATES = ("queued", "running", "waiting_retry")
DEFAULT_JOB_HEARTBEAT_SECONDS = 5.0
DEFAULT_JOB_STALE_SECONDS = 15.0
DEFAULT_JOB_STARTUP_GRACE_SECONDS = 10.0
DEFAULT_UNOWNED_RUNNING_GRACE_SECONDS = 2.0


def _read_float_env(name: str, default: float, *, minimum: float) -> float:
    raw = os.getenv(name, "").strip()
    if raw:
        try:
            val = float(raw)
            if val >= minimum:
                return val
        except ValueError:
            pass
    return default


def get_job_heartbeat_interval_seconds() -> float:
    return _read_float_env("GENERATION_JOB_HEARTBEAT_SECONDS", DEFAULT_JOB_HEARTBEAT_SECONDS, minimum=0.05)


def get_job_stale_seconds() -> float:
    hb = get_job_heartbeat_interval_seconds()
    default = max(DEFAULT_JOB_STALE_SECONDS, hb * 3.0)
    return _read_float_env("GENERATION_JOB_STALE_SECONDS", default, minimum=0.3)


def get_job_startup_grace_seconds() -> float:
    return _read_float_env("GENERATION_JOB_STARTUP_GRACE_SECONDS", DEFAULT_JOB_STARTUP_GRACE_SECONDS, minimum=0.3)


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM draft_jobs LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def _parse_utc(raw: Any, fallback: datetime) -> datetime:
    if not raw:
        return fallback
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return fallback


def job_e_orfano(job: dict[str, Any], now_utc: datetime | None = None) -> bool:
    """Valuta se un job non terminale non ha più un esecutore vivo, indipendentemente dal lease condiviso."""
    stato = str(job.get("stato") or "")
    if stato not in ACTIVE_JOB_STATES:
        return False
    owner_token = job.get("owner_token")
    if owner_token == "orphaned_test":
        return True

    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    updated_dt = _parse_utc(job.get("aggiornato_il") or job.get("creato_il"), now)
    age_s = (now - updated_dt).total_seconds()

    if owner_token:
        return age_s >= get_job_stale_seconds()
    if stato == "running":
        return age_s >= DEFAULT_UNOWNED_RUNNING_GRACE_SECONDS
    if stato == "queued":
        return age_s >= get_job_startup_grace_seconds()
    return age_s >= get_job_stale_seconds()


def _imposta_owner_job(db_target: Path | str | None, job_id: str, owner_token: str) -> bool:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                """
                UPDATE draft_jobs
                SET owner_token = ?, aggiornato_il = ?
                WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')
                """,
                (owner_token, now_iso, job_id),
            )
            return int(cur.rowcount or 0) == 1
    finally:
        conn.close()


def _rinnova_battito_job(db_target: Path | str | None, job_id: str, owner_token: str) -> bool:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                """
                UPDATE draft_jobs
                SET aggiornato_il = ?
                WHERE job_id = ? AND owner_token = ? AND stato IN ('queued', 'running', 'waiting_retry')
                """,
                (now_iso, job_id, owner_token),
            )
            return int(cur.rowcount or 0) == 1
    finally:
        conn.close()


def _rilascia_owner_job(db_target: Path | str | None, job_id: str, owner_token: str) -> None:
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            conn.execute(
                """
                UPDATE draft_jobs
                SET owner_token = NULL
                WHERE job_id = ? AND owner_token = ? AND stato IN ('queued', 'running', 'waiting_retry')
                """,
                (job_id, owner_token),
            )
    finally:
        conn.close()


@contextmanager
def mantieni_job_vivo(
    db_target: Path | str | None,
    job_id: str,
    *,
    interval_seconds: float | None = None,
) -> Generator[str, None, None]:
    """Assegna un owner_token al job e ne rinnova periodicamente aggiornato_il finché l'esecutore è attivo."""
    owner_token = uuid.uuid4().hex
    interval = interval_seconds if interval_seconds is not None else get_job_heartbeat_interval_seconds()
    stop_event = threading.Event()
    _imposta_owner_job(db_target, job_id, owner_token)

    def _heartbeat_loop() -> None:
        while not stop_event.wait(interval):
            try:
                if not _rinnova_battito_job(db_target, job_id, owner_token):
                    break
            except Exception:
                logger.warning("Rinnovo battito job %s fallito temporaneamente", job_id, exc_info=True)

    hb_thread = threading.Thread(target=_heartbeat_loop, name=f"job-hb-{job_id[:10]}", daemon=True)
    hb_thread.start()
    try:
        yield owner_token
    finally:
        stop_event.set()
        hb_thread.join(timeout=2.0)
        try:
            _rilascia_owner_job(db_target, job_id, owner_token)
        except Exception:
            logger.warning("Rilascio owner_token job %s fallito", job_id, exc_info=True)
