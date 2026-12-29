"""Validazione, riscatto atomico e gestione rimborsi per Voucher v2 (5,00 EUR fissi)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    VoucherError,
    calcola_prezzo_server,
    is_voucher_scaduto,
    valida_periodo_futuro,
    valida_periodo_incasso,
)


def registra_evento_voucher(
    conn: Any,
    *,
    voucher_id: str,
    tipo_evento: str,
    attore_user_id: str | None,
    dettagli: dict[str, Any],
    now_iso: str,
) -> None:
    conn.execute(
        """
        INSERT INTO voucher_eventi (voucher_id, tipo_evento, attore_user_id, dettagli_json, creato_il)
        VALUES (?, ?, ?, ?, ?)
        """,
        (voucher_id, tipo_evento, attore_user_id, json.dumps(dettagli, ensure_ascii=False), now_iso),
    )


def ha_precedente_attivazione_pro(
    conn: Any,
    user_id: str,
    *,
    exclude_transaction_id: str | None = None,
) -> bool:
    """Verifica server-side se l'utente ha mai avuto una precedente attivazione Pro valida."""
    if exclude_transaction_id:
        row = conn.execute(
            """
            SELECT 1 FROM transazioni_acquisto
            WHERE user_id = ? AND piano = 'pro' AND stato = 'completed'
              AND transaction_id != ?
            LIMIT 1
            """,
            (user_id, exclude_transaction_id),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT 1 FROM transazioni_acquisto
            WHERE user_id = ? AND piano = 'pro' AND stato = 'completed'
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    return row is not None


def valida_voucher_per_acquisto(
    conn: Any,
    *,
    codice: str,
    user_id: str,
    piano_acquisto: str,
    modalita_richiesta: str | None = None,
    target_billing_period: str | None = None,
    is_first_activation: bool = False,
    require_future_period: bool = True,
    now_utc: datetime | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Valida codice, stato, titolarità, modalità esplicita e periodo; calcola sconto fisso 5,00 EUR."""
    norm = codice.strip().upper()
    row = conn.execute("SELECT * FROM voucher WHERE codice = ?", (norm,)).fetchone()
    if not row:
        raise VoucherError("VOUCHER_NOT_FOUND", "Codice voucher non valido.", 404)
    v = dict(row)
    now_dt = now_utc or datetime.now(timezone.utc)

    if v["stato"] == "riscattato":
        raise VoucherError("VOUCHER_ALREADY_REDEEMED", "Questo voucher è già stato utilizzato.", 409)
    if v["stato"] == "revocato":
        raise VoucherError("VOUCHER_REVOKED", "Questo voucher è stato revocato.", 409)
    if v["stato"] == "scaduto" or is_voucher_scaduto(v, now_dt):
        raise VoucherError("VOUCHER_EXPIRED", "Questo voucher è scaduto.", 409)

    piano = piano_acquisto.strip().lower()
    if piano == "ultra":
        if v["proprietario_user_id"] != user_id:
            raise VoucherError("VOUCHER_OWNER_REQUIRED", "Lo sconto di 5,00 EUR su Ultra è riservato al proprietario Ultra.", 403)
        if v["stato"] == "trasferito":
            raise VoucherError("VOUCHER_ALREADY_TRANSFERRED", "Il voucher trasferito a un utente Pro non può più essere usato su Ultra.", 409)
        if v["stato"] not in ("attivo", "riservato"):
            raise VoucherError("VOUCHER_NOT_USABLE", "Il voucher non è utilizzabile.", 409)
        if is_first_activation:
            raise VoucherError("VOUCHER_NOT_FOR_FIRST_ULTRA", "Il voucher non si applica al primo acquisto Ultra, solo al rinnovo successivo.", 409)
        modalita = modalita_richiesta or v.get("selected_mode") or MODE_ULTRA_NEXT_MONTH
        if modalita != MODE_ULTRA_NEXT_MONTH:
            raise VoucherError("INVALID_VOUCHER_MODE", "Per il piano Ultra è ammessa solo la modalità ULTRA_NEXT_MONTH_CREDIT.", 422)
        periodo = target_billing_period or v.get("target_billing_period")
        if require_future_period:
            valida_periodo_futuro(periodo, now_utc=now_dt)
            if v["stato"] == "riservato" and v.get("target_billing_period") and periodo != v["target_billing_period"]:
                raise VoucherError("VOUCHER_PERIOD_MISMATCH", "Il voucher è riservato per un diverso periodo di fatturazione.", 409)
        else:
            valida_periodo_incasso(
                periodo,
                reserved_period=v.get("target_billing_period") if v["stato"] == "riservato" else None,
                now_utc=now_dt,
            )
    elif piano == "pro":
        if v["proprietario_user_id"] == user_id:
            raise VoucherError("VOUCHER_SELF_USE_PRO_FORBIDDEN", "Il proprietario Ultra non può usare direttamente su Pro il proprio voucher.", 409)
        if v["stato"] not in ("trasferito", "riservato") or v["beneficiario_user_id"] != user_id:
            raise VoucherError("VOUCHER_WRONG_BENEFICIARY", "Questo voucher deve essere trasferito al tuo account per essere usato su Pro.", 403)
        modalita = modalita_richiesta or v.get("selected_mode")
        if modalita not in (MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH):
            raise VoucherError("VOUCHER_MODE_REQUIRED", "Scegliere PRO_FIRST_ACTIVATION_FEE oppure PRO_NEXT_MONTH_CREDIT.", 422)
        if modalita == MODE_PRO_FIRST_ACTIVATION:
            if v["stato"] == "riservato" and v.get("selected_mode") != MODE_PRO_FIRST_ACTIVATION:
                raise VoucherError("VOUCHER_ALREADY_RESERVED", "Il voucher è già riservato per un'altra modalità.", 409)
            if ha_precedente_attivazione_pro(conn, user_id):
                raise VoucherError("PRO_FIRST_ACTIVATION_INELIGIBLE", "La fee di entrata è riservata a chi attiva Pro per la prima volta.", 409)
        else:
            periodo = target_billing_period or v.get("target_billing_period")
            if require_future_period:
                valida_periodo_futuro(periodo, now_utc=now_dt)
                if v["stato"] == "riservato" and v.get("target_billing_period") and periodo != v["target_billing_period"]:
                    raise VoucherError("VOUCHER_PERIOD_MISMATCH", "Il voucher è riservato per un diverso periodo di fatturazione.", 409)
            else:
                valida_periodo_incasso(
                    periodo,
                    reserved_period=v.get("target_billing_period") if v["stato"] == "riservato" else None,
                    now_utc=now_dt,
                )
    else:
        raise VoucherError("INVALID_PLAN", "I voucher si applicano solo ai piani Pro o Ultra.", 422)

    prezzo = calcola_prezzo_server(piano, modalita_voucher=modalita)
    return v, modalita, prezzo


def riscatta_voucher_su_conn(
    conn: Any,
    *,
    codice: str,
    user_id: str,
    piano_acquisto: str,
    payment_discount_id: str,
    modalita_richiesta: str | None = None,
    target_billing_period: str | None = None,
    is_first_activation: bool = False,
    now_utc: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Riscatto atomico e idempotente: al più una applicazione riesce anche in concorrenza."""
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    v, modalita, prezzo = valida_voucher_per_acquisto(
        conn,
        codice=codice,
        user_id=user_id,
        piano_acquisto=piano_acquisto,
        modalita_richiesta=modalita_richiesta,
        target_billing_period=target_billing_period,
        is_first_activation=is_first_activation,
        require_future_period=False,
        now_utc=now_dt,
    )
    periodo_eff = target_billing_period or v.get("target_billing_period")
    if v["stato"] == "riservato" and v.get("reserved_for_payment_id") and v["reserved_for_payment_id"] != payment_discount_id:
        raise VoucherError(
            "VOUCHER_RESERVED_FOR_OTHER_PAYMENT",
            "Il voucher è già riservato per un altro tentativo di pagamento.",
            409,
        )
    cur = conn.execute(
        """
        UPDATE voucher
        SET stato = 'riscattato', beneficiario_user_id = ?, selected_mode = ?, modalita_uso = ?,
            target_billing_period = ?, payment_discount_id = ?, idempotency_redeem_key = ?,
            reserved_for_payment_id = ?, riscattato_il = ?
        WHERE voucher_id = ? AND stato = ?
        """,
        (user_id, modalita, modalita, periodo_eff, payment_discount_id, payment_discount_id, payment_discount_id, now_iso, v["voucher_id"], v["stato"]),
    )
    if cur.rowcount != 1:
        raise VoucherError("VOUCHER_ALREADY_REDEEMED", "Voucher già riscattato da un'altra richiesta concorrente.", 409)

    registra_evento_voucher(
        conn,
        voucher_id=v["voucher_id"],
        tipo_evento="REDEEMED",
        attore_user_id=user_id,
        dettagli={
            "selected_mode": modalita,
            "piano": piano_acquisto,
            "target_billing_period": periodo_eff,
            "payment_discount_id": payment_discount_id,
            "sconto_centesimi": prezzo["sconto_centesimi"],
        },
        now_iso=now_iso,
    )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (v["voucher_id"],)).fetchone()), prezzo


