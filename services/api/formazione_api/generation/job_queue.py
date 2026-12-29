"""Coda FIFO reale per job asincroni di generazione (Punto 2.3), integrata con liveness Fase 1 e lock condiviso."""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
from typing import Callable, Generator

from ..account.db import DB_OPERATIONAL_ERRORS, open_db, resolve_db_path
from .coordinatore import get_max_concurrent_jobs
from .job_liveness import ACTIVE_JOB_STATES
from .jobs import ottieni_job

logger = logging.getLogger("formazione_api.job_queue")

_COND = threading.Condition()
_QUEUE: deque[str] = deque()
_ACTIVE: set[str] = set()


def _slot_provider_db_pieno(db_target: Path | str | None, max_jobs: int) -> bool:
    """True se tutti gli slot provider nel DB risultano occupati da lease non scaduti."""
    try:
        conn = open_db(resolve_db_path(db_target))
    except Exception:
        return False
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM generazione_lease WHERE lease_key LIKE 'provider_slot:%' AND scade_il > ?",
            (now_iso,),
        ).fetchone()
        return int(row["n"] if row else 0) >= max_jobs
    except DB_OPERATIONAL_ERRORS:
        return False
    finally:
        conn.close()


def _job_cancellato_o_terminale(db_target: Path | str | None, job_id: str, user_id: str) -> bool:
    try:
        rec = ottieni_job(db_target, job_id, user_id=user_id, verifica_lease_attivo=False)
        return rec is None or rec.get("stato") not in ACTIVE_JOB_STATES
    except Exception:
        logger.warning("Verifica stato coda fallita per job %s", job_id, exc_info=True)
        return False


def rimuovi_dalla_coda(job_id: str) -> None:
    """Rimuove un job annullato dalla coda FIFO e sveglia immediatamente i job successivi."""
    with _COND:
        try:
            _QUEUE.remove(job_id)
        except ValueError:
            pass
        _COND.notify_all()


def notifica_coda() -> None:
    with _COND:
        _COND.notify_all()


@contextmanager
def turno_coda_generazione(
    *,
    job_id: str,
    db_target: Path | str | None,
    user_id: str,
    annullamento: Callable[[], bool],
    lock_occupato: Callable[[], bool],
) -> Generator[bool, None, None]:
    """Accoda il job in ordine FIFO finché non si libera uno slot di generazione e il lock condiviso."""
    acquired = False
    with _COND:
        if job_id not in _QUEUE:
            _QUEUE.append(job_id)
        try:
            while True:
                if annullamento() or _job_cancellato_o_terminale(db_target, job_id, user_id):
                    try:
                        _QUEUE.remove(job_id)
                    except ValueError:
                        pass
                    _COND.notify_all()
                    break

                max_jobs = get_max_concurrent_jobs()
                is_head = bool(_QUEUE) and _QUEUE[0] == job_id
                if is_head and len(_ACTIVE) < max_jobs and not lock_occupato() and not _slot_provider_db_pieno(db_target, max_jobs):
                    _QUEUE.popleft()
                    _ACTIVE.add(job_id)
                    acquired = True
                    break

                _COND.wait(timeout=0.1)
        except Exception:
            try:
                _QUEUE.remove(job_id)
            except ValueError:
                pass
            _COND.notify_all()
            raise

    try:
        yield acquired
    finally:
        if acquired:
            with _COND:
                _ACTIVE.discard(job_id)
                _COND.notify_all()
