"""Outbox email idempotente con provider mock/configurabile e retry controllato (Parte E)."""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from .config import get_admin_emails
from .db import DB_INTEGRITY_ERRORS, DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path

logger = logging.getLogger("formazione_api.email")
ROME_TZ = ZoneInfo("Europe/Rome")
MAX_EMAIL_RETRIES = 5

_SECRET_RE = re.compile(
    r"(bearer\s+[A-Za-z0-9._-]+|sk-[A-Za-z0-9_-]+|postgres(?:ql)?://\S+|mysql://\S+|password\s*=\s*\S+)",
    re.IGNORECASE,
)


class EmailProvider(Protocol):
    """Adattatore email configurabile lato server (nei test sempre MockEmailProvider)."""

    def send(self, *, to_email: str, subject: str, body_text: str) -> None: ...


class MockEmailProvider:
    """Provider fittizio per test locali/CI: nessun invio reale, traccia completa in memoria."""

    def __init__(self, *, fail_times: int = 0, fail_always: bool = False):
        self.sent: list[dict[str, str]] = []
        self.attempts: int = 0
        self._fail_times = fail_times
        self._fail_always = fail_always

    def send(self, *, to_email: str, subject: str, body_text: str) -> None:
        self.attempts += 1
        if self._fail_always or self.attempts <= self._fail_times:
            raise RuntimeError("Errore temporaneo provider SMTP mock.")
        self.sent.append({"to": to_email, "subject": subject, "body": body_text})


class NoopEmailProvider:
    """Provider di default sicuro: non invia email reali se non configurato esplicitamente."""

    def send(self, *, to_email: str, subject: str, body_text: str) -> None:
        logger.info("email_outbox.noop: destinatario registrato senza invio reale (subject=%s)", subject)


def sanifica_errore_email(exc: BaseException) -> str:
    msg = f"{type(exc).__name__}: {exc}"
    msg = _SECRET_RE.sub("[REDACTED]", msg)
    return msg[:300]


def get_admin_notification_email() -> str:
    raw = os.getenv("ADMIN_NOTIFICATION_EMAIL", "").strip()
    if raw:
        return raw
    admins = sorted(get_admin_emails())
    if admins:
        return admins[0]
    return "admin@medulla.local"


def get_support_contact() -> str | None:
    email = os.getenv("SUPPORT_EMAIL", "").strip()
    url = os.getenv("SUPPORT_URL", "").strip()
    parts = [p for p in (email, url) if p]
    return " · ".join(parts) if parts else None


def _format_eur(cents: int) -> str:
    return f"{cents / 100:.2f} EUR"


def _format_rome_time(iso_utc: str) -> str:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ROME_TZ).strftime("%d/%m/%Y %H:%M %Z")