def gestisci_rimborso_voucher(
    conn: Any,
    *,
    origine_transaction_id: str,
    refund_event_id: str,
    now_utc: datetime | None = None,
) -> dict[str, Any] | None:
    """Rimborso/chargeback della transazione Pro qualificante: revoca se non usato; audita se già applicato."""
    row = conn.execute(
        "SELECT * FROM voucher WHERE origine_transaction_id = ?",
        (origine_transaction_id,),
    ).fetchone()
    if not row:
        return None
    v = dict(row)
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    if v["stato"] in ("attivo", "trasferito", "riservato"):
        conn.execute(
            "UPDATE voucher SET stato = 'revocato', revocato_il = ? WHERE voucher_id = ? AND stato IN ('attivo', 'trasferito', 'riservato')",
            (now_iso, v["voucher_id"]),
        )
        registra_evento_voucher(
            conn,
            voucher_id=v["voucher_id"],
            tipo_evento="REVOKED_ON_PRO_REFUND",
            attore_user_id=None,
            dettagli={"refund_event_id": refund_event_id, "stato_precedente": v["stato"]},
            now_iso=now_iso,
        )
    elif v["stato"] == "riscattato":
        registra_evento_voucher(
            conn,
            voucher_id=v["voucher_id"],
            tipo_evento="REFUND_AUDIT_ALREADY_REDEEMED",
            attore_user_id=None,
            dettagli={
                "refund_event_id": refund_event_id,
                "beneficiario_user_id": v["beneficiario_user_id"],
                "payment_discount_id": v["payment_discount_id"],
                "richiede_revisione_admin": True,
            },
            now_iso=now_iso,
        )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (v["voucher_id"],)).fetchone())


