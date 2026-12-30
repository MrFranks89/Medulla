"""Worker/scheduler atomico con lease per retry automatico di email_outbox (M3)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import inspect
import logging
from pathlib import Path
import threading
import uuid
from typing import Any, Callable

from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, get_db_engine, open_db, resolve_db_path
from .email_adapters import PermanentEmailError, create_email_provider
from .email_outbox import (
    EmailProvider,
    EmailProviderDisabledError,
    NoopEmailProvider,
    sanifica_errore_email,
)
from .email_templates import costruisci_html_invito_da_testo

logger = logging.getLogger("formazione_api.email_worker")


def _utc(dt: datetime | None) -> datetime:
    val = dt or datetime.now(timezone.utc)
    return val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val.astimezone(timezone.utc)


def claim_outbox_batch(
    db_target: Path | str | None,
    *,
    worker_id: str,
    lease_seconds: int = 60,
    max_batch: int = 10,
    only_dedup_key: str | None = None,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Preleva atomicamente fino a `max_batch` email proteggendole con lease `locked_by`/`locked_until`."""
    now = _utc(now_utc)
    now_iso = now.isoformat()
    lease_until = (now + timedelta(seconds=max(5, int(lease_seconds)))).isoformat()

    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            conn.execute("SELECT locked_by, auto_dispatch FROM email_outbox LIMIT 1").fetchone()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)

        with db_transaction(conn):
            if only_dedup_key:
                rows = conn.execute(
                    """
                    SELECT * FROM email_outbox
                    WHERE dedup_key = ?
                      AND auto_dispatch = 1
                      AND stato IN ('pending', 'retry_wait')
                      AND (prossimo_tentativo_il IS NULL OR prossimo_tentativo_il <= ?)
                      AND (locked_until IS NULL OR locked_until <= ?)
                    LIMIT 1
                    """,
                    (only_dedup_key, now_iso, now_iso),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM email_outbox
                    WHERE auto_dispatch = 1
                      AND stato IN ('pending', 'retry_wait')
                      AND (prossimo_tentativo_il IS NULL OR prossimo_tentativo_il <= ?)
                      AND (locked_until IS NULL OR locked_until <= ?)
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (now_iso, now_iso, max_batch),
                ).fetchall()
            claimed: list[dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                cur = conn.execute(
                    """
                    UPDATE email_outbox
                    SET locked_by = ?, locked_until = ?
                    WHERE id = ?
                      AND auto_dispatch = 1
                      AND stato IN ('pending', 'retry_wait')
                      AND (locked_until IS NULL OR locked_until <= ?)
                    """,
                    (worker_id, lease_until, item["id"], now_iso),
                )
                if cur.rowcount == 1:
                    item["locked_by"] = worker_id
                    item["locked_until"] = lease_until
                    claimed.append(item)
            return claimed
    finally:
        conn.close()


def _annota_pending_non_inviabili(
    db_target: Path | str | None,
    messaggio: str,
    *,
    only_dedup_key: str | None = None,
) -> int:
    """Annota le email pendenti non inviabili; blocca auto_dispatch=0 sugli inviti ('invitee')."""
    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            with db_transaction(conn):
                if only_dedup_key:
                    cur = conn.execute(
                        """
                        UPDATE email_outbox
                        SET ultimo_errore = ?,
                            auto_dispatch = CASE WHEN tipo_destinatario = 'invitee' THEN 0 ELSE auto_dispatch END
                        WHERE dedup_key = ? AND stato IN ('pending', 'retry_wait')
                        """,
                        (messaggio[:300], only_dedup_key),
                    )
                else:
                    cur = conn.execute(
                        """
                        UPDATE email_outbox
                        SET ultimo_errore = COALESCE(NULLIF(ultimo_errore, ''), ?),
                            auto_dispatch = CASE WHEN tipo_destinatario = 'invitee' THEN 0 ELSE auto_dispatch END
                        WHERE stato IN ('pending', 'retry_wait')
                          AND (ultimo_errore IS NULL OR ultimo_errore = '' OR tipo_destinatario = 'invitee')
                        """,
                        (messaggio[:300],),
                    )
                return int(cur.rowcount or 0)
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            return 0
    finally:
        conn.close()


def process_outbox_worker_tick(
    db_target: Path | str | None,
    *,
    worker_id: str | None = None,
    provider: EmailProvider | None = None,
    lease_seconds: int = 60,
    max_batch: int = 10,
    only_dedup_key: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Esegue un ciclo di invio atomico: 2 worker concorrenti non inviano mai la stessa email."""
    wid = worker_id or f"worker-{uuid.uuid4().hex[:10]}"
    if provider is not None:
        prov = provider
    else:
        try:
            prov = create_email_provider()
        except (PermanentEmailError, ValueError) as exc:
            err_safe = f"EMAIL_CONFIG_INCOMPLETE: {sanifica_errore_email(exc)}"
            logger.warning("email_outbox_worker: provider email non valido o incompleto: %s", err_safe)
            _annota_pending_non_inviabili(db_target, err_safe, only_dedup_key=only_dedup_key)
            return {"claimed": 0, "sent": 0, "retry_wait": 0, "failed": 0}

    if isinstance(prov, NoopEmailProvider):
        msg = "EMAIL_PROVIDER_NOT_CONFIGURED: invio disabilitato (EMAIL_PROVIDER=noop)."
        if only_dedup_key is None and get_db_engine() == "sqlite" and not resolve_db_path(db_target).exists():
            return {"claimed": 0, "sent": 0, "retry_wait": 0, "failed": 0}
        annotated = _annota_pending_non_inviabili(db_target, msg, only_dedup_key=only_dedup_key)
        if annotated > 0 or only_dedup_key is not None:
            logger.info("email_outbox_worker: skip dispatch (EMAIL_PROVIDER=noop; messaggi lasciati pending).")
        return {"claimed": 0, "sent": 0, "retry_wait": 0, "failed": 0}

    now = _utc(now_utc)
    now_iso = now.isoformat()

    batch = claim_outbox_batch(
        db_target,
        worker_id=wid,
        lease_seconds=lease_seconds,
        max_batch=max_batch,
        only_dedup_key=only_dedup_key,
        now_utc=now,
    )
    sent_count = 0
    retry_count = 0
    failed_count = 0

    for item in batch:
        tentativi = int(item["tentativi"]) + 1
        max_t = int(item["max_tentativi"])
        try:
            body_html = (
                costruisci_html_invito_da_testo(item["oggetto"], item["corpo_testo"])
                if item.get("tipo_destinatario") == "invitee"
                else None
            )
            send_kwargs: dict[str, Any] = {
                "to_email": item["destinatario_email"],
                "subject": item["oggetto"],
                "body_text": item["corpo_testo"],
            }
            if body_html:
                try:
                    sig = inspect.signature(prov.send)
                    if "body_html" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        send_kwargs["body_html"] = body_html
                except (TypeError, ValueError):
                    pass
            prov.send(**send_kwargs)
            conn = open_db(resolve_db_path(db_target))
            try:
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = 'sent', tentativi = ?, ultimo_errore = NULL,
                            prossimo_tentativo_il = NULL, inviato_il = ?,
                            locked_by = NULL, locked_until = NULL
                        WHERE id = ? AND locked_by = ?
                        """,
                        (tentativi, now_iso, item["id"], wid),
                    )
            finally:
                conn.close()
            sent_count += 1
        except EmailProviderDisabledError as exc:
            err_safe = sanifica_errore_email(exc)
            conn = open_db(resolve_db_path(db_target))
            try:
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = 'pending', auto_dispatch = 0, ultimo_errore = ?,
                            locked_by = NULL, locked_until = NULL
                        WHERE id = ? AND locked_by = ?
                        """,
                        (err_safe, item["id"], wid),
                    )
            finally:
                conn.close()
        except PermanentEmailError as exc:
            err_safe = sanifica_errore_email(exc)
            conn = open_db(resolve_db_path(db_target))
            try:
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = 'failed', tentativi = ?, ultimo_errore = ?,
                            prossimo_tentativo_il = NULL, locked_by = NULL, locked_until = NULL
                        WHERE id = ? AND locked_by = ?
                        """,
                        (tentativi, err_safe, item["id"], wid),
                    )
            finally:
                conn.close()
            failed_count += 1
        except Exception as exc:
            err_safe = sanifica_errore_email(exc)
            if tentativi >= max_t:
                nuovo_stato = "failed"
                next_try = None
                failed_count += 1
            else:
                nuovo_stato = "retry_wait"
                backoff_s = min(3600, 30 * (2 ** (tentativi - 1)))
                next_try = (now + timedelta(seconds=backoff_s)).isoformat()
                retry_count += 1
            conn = open_db(resolve_db_path(db_target))
            try:
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = ?, tentativi = ?, ultimo_errore = ?,
                            prossimo_tentativo_il = ?, locked_by = NULL, locked_until = NULL
                        WHERE id = ? AND locked_by = ?
                        """,
                        (nuovo_stato, tentativi, err_safe, next_try, item["id"], wid),
                    )
            finally:
                conn.close()

    return {"claimed": len(batch), "sent": sent_count, "retry_wait": retry_count, "failed": failed_count}


class EmailOutboxWorker:
    """Scheduler di background con spegnimento controllato per retry automatico email_outbox."""

    def __init__(
        self,
        db_target: Path | str | None,
        *,
        provider: EmailProvider | None = None,
        provider_getter: Callable[[], EmailProvider | None] | None = None,
        poll_interval: float = 15.0,
        lease_seconds: int = 60,
        max_batch: int = 10,
        worker_id: str | None = None,
    ):
        self.db_target = db_target
        self.provider = provider
        self.provider_getter = provider_getter
        self.poll_interval = max(0.05, float(poll_interval))
        self.lease_seconds = lease_seconds
        self.max_batch = max_batch
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:10]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"email-outbox-{self.worker_id}",
            daemon=True,
        )
        self._thread.start()

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                prov = self.provider_getter() if self.provider_getter is not None else self.provider
                process_outbox_worker_tick(
                    self.db_target,
                    worker_id=self.worker_id,
                    provider=prov,
                    lease_seconds=self.lease_seconds,
                    max_batch=self.max_batch,
                )
            except Exception as exc:
                logger.warning("email_outbox_worker tick failed: %s", type(exc).__name__)
            self._stop.wait(self.poll_interval)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)


if __name__ == "__main__":
    import signal

    worker = EmailOutboxWorker(None)

    def _handle_sig(_signum, _frame):
        worker.stop()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)
    worker.start()
    while not worker._stop.is_set():
        worker._stop.wait(1.0)