def componi_email_admin(
    tx: dict[str, Any],
    *,
    voucher_applicato: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Email amministratore (E2): dati essenziali transazione senza PII o segreti superflui."""
    piano_label = str(tx["piano"]).upper()
    subject = f"[Medulla] Acquisto confermato {piano_label} — {tx['transaction_id']}"
    lines = [
        "Notifica automatica di acquisto confermato su Medulla.",
        f"- Pacchetto: {piano_label}",
        f"- Account interno (user_id): {tx['user_id']}",
        f"- Importo finale: {_format_eur(int(tx['importo_finale_centesimi']))}",
        f"- Importo listino: {_format_eur(int(tx['importo_listino_centesimi']))}",
        f"- Valuta: {tx.get('valuta', 'EUR')}",
        f"- ID transazione: {tx['transaction_id']}",
        f"- Data/ora conferma: {_format_rome_time(tx['completato_il'])}",
    ]
    if voucher_applicato or int(tx.get("sconto_centesimi", 0)) > 0:
        lines.append(f"- Sconto applicato: {_format_eur(int(tx.get('sconto_centesimi', 0)))}")
        if voucher_applicato:
            lines.append(f"- Voucher applicato: {voucher_applicato.get('voucher_id')} ({voucher_applicato.get('modalita_uso')})")
    else:
        lines.append("- Voucher/sconto applicato: nessuno")
    return subject, "\n".join(lines)


def componi_email_acquirente(
    tx: dict[str, Any],
    *,
    voucher_generato: dict[str, Any] | None = None,
    voucher_applicato: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Email acquirente di ringraziamento e conferma (senza promesse di voucher immediato su acquisto Ultra)."""
    piano_label = str(tx["piano"]).capitalize()
    periodo_mesi = int(tx.get("periodo_mesi", 1))
    durata = "1 mese" if periodo_mesi == 1 else f"{periodo_mesi} mesi"
    subject = f"Grazie per il tuo acquisto Medulla {piano_label}"
    lines = [
        f"Grazie per aver scelto Medulla {piano_label}!",
        "",
        "Riepilogo del tuo ordine:",
        f"- Pacchetto acquistato: Medulla {piano_label}",
        f"- Importo pagato: {_format_eur(int(tx['importo_finale_centesimi']))}",
        f"- Durata/periodo: {durata}",
        f"- Data di attivazione: {_format_rome_time(tx['completato_il'])}",
        f"- Riferimento transazione: {tx['transaction_id']}",
    ]
    if int(tx.get("sconto_centesimi", 0)) > 0:
        lines.append(f"- Sconto / voucher applicato: -{_format_eur(int(tx['sconto_centesimi']))}")
    support = get_support_contact()
    if support:
        lines.extend(["", f"Assistenza: {support}"])
    return subject, "\n".join(lines)


def _inserisci_outbox_idempotente(
    conn: Any,
    *,
    dedup_key: str,
    transaction_id: str,
    tipo_destinatario: str,
    destinatario_email: str,
    oggetto: str,
    corpo_testo: str,
    now_iso: str,
) -> bool:
    """Inserisce una riga in email_outbox senza mai silenziare errori di schema/CHECK.

    Usa verifica esplicita su dedup_key (e rilancia qualsiasi IntegrityError non dovuto a duplicato
    di dedup_key) al posto di INSERT OR IGNORE, così violazioni CHECK/NOT NULL emergono sempre.
    Restituisce True se inserita, False se già presente per lo stesso dedup_key.
    """
    esistente = conn.execute(
        "SELECT id FROM email_outbox WHERE dedup_key = ?",
        (dedup_key,),
    ).fetchone()
    if esistente is not None:
        return False

    try:
        conn.execute(
            """
            INSERT INTO email_outbox (
                dedup_key, transaction_id, tipo_destinatario, destinatario_email,
                oggetto, corpo_testo, stato, tentativi, max_tentativi,
                ultimo_errore, prossimo_tentativo_il, creato_il, inviato_il
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', 0, ?, NULL, ?, ?, NULL)
            """,
            (
                dedup_key,
                transaction_id,
                tipo_destinatario,
                destinatario_email,
                oggetto,
                corpo_testo,
                MAX_EMAIL_RETRIES,
                now_iso,
                now_iso,
            ),
        )
        return True
    except DB_INTEGRITY_ERRORS:
        # Unico caso idempotente tollerato: race concorrente sullo stesso dedup_key.
        # Qualsiasi altro vincolo (es. CHECK su tipo_destinatario o NOT NULL) DEVE esplodere.
        dup = conn.execute(
            "SELECT id FROM email_outbox WHERE dedup_key = ?",
            (dedup_key,),
        ).fetchone()
        if dup is not None:
            return False
        raise


def accoda_email_voucher_maturato(
    conn: Any,
    *,
    owner_email: str,
    voucher: dict[str, Any],
    pro_transaction_id: str,
    now_utc: datetime | None = None,
) -> str:
    """Notifica idempotente al proprietario Ultra quando un invitato attiva Pro (5,00 EUR fissi, zero PII)."""
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    dedup_key = f"{pro_transaction_id}:voucher_owner"
    subject = "Hai maturato un voucher Medulla da 5,00 EUR"
    body = "\n".join([
        "Un utente invitato con il tuo codice referral ha attivato Medulla Pro.",
        "",
        "Nella tua area account è ora disponibile un voucher da 5,00 EUR fissi (codice: "
        f"{voucher['codice']}), utilizzabile una sola volta:",
        "- sul rinnovo del tuo abbonamento Ultra del mese successivo, oppure",
        "- regalato a un utente Pro (come sconto sulla fee di entrata o credito sul mese successivo).",
    ])
    _inserisci_outbox_idempotente(
        conn,
        dedup_key=dedup_key,
        transaction_id=pro_transaction_id,
        tipo_destinatario="voucher_owner",
        destinatario_email=owner_email.strip(),
        oggetto=subject,
        corpo_testo=body,
        now_iso=now_iso,
    )
    return dedup_key


def accoda_email_acquisto(
    conn: Any,
    *,
    tx: dict[str, Any],
    buyer_email: str | None,
    voucher_generato: dict[str, Any] | None = None,
    voucher_applicato: dict[str, Any] | None = None,
    now_utc: datetime | None = None,
) -> list[str]:
    """Inserisce in modo idempotente le due email (admin + buyer) in email_outbox."""
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    tx_id = tx["transaction_id"]
    dedup_keys: list[str] = []

    admin_subj, admin_body = componi_email_admin(tx, voucher_applicato=voucher_applicato)
    admin_key = f"{tx_id}:admin"
    _inserisci_outbox_idempotente(
        conn,
        dedup_key=admin_key,
        transaction_id=tx_id,
        tipo_destinatario="admin",
        destinatario_email=get_admin_notification_email(),
        oggetto=admin_subj,
        corpo_testo=admin_body,
        now_iso=now_iso,
    )
    dedup_keys.append(admin_key)

    if buyer_email and buyer_email.strip():
        buyer_subj, buyer_body = componi_email_acquirente(
            tx,
            voucher_generato=voucher_generato,
            voucher_applicato=voucher_applicato,
        )
        buyer_key = f"{tx_id}:buyer"
        _inserisci_outbox_idempotente(
            conn,
            dedup_key=buyer_key,
            transaction_id=tx_id,
            tipo_destinatario="buyer",
            destinatario_email=buyer_email.strip(),
            oggetto=buyer_subj,
            corpo_testo=buyer_body,
            now_iso=now_iso,
        )
        dedup_keys.append(buyer_key)
    return dedup_keys


def processa_outbox_email(
    db_target: Path | str | None,
    provider: EmailProvider | None = None,
    *,
    max_batch: int = 20,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Spedisce i messaggi pendenti/retry in email_outbox con backoff e tetto max_tentativi."""
    prov = provider or NoopEmailProvider()
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            rows = conn.execute(
                """
                SELECT * FROM email_outbox
                WHERE stato IN ('pending', 'retry_wait')
                  AND (prossimo_tentativo_il IS NULL OR prossimo_tentativo_il <= ?)
                ORDER BY id ASC
                LIMIT ?
                """,
                (now_iso, max_batch),
            ).fetchall()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            rows = []

        sent_count = 0
        retry_count = 0
        failed_count = 0

        for row in rows:
            item = dict(row)
            tentativi = int(item["tentativi"]) + 1
            max_t = int(item["max_tentativi"])
            try:
                prov.send(
                    to_email=item["destinatario_email"],
                    subject=item["oggetto"],
                    body_text=item["corpo_testo"],
                )
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = 'sent', tentativi = ?, ultimo_errore = NULL,
                            prossimo_tentativo_il = NULL, inviato_il = ?
                        WHERE id = ?
                        """,
                        (tentativi, now_iso, item["id"]),
                    )
                sent_count += 1
            except Exception as exc:
                err_safe = sanifica_errore_email(exc)
                if tentativi >= max_t:
                    nuovo_stato = "failed"
                    next_try = None
                    failed_count += 1
                else:
                    nuovo_stato = "retry_wait"
                    backoff_s = min(3600, 30 * (2 ** (tentativi - 1)))
                    next_try = (now_dt + timedelta(seconds=backoff_s)).isoformat()
                    retry_count += 1
                with db_transaction(conn):
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET stato = ?, tentativi = ?, ultimo_errore = ?, prossimo_tentativo_il = ?
                        WHERE id = ?
                        """,
                        (nuovo_stato, tentativi, err_safe, next_try, item["id"]),
                    )

        return {"sent": sent_count, "retry_wait": retry_count, "failed": failed_count}
    finally:
        conn.close()


def elenca_outbox_email(db_target: Path | str | None, *, limit: int = 50) -> list[dict[str, Any]]:
    """Vista di monitoraggio per l'amministratore (senza segreti)."""
    conn = open_db(resolve_db_path(db_target))
    try:
        rows = conn.execute(
            """
            SELECT id, dedup_key, transaction_id, tipo_destinatario, stato,
                   tentativi, max_tentativi, ultimo_errore, prossimo_tentativo_il,
                   creato_il, inviato_il
            FROM email_outbox
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