def collega_prenotazione_pagamento_su_conn(
    conn: Any,
    *,
    codice: str,
    user_id: str,
    piano_acquisto: str,
    transaction_id: str,
    modalita_richiesta: str | None = None,
    target_billing_period: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Collega in modo esplicito un tentativo di pagamento pending al voucher tramite reserved_for_payment_id."""
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    v, modalita, _ = valida_voucher_per_acquisto(
        conn,
        codice=codice,
        user_id=user_id,
        piano_acquisto=piano_acquisto,
        modalita_richiesta=modalita_richiesta,
        target_billing_period=target_billing_period,
        now_utc=now_dt,
    )
    if v["stato"] == "riservato" and v.get("reserved_for_payment_id") and v["reserved_for_payment_id"] != transaction_id:
        raise VoucherError("VOUCHER_RESERVED_FOR_OTHER_PAYMENT", "Il voucher è già collegato a un altro pagamento.", 409)
    periodo_eff = target_billing_period or v.get("target_billing_period")
    cur = conn.execute(
        """
        UPDATE voucher
        SET stato = 'riservato', selected_mode = ?, modalita_uso = ?,
            target_billing_period = ?, reserved_for_payment_id = ?
        WHERE voucher_id = ? AND stato = ?
        """,
        (modalita, modalita, periodo_eff, transaction_id, v["voucher_id"], v["stato"]),
    )
    if cur.rowcount != 1:
        raise VoucherError("VOUCHER_CONFLICT", "Impossibile collegare il voucher al tentativo di pagamento.", 409)
    registra_evento_voucher(
        conn,
        voucher_id=v["voucher_id"],
        tipo_evento="RESERVED_FOR_PAYMENT",
        attore_user_id=user_id,
        dettagli={
            "selected_mode": modalita,
            "target_billing_period": periodo_eff,
            "reserved_for_payment_id": transaction_id,
        },
        now_iso=now_iso,
    )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (v["voucher_id"],)).fetchone())


def rilascia_prenotazione_se_coerente_su_conn(
    conn: Any,
    *,
    codice: str,
    user_id: str,
    piano_acquisto: str,
    transaction_id: str,
    billing_period: str | None,
    reason: str,
    event_id: str,
    now_utc: datetime | None = None,
) -> dict[str, Any] | None:
    """P0-2: rilascia una prenotazione SOLO se transaction_id, utente, piano, periodo e voucher coincidono tutti."""
    row = conn.execute("SELECT * FROM voucher WHERE codice = ?", (codice.strip().upper(),)).fetchone()
    if not row:
        return None
    v = dict(row)
    if v["stato"] != "riservato":
        return None
    if not v.get("reserved_for_payment_id") or v["reserved_for_payment_id"] != transaction_id:
        return None
    titolare = v["beneficiario_user_id"] or v["proprietario_user_id"]
    if titolare != user_id:
        return None
    mode = v.get("selected_mode") or v.get("modalita_uso")
    piano_atteso = "ultra" if mode == MODE_ULTRA_NEXT_MONTH else ("pro" if mode in (MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH) else None)
    if piano_atteso != piano_acquisto.strip().lower():
        return None
    if v.get("target_billing_period") and v["target_billing_period"] != (billing_period or ""):
        return None
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    nuovo_stato = "trasferito" if v["beneficiario_user_id"] else "attivo"
    conn.execute(
        """
        UPDATE voucher
        SET stato = ?, selected_mode = NULL, modalita_uso = NULL,
            target_billing_period = NULL, reserved_for_payment_id = NULL
        WHERE voucher_id = ? AND stato = 'riservato' AND reserved_for_payment_id = ?
        """,
        (nuovo_stato, v["voucher_id"], transaction_id),
    )
    registra_evento_voucher(
        conn,
        voucher_id=v["voucher_id"],
        tipo_evento="RESERVATION_RELEASED",
        attore_user_id=user_id,
        dettagli={"reason": reason, "event_id": event_id, "stato_ripristinato": nuovo_stato},
        now_iso=now_iso,
    )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (v["voucher_id"],)).fetchone())


def elenca_anomalie_voucher_su_conn(conn: Any, *, limit: int = 100) -> list[dict[str, Any]]:
    """Elenca le anomalie voucher/pagamenti che richiedono visibilità amministratore."""
    rows = conn.execute(
        """
        SELECT ve.id, ve.voucher_id, v.codice, ve.tipo_evento, ve.attore_user_id, ve.dettagli_json, ve.creato_il
        FROM voucher_eventi ve
        LEFT JOIN voucher v ON v.voucher_id = ve.voucher_id
        WHERE ve.tipo_evento IN ('PAYMENT_VOUCHER_ANOMALY', 'REFUND_AUDIT_ALREADY_REDEEMED')
        ORDER BY ve.creato_il DESC, ve.id DESC
        LIMIT ?
        """,
        (max(1, min(int(limit), 500)),),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        try:
            item["dettagli"] = json.loads(item.pop("dettagli_json") or "{}")
        except Exception:
            item["dettagli"] = {}
        out.append(item)
    return out
