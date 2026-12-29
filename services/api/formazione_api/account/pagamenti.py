"""Gestione transazionale webhook pagamenti mock, downgrade piano + audit, voucher v2 ed email."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit_piano import calcola_piano_dopo_rimborso, registra_audit_piano, storico_audit_cambi_piano
from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .email_outbox import (
    EmailProvider,
    accoda_email_acquisto,
    accoda_email_voucher_maturato,
    processa_outbox_email,
)
from .voucher_repo import (
    VoucherError,
    calcola_prezzo_server,
    collega_prenotazione_pagamento_su_conn,
    genera_voucher_per_conversione_pro,
    gestisci_rimborso_voucher,
    rilascia_prenotazione_se_coerente_su_conn,
    riscatta_voucher_su_conn,
)
from .voucher_riscatto import registra_evento_voucher


class BillingWebhookError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def get_webhook_secret() -> str:
    return os.getenv("BILLING_WEBHOOK_SECRET", "").strip()


def firma_webhook(raw_body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verifica_firma_webhook(raw_body: bytes, signature: str | None, secret: str | None = None) -> None:
    expected_secret = secret if secret is not None else get_webhook_secret()
    if not expected_secret:
        raise BillingWebhookError("WEBHOOK_NOT_CONFIGURED", "Segreto webhook non configurato sul server.", 503)
    if not signature or not signature.strip():
        raise BillingWebhookError("WEBHOOK_SIGNATURE_MISSING", "Firma webhook mancante.", 401)
    sig = signature.strip()
    if sig.startswith("sha256="):
        sig = sig[7:]
    expected = firma_webhook(raw_body, expected_secret)
    if not hmac.compare_digest(sig, expected):
        raise BillingWebhookError("WEBHOOK_SIGNATURE_INVALID", "Firma webhook non valida.", 401)


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM transazioni_acquisto LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def elabora_evento_webhook(
    db_target: Path | str | None,
    *,
    payload: dict[str, Any],
    email_provider: EmailProvider | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Elabora in modo idempotente e transazionale gli eventi pagamento (solo server-side)."""
    event_type = str(payload.get("event_type", "")).strip().lower()
    event_id = str(payload.get("event_id", "")).strip()
    tx_id = str(payload.get("transaction_id", "")).strip()
    user_id = str(payload.get("user_id", "")).strip()
    piano = str(payload.get("piano", "")).strip().lower()
    voucher_code = payload.get("voucher_code")
    voucher_mode = payload.get("voucher_mode")
    billing_period = payload.get("billing_period")
    is_first_activation = bool(payload.get("is_first_activation", False))
    periodo_mesi = int(payload.get("periodo_mesi", 1) or 1)
    provider = str(payload.get("provider", "mock")).strip() or "mock"

    if not event_id or not tx_id or not user_id or piano not in ("pro", "ultra"):
        raise BillingWebhookError("INVALID_WEBHOOK_PAYLOAD", "Payload webhook incompleto o non valido.", 422)

    stato_mappa = {
        "payment.completed": "completed",
        "payment.pending": "pending",
        "payment.failed": "failed",
        "payment.cancelled": "cancelled",
        "payment.refunded": "refunded",
        "payment.chargeback": "refunded",
    }
    if event_type not in stato_mappa:
        raise BillingWebhookError("UNSUPPORTED_EVENT_TYPE", f"Evento webhook non supportato: {event_type}", 422)

    nuovo_stato = stato_mappa[event_type]
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    conn = _apri_e_assicura(db_target)
    should_dispatch_email = False
    risultato: dict[str, Any]
    try:
        with db_transaction(conn):
            by_ev = conn.execute(
                "SELECT * FROM transazioni_acquisto WHERE evento_webhook_id = ?",
                (event_id,),
            ).fetchone()
            if by_ev:
                tx_es = dict(by_ev)
                v_es = conn.execute(
                    "SELECT * FROM voucher WHERE origine_transaction_id = ?",
                    (tx_es["transaction_id"],),
                ).fetchone()
                return {
                    "idempotent": True,
                    "transaction": tx_es,
                    "voucher_generato": dict(v_es) if v_es else None,
                    "email_outbox": {"sent": 0, "retry_wait": 0, "failed": 0},
                }

            tx_row = conn.execute(
                "SELECT * FROM transazioni_acquisto WHERE transaction_id = ?",
                (tx_id,),
            ).fetchone()
            tx_esistente = dict(tx_row) if tx_row else None

            # P1-3: valida sempre coerenza di user_id e piano rispetto alla transazione esistente.
            if tx_esistente:
                if tx_esistente["user_id"] != user_id or str(tx_esistente["piano"]).lower() != piano:
                    raise BillingWebhookError(
                        "TRANSACTION_MISMATCH",
                        "Payload discordante: la transazione appartiene a un diverso utente o piano.",
                        409,
                    )

            if nuovo_stato == "refunded":
                if not tx_esistente:
                    raise BillingWebhookError("TRANSACTION_NOT_FOUND", "Transazione non trovata per rimborso.", 404)
                if tx_esistente["stato"] == "refunded":
                    v_es = conn.execute("SELECT * FROM voucher WHERE origine_transaction_id = ?", (tx_id,)).fetchone()
                    return {
                        "idempotent": True,
                        "transaction": tx_esistente,
                        "voucher_aggiornato": dict(v_es) if v_es else None,
                        "email_outbox": {"sent": 0, "retry_wait": 0, "failed": 0},
                    }
                conn.execute(
                    """
                    UPDATE transazioni_acquisto
                    SET stato = 'refunded', evento_webhook_id = ?, aggiornato_il = ?
                    WHERE transaction_id = ?
                    """,
                    (event_id, now_iso, tx_id),
                )
                # Downgrade piano sicuro: protegge eventuali acquisti successivi ancora validi.
                u_row = conn.execute("SELECT piano FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
                piano_prec = str(u_row["piano"]).lower() if (u_row and u_row["piano"]) else "base"
                piano_target, protecting_tx = calcola_piano_dopo_rimborso(
                    conn,
                    user_id=user_id,
                    refunded_tx_id=tx_id,
                )
                motivo_audit = "payment_chargeback" if event_type == "payment.chargeback" else "payment_refunded"
                if piano_target != piano_prec:
                    conn.execute(
                        "UPDATE utenti SET piano = ?, aggiornato_il = ? WHERE user_id = ?",
                        (piano_target, now_iso, user_id),
                    )
                registra_audit_piano(
                    conn,
                    user_id=user_id,
                    piano_precedente=piano_prec,
                    piano_nuovo=piano_target,
                    motivo=motivo_audit,
                    transaction_id=tx_id,
                    evento_webhook_id=event_id,
                    dettagli={"protecting_transaction_id": protecting_tx, "downgraded": piano_target != piano_prec},
                    now_iso=now_iso,
                )
                # Rimborso Ultra NON tocca voucher maturati da conversioni Pro; rimborso Pro qualificante revoca/audita.
                v_agg = gestisci_rimborso_voucher(
                    conn,
                    origine_transaction_id=tx_id,
                    refund_event_id=event_id,
                    now_utc=now_dt,
                )
                tx_fin = dict(conn.execute("SELECT * FROM transazioni_acquisto WHERE transaction_id = ?", (tx_id,)).fetchone())
                return {
                    "idempotent": False,
                    "transaction": tx_fin,
                    "piano_aggiornato": piano_target,
                    "voucher_aggiornato": v_agg,
                    "email_outbox": {"sent": 0, "retry_wait": 0, "failed": 0},
                }

            # P1-3: macchina a stati monotonica — dopo completed o refunded, eventi pending/failed/cancelled tardivi
            # non sovrascrivono mai la transazione né alterano piano, voucher o email.
            if tx_esistente and tx_esistente["stato"] in ("completed", "refunded"):
                v_es = conn.execute("SELECT * FROM voucher WHERE origine_transaction_id = ?", (tx_id,)).fetchone()
                return {
                    "idempotent": True,
                    "ignored_out_of_order": tx_esistente["stato"] != nuovo_stato,
                    "transaction": tx_esistente,
                    "voucher_generato": dict(v_es) if v_es else None,
                    "email_outbox": {"sent": 0, "retry_wait": 0, "failed": 0},
                }
            if tx_esistente and tx_esistente["stato"] in ("failed", "cancelled") and nuovo_stato in ("failed", "cancelled"):
                return {
                    "idempotent": True,
                    "transaction": tx_esistente,
                    "voucher_generato": None,
                    "voucher_rilasciato": None,
                    "email_outbox": {"sent": 0, "retry_wait": 0, "failed": 0},
                }

            voucher_applicato: dict[str, Any] | None = None
            voucher_rilasciato: dict[str, Any] | None = None
            voucher_anomalia: dict[str, Any] | None = None
            if nuovo_stato == "completed" and voucher_code:
                try:
                    voucher_applicato, prezzo = riscatta_voucher_su_conn(
                        conn, codice=str(voucher_code), user_id=user_id, piano_acquisto=piano,
                        payment_discount_id=tx_id, modalita_richiesta=str(voucher_mode) if voucher_mode else None,
                        target_billing_period=str(billing_period) if billing_period else None,
                        is_first_activation=is_first_activation, now_utc=now_dt,
                    )
                except VoucherError as v_err:
                    # 2.4: un payment.completed valido viene SEMPRE registrato e attiva il piano; anomalia visibile all'admin.
                    prezzo = calcola_prezzo_server(piano, periodo_mesi=periodo_mesi)
                    norm_code = str(voucher_code).strip().upper()
                    voucher_anomalia = {
                        "code": v_err.code, "message": str(v_err), "voucher_code": norm_code,
                        "billing_period": str(billing_period) if billing_period else None,
                        "transaction_id": tx_id, "event_id": event_id, "richiede_revisione_admin": True,
                    }
                    v_row = conn.execute("SELECT voucher_id FROM voucher WHERE codice = ?", (norm_code,)).fetchone()
                    if v_row:
                        registra_evento_voucher(
                            conn, voucher_id=v_row["voucher_id"], tipo_evento="PAYMENT_VOUCHER_ANOMALY",
                            attore_user_id=user_id, dettagli=voucher_anomalia, now_iso=now_iso,
                        )
            elif nuovo_stato == "pending" and voucher_code:
                collega_prenotazione_pagamento_su_conn(
                    conn,
                    codice=str(voucher_code),
                    user_id=user_id,
                    piano_acquisto=piano,
                    transaction_id=tx_id,
                    modalita_richiesta=str(voucher_mode) if voucher_mode else None,
                    target_billing_period=str(billing_period) if billing_period else None,
                    now_utc=now_dt,
                )
                prezzo = calcola_prezzo_server(piano, periodo_mesi=periodo_mesi)
            else:
                prezzo = calcola_prezzo_server(piano, periodo_mesi=periodo_mesi)
                if nuovo_stato in ("failed", "cancelled") and voucher_code:
                    # P0-2: rilascia SOLO se transazione, utente, piano, periodo e reserved_for_payment_id coincidono tutti.
                    voucher_rilasciato = rilascia_prenotazione_se_coerente_su_conn(
                        conn,
                        codice=str(voucher_code),
                        user_id=user_id,
                        piano_acquisto=piano,
                        transaction_id=tx_id,
                        billing_period=str(billing_period) if billing_period else None,
                        reason=f"payment_{nuovo_stato}",
                        event_id=event_id,
                        now_utc=now_dt,
                    )

            completato_il = now_iso if nuovo_stato == "completed" else None
            creato_il = tx_esistente["creato_il"] if tx_esistente else now_iso
            conn.execute(
                """
                INSERT OR REPLACE INTO transazioni_acquisto (
                    transaction_id, user_id, piano, stato,
                    importo_listino_centesimi, sconto_centesimi, importo_finale_centesimi,
                    valuta, voucher_id, provider, evento_webhook_id, periodo_mesi,
                    creato_il, completato_il, aggiornato_il, billing_period, voucher_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'EUR', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx_id, user_id, piano, nuovo_stato,
                    prezzo["importo_listino_centesimi"], prezzo["sconto_centesimi"], prezzo["importo_finale_centesimi"],
                    voucher_applicato["voucher_id"] if voucher_applicato else None,
                    provider, event_id, periodo_mesi, creato_il, completato_il, now_iso,
                    str(billing_period) if billing_period else None,
                    voucher_applicato["selected_mode"] if voucher_applicato else (str(voucher_mode) if voucher_mode else None),
                ),
            )

            voucher_generato: dict[str, Any] | None = None
            if nuovo_stato == "completed":
                u_row = conn.execute("SELECT email, piano FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
                piano_prec = str(u_row["piano"]).lower() if (u_row and u_row["piano"]) else "base"
                # Protezione: un webhook tardivo di una transazione anteriore a un cambio manuale admin
                # non sovrascrive il piano impostato successivamente dall'amministratore.
                occurred_at = str(payload.get("occurred_at") or creato_il)
                admin_override = conn.execute(
                    """
                    SELECT creato_il FROM audit_cambi_piano
                    WHERE user_id = ? AND motivo = 'admin_manual'
                    ORDER BY creato_il DESC, id DESC LIMIT 1
                    """,
                    (user_id,),
                ).fetchone()
                superseded_by_admin = bool(
                    admin_override and str(admin_override["creato_il"]) > occurred_at
                )
                if not superseded_by_admin:
                    conn.execute("UPDATE utenti SET piano = ?, aggiornato_il = ? WHERE user_id = ?", (piano, now_iso, user_id))
                registra_audit_piano(
                    conn,
                    user_id=user_id,
                    piano_precedente=piano_prec,
                    piano_nuovo=piano_prec if superseded_by_admin else piano,
                    motivo="payment_completed_superseded_by_admin" if superseded_by_admin else "payment_completed",
                    transaction_id=tx_id,
                    evento_webhook_id=event_id,
                    dettagli={
                        "billing_period": billing_period,
                        "sconto_centesimi": prezzo["sconto_centesimi"],
                        "superseded_by_admin": superseded_by_admin,
                        **({"voucher_anomalia": voucher_anomalia} if voucher_anomalia else {}),
                    },
                    now_iso=now_iso,
                )
                # ADDENDUM: acquisto Ultra NON genera voucher; primo acquisto Pro di invitato referral di Ultra SÌ.
                if piano == "pro":
                    voucher_generato = genera_voucher_per_conversione_pro(
                        conn,
                        invited_user_id=user_id,
                        pro_transaction_id=tx_id,
                        now_utc=now_dt,
                    )
                buyer_email = u_row["email"] if u_row else payload.get("buyer_email")
                tx_fin = dict(conn.execute("SELECT * FROM transazioni_acquisto WHERE transaction_id = ?", (tx_id,)).fetchone())
                accoda_email_acquisto(
                    conn,
                    tx=tx_fin,
                    buyer_email=buyer_email,
                    voucher_applicato=voucher_applicato,
                    now_utc=now_dt,
                )
                if voucher_generato:
                    owner_row = conn.execute(
                        "SELECT email FROM utenti WHERE user_id = ?",
                        (voucher_generato["proprietario_user_id"],),
                    ).fetchone()
                    if owner_row and owner_row["email"]:
                        accoda_email_voucher_maturato(
                            conn,
                            owner_email=owner_row["email"],
                            voucher=voucher_generato,
                            pro_transaction_id=tx_id,
                            now_utc=now_dt,
                        )
                should_dispatch_email = True
            else:
                tx_fin = dict(conn.execute("SELECT * FROM transazioni_acquisto WHERE transaction_id = ?", (tx_id,)).fetchone())

            risultato = {
                "idempotent": False,
                "transaction": tx_fin,
                "voucher_generato": voucher_generato,
                "voucher_applicato": voucher_applicato,
                "voucher_rilasciato": voucher_rilasciato,
                "voucher_anomalia": voucher_anomalia,
            }
    finally:
        conn.close()

    if should_dispatch_email:
        outbox_res = processa_outbox_email(db_target, provider=email_provider, now_utc=now_dt)
    else:
        outbox_res = {"sent": 0, "retry_wait": 0, "failed": 0}
    risultato["email_outbox"] = outbox_res
    return risultato
