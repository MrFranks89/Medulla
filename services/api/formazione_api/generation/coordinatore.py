"""Coordinatore concorrenza multi-utente / multi-istanza con lease DB a scadenza e heartbeat (B4/P0)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import threading
from typing import Callable, Generator
import uuid

from ..account.db import (
    DB_INTEGRITY_ERRORS,
    DB_OPERATIONAL_ERRORS,
    applica_migrazioni,
    db_transaction,
    open_db,
    resolve_db_path,
)

DEFAULT_MAX_CONCURRENT_JOBS = 1
DEFAULT_LEASE_TTL_SECONDS = 240


class GenerationLeaseConflict(Exception):
    """Sollevata quando la stessa estrazione è già in corso o la capacità provider è occupata."""

    def __init__(self, code: str, message: str, *, stato_utente: str = 'in_attesa'):
        super().__init__(message)
        self.code = code
        self.stato_utente = stato_utente


def get_max_concurrent_jobs() -> int:
    raw = os.getenv('GENERATION_MAX_CONCURRENT_JOBS', '').strip()
    if raw:
        try:
            val = int(raw)
            if val >= 1:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_CONCURRENT_JOBS


def get_lease_ttl_seconds() -> int:
    raw = os.getenv('GENERATION_LEASE_TTL_SECONDS', '').strip()
    if raw:
        try:
            val = int(raw)
            if val >= 1:
                return val
        except ValueError:
            pass
    return DEFAULT_LEASE_TTL_SECONDS


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute('SELECT 1 FROM generazione_lease LIMIT 1').fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def _utc(dt: datetime | None) -> datetime:
    val = dt or datetime.now(timezone.utc)
    return val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val.astimezone(timezone.utc)


def rinnova_lease_generazione(
    db_target: Path | str | None,
    owner_token: str,
    *,
    ttl_seconds: int | None = None,
    now_utc: datetime | None = None,
) -> bool:
    """Rinnova atomicamente estrazione + slot provider filtrando per owner_token; False se perso."""
    now = _utc(now_utc)
    ttl = ttl_seconds if ttl_seconds is not None else get_lease_ttl_seconds()
    scade_iso = (now + timedelta(seconds=ttl)).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                'UPDATE generazione_lease SET scade_il = ? WHERE owner_token = ?',
                (scade_iso, owner_token),
            )
            return int(cur.rowcount or 0) >= 2
    except Exception:
        return False
    finally:
        conn.close()


def rilascia_lease_generazione(db_target: Path | str | None, owner_token: str) -> int:
    """Rilascia SOLO i record del proprio owner_token senza mai toccare un nuovo owner."""
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute('DELETE FROM generazione_lease WHERE owner_token = ?', (owner_token,))
            return int(cur.rowcount or 0)
    finally:
        conn.close()


class LeaseHandle:
    """Handle del lease attivo con heartbeat periodico e rilevamento perdita coordinamento."""

    def __init__(self, db_target: Path | str | None, owner_token: str, ttl_seconds: int):
        self.db_target = db_target
        self.owner_token = owner_token
        self.ttl_seconds = ttl_seconds
        self.lost = threading.Event()
        self._stop = threading.Event()
        self.renew_count = 0

    def is_lost(self) -> bool:
        return self.lost.is_set()

    def renew(self, now_utc: datetime | None = None) -> bool:
        ok = rinnova_lease_generazione(
            self.db_target,
            self.owner_token,
            ttl_seconds=self.ttl_seconds,
            now_utc=now_utc,
        )
        if ok:
            self.renew_count += 1
            return True
        self.lost.set()
        return False

    def __str__(self) -> str:
        return self.owner_token

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            return self.owner_token == other
        return super().__eq__(other)


@contextmanager
def acquisisci_lease_generazione(
    db_target: Path | str | None,
    *,
    user_id: str,
    extraction_id: str,
    now_utc: datetime | None = None,
    heartbeat_interval: float | None = None,
    clock: Callable[[], datetime] | None = None,
) -> Generator[LeaseHandle, None, None]:
    """Acquisisce atomicamente lease estrazione + slot provider e mantiene heartbeat periodico."""
    now = _utc(now_utc if now_utc is not None else (clock() if clock else None))
    now_iso = now.isoformat()
    ttl = get_lease_ttl_seconds()
    scade_iso = (now + timedelta(seconds=ttl)).isoformat()
    max_jobs = get_max_concurrent_jobs()
    owner_token = uuid.uuid4().hex
    ext_key = f'extraction:{user_id}:{extraction_id}'

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            conn.execute('DELETE FROM generazione_lease WHERE scade_il <= ?', (now_iso,))
            if conn.execute('SELECT 1 FROM generazione_lease WHERE lease_key = ?', (ext_key,)).fetchone():
                raise GenerationLeaseConflict(
                    'generation_in_progress',
                    "Un'altra generazione è già in corso per questo documento.",
                    stato_utente='in_corso',
                )
            slot_key: str | None = None
            for idx in range(max_jobs):
                candidato = f'provider_slot:{idx}'
                if not conn.execute('SELECT 1 FROM generazione_lease WHERE lease_key = ?', (candidato,)).fetchone():
                    slot_key = candidato
                    break
            if slot_key is None:
                raise GenerationLeaseConflict(
                    'generation_queued_busy',
                    'Il servizio di generazione sta elaborando un’altra richiesta: attendi qualche istante e riprova.',
                    stato_utente='in_attesa',
                )
            try:
                for k in (ext_key, slot_key):
                    conn.execute(
                        """
                        INSERT INTO generazione_lease (lease_key, owner_token, user_id, extraction_id, stato, creato_il, scade_il)
                        VALUES (?, ?, ?, ?, 'running', ?, ?)
                        """,
                        (k, owner_token, user_id, extraction_id, now_iso, scade_iso),
                    )
            except DB_INTEGRITY_ERRORS as err:
                raise GenerationLeaseConflict(
                    'generation_in_progress',
                    "Un'altra generazione è già in corso: attendi che finisca.",
                    stato_utente='in_attesa',
                ) from err
    finally:
        conn.close()

    handle = LeaseHandle(db_target, owner_token, ttl)
    interval = heartbeat_interval if heartbeat_interval is not None else max(0.5, min(ttl / 3.0, 30.0))

    def _heartbeat_loop() -> None:
        while not handle._stop.wait(interval):
            if not handle.renew(clock() if clock else None):
                break

    hb_thread = threading.Thread(
        target=_heartbeat_loop,
        name=f'lease-hb-{owner_token[:8]}',
        daemon=True,
    )
    hb_thread.start()
    try:
        yield handle
    finally:
        handle._stop.set()
        hb_thread.join(timeout=2.0)
        try:
            rilascia_lease_generazione(db_target, owner_token)
        except Exception:
            pass
