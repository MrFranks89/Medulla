"""Repository transazionale Voucher v2: emissione Ultra->Pro (5,00 EUR fissi), prenotazione, regalo e vista."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    VALID_VOUCHER_MODES,
    VOUCHER_DISCOUNT_CENTS,
    VoucherError,
    calcola_prezzo_server,
    genera_codice_voucher,
    get_pro_price_cents,
    get_ultra_price_cents,
    get_voucher_expiry_days,
    is_voucher_scaduto,
    prossimo_periodo_mese,
    valida_periodo_futuro,
)
from .voucher_riscatto import (
    collega_prenotazione_pagamento_su_conn,
    gestisci_rimborso_voucher,
    ha_precedente_attivazione_pro,
    registra_evento_voucher,
    rilascia_prenotazione_se_coerente_su_conn,
    riscatta_voucher_su_conn,
    valida_voucher_per_acquisto,
)

__all__ = [
    "MODE_PRO_FIRST_ACTIVATION",
    "MODE_PRO_NEXT_MONTH",
    "MODE_ULTRA_NEXT_MONTH",
    "VALID_VOUCHER_MODES",
    "VOUCHER_DISCOUNT_CENTS",
    "VoucherError",
    "calcola_prezzo_server",
    "elenca_voucher_utente",
    "genera_codice_voucher",
    "genera_voucher_per_conversione_pro",
    "gestisci_rimborso_voucher",
    "get_pro_price_cents",
    "get_ultra_price_cents",
    "get_voucher_expiry_days",
    "ha_precedente_attivazione_pro",
    "prenota_voucher_rinnovo",
    "rilascia_prenotazione_voucher",
    "rilascia_prenotazione_voucher_su_conn",
    "riscatta_voucher_su_conn",
    "storico_eventi_voucher",
    "trasferisci_voucher",
    "valida_voucher_per_acquisto",
]


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM voucher LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def genera_voucher_per_conversione_pro(
    conn: Any,
    *,
    invited_user_id: str,
    pro_transaction_id: str,
    now_utc: datetime | None = None,
) -> dict[str, Any] | None:
    """Emette 1 voucher da 5,00 EUR all'invitante Ultra sul primo pagamento Pro valido dell'invitato."""
    ref = conn.execute(
        "SELECT * FROM referral_accrediti WHERE invitato_user_id = ?",
        (invited_user_id,),
    ).fetchone()
    if not ref:
        return None
    invitante_id = ref["invitante_user_id"]
    if not invitante_id or invitante_id == invited_user_id:
        return None

    invitante = conn.execute(
        "SELECT piano FROM utenti WHERE user_id = ?",
        (invitante_id,),
    ).fetchone()
    if not invitante or str(invitante["piano"] or "").strip().lower() != "ultra":
        return None

    issue_key = f"pro_conv:{invitante_id}:{invited_user_id}"
    by_tx = conn.execute(
        "SELECT * FROM voucher WHERE origine_transaction_id = ?",
        (pro_transaction_id,),
    ).fetchone()
    if by_tx:
        return dict(by_tx)
    by_key = conn.execute(
        "SELECT * FROM voucher WHERE idempotency_issue_key = ? OR invited_user_id = ?",
        (issue_key, invited_user_id),
    ).fetchone()
    if by_key:
        return None

    if ha_precedente_attivazione_pro(conn, invited_user_id, exclude_transaction_id=pro_transaction_id):
        return None

    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    exp_days = get_voucher_expiry_days()
    scade_iso = (now_dt + timedelta(days=exp_days)).isoformat() if exp_days else None
    voucher_id = f"vch_{uuid.uuid4().hex[:24]}"
    codice = genera_codice_voucher()
    source_ref_id = f"ref:{invitante_id}:{invited_user_id}"

    conn.execute(
        """
        INSERT INTO voucher (
            voucher_id, codice, proprietario_user_id, beneficiario_user_id,
            origine_transaction_id, modalita_uso, valore_centesimi, sconto_percentuale,
            stato, scade_il, payment_discount_id, creato_il, trasferito_il, riscattato_il, revocato_il,
            source_referral_id, invited_user_id, selected_mode, target_billing_period,
            reserved_for_payment_id, idempotency_issue_key, idempotency_redeem_key
        ) VALUES (?, ?, ?, NULL, ?, NULL, ?, 0, 'attivo', ?, NULL, ?, NULL, NULL, NULL,
                  ?, ?, NULL, NULL, NULL, ?, NULL)
        """,
        (
            voucher_id, codice, invitante_id, pro_transaction_id, VOUCHER_DISCOUNT_CENTS,
            scade_iso, now_iso, source_ref_id, invited_user_id, issue_key,
        ),
    )
    registra_evento_voucher(
        conn,
        voucher_id=voucher_id,
        tipo_evento="CREATED_FROM_PRO_CONVERSION",
        attore_user_id=invitante_id,
        dettagli={
            "source_referral_id": source_ref_id,
            "pro_transaction_id": pro_transaction_id,
            "valore_centesimi": VOUCHER_DISCOUNT_CENTS,
            "scade_il": scade_iso,
        },
        now_iso=now_iso,
    )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone())


def prenota_voucher_rinnovo(
    db_target: Path | str | None,
    *,
    voucher_id: str,
    user_id: str,
    modalita: str,
    target_billing_period: str,
    reserved_for_payment_id: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Prenota un voucher (5,00 EUR) per un preciso periodo di fatturazione futuro (Ultra o Pro)."""
    if modalita not in (MODE_ULTRA_NEXT_MONTH, MODE_PRO_NEXT_MONTH):
        raise VoucherError("INVALID_RESERVE_MODE", "La prenotazione è consentita solo per rinnovi mensili futuri.", 422)
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    periodo = valida_periodo_futuro(target_billing_period, now_utc=now_dt)

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            row = conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone()
            if not row:
                raise VoucherError("VOUCHER_NOT_FOUND", "Voucher non trovato.", 404)
            v = dict(row)
            if is_voucher_scaduto(v, now_dt):
                conn.execute("UPDATE voucher SET stato = 'scaduto' WHERE voucher_id = ?", (voucher_id,))
                raise VoucherError("VOUCHER_EXPIRED", "Il voucher è scaduto.", 409)

            if modalita == MODE_ULTRA_NEXT_MONTH:
                if v["proprietario_user_id"] != user_id:
                    raise VoucherError("VOUCHER_FORBIDDEN", "Solo il proprietario Ultra può prenotare questo voucher.", 403)
                if v["stato"] != "attivo":
                    raise VoucherError("VOUCHER_NOT_RESERVABLE", f"Il voucher non è prenotabile (stato: {v['stato']}).", 409)
                u = conn.execute("SELECT piano FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
                if not u or str(u["piano"] or "").strip().lower() != "ultra":
                    raise VoucherError("ULTRA_PLAN_REQUIRED", "Lo sconto sul rinnovo Ultra richiede un piano Ultra attivo.", 409)
                stato_atteso = "attivo"
            else:
                if v["proprietario_user_id"] == user_id:
                    raise VoucherError("VOUCHER_SELF_USE_PRO_FORBIDDEN", "Il proprietario Ultra non può usare su Pro il proprio voucher senza trasferirlo.", 409)
                if v["beneficiario_user_id"] != user_id:
                    raise VoucherError("VOUCHER_FORBIDDEN", "Questo voucher appartiene a un altro beneficiario.", 403)
                if v["stato"] != "trasferito":
                    raise VoucherError("VOUCHER_NOT_RESERVABLE", f"Il voucher non è prenotabile (stato: {v['stato']}).", 409)
                stato_atteso = "trasferito"

            cur = conn.execute(
                """
                UPDATE voucher
                SET stato = 'riservato', selected_mode = ?, modalita_uso = ?,
                    target_billing_period = ?, reserved_for_payment_id = ?
                WHERE voucher_id = ? AND stato = ?
                """,
                (modalita, modalita, periodo, reserved_for_payment_id, voucher_id, stato_atteso),
            )
            if cur.rowcount != 1:
                raise VoucherError("VOUCHER_CONFLICT", "Voucher già prenotato, trasferito o utilizzato.", 409)

            registra_evento_voucher(
                conn,
                voucher_id=voucher_id,
                tipo_evento="RESERVED",
                attore_user_id=user_id,
                dettagli={
                    "selected_mode": modalita,
                    "target_billing_period": periodo,
                    "reserved_for_payment_id": reserved_for_payment_id,
                },
                now_iso=now_iso,
            )
            return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone())
    finally:
        conn.close()


def rilascia_prenotazione_voucher_su_conn(
    conn: Any,
    *,
    voucher_id: str,
    reason: str,
    attore_user_id: str | None = None,
    event_id: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any] | None:
    """Rilascia una prenotazione (rinnovo fallito/annullato) senza perdere né duplicare il credito."""
    row = conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone()
    if not row:
        return None
    v = dict(row)
    if v["stato"] != "riservato":
        return v
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    nuovo_stato = "trasferito" if v["beneficiario_user_id"] else "attivo"
    conn.execute(
        """
        UPDATE voucher
        SET stato = ?, selected_mode = NULL, modalita_uso = NULL,
            target_billing_period = NULL, reserved_for_payment_id = NULL
        WHERE voucher_id = ? AND stato = 'riservato'
        """,
        (nuovo_stato, voucher_id),
    )
    registra_evento_voucher(
        conn,
        voucher_id=voucher_id,
        tipo_evento="RESERVATION_RELEASED",
        attore_user_id=attore_user_id,
        dettagli={"reason": reason, "event_id": event_id, "stato_ripristinato": nuovo_stato},
        now_iso=now_iso,
    )
    return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone())


def rilascia_prenotazione_voucher(
    db_target: Path | str | None,
    *,
    voucher_id: str,
    user_id: str,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            row = conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone()
            if not row:
                raise VoucherError("VOUCHER_NOT_FOUND", "Voucher non trovato.", 404)
            v = dict(row)
            titolare = v["beneficiario_user_id"] or v["proprietario_user_id"]
            if titolare != user_id:
                raise VoucherError("VOUCHER_FORBIDDEN", "Non autorizzato a rilasciare questo voucher.", 403)
            if v["stato"] != "riservato":
                raise VoucherError("VOUCHER_NOT_RESERVED", "Il voucher non è in stato riservato.", 409)
            out = rilascia_prenotazione_voucher_su_conn(
                conn,
                voucher_id=voucher_id,
                reason="user_cancelled_reservation",
                attore_user_id=user_id,
                now_utc=now_utc,
            )
            assert out is not None
            return out
    finally:
        conn.close()


def trasferisci_voucher(
    db_target: Path | str | None,
    *,
    voucher_id: str,
    proprietario_user_id: str,
    beneficiario_user_id: str,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Trasferisce un voucher attivo da proprietario Ultra a un beneficiario Pro (vieta autocessione e ritrasferimento)."""
    if proprietario_user_id == beneficiario_user_id:
        raise VoucherError("VOUCHER_SELF_TRANSFER", "Non puoi trasferire il voucher a te stesso.", 409)

    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            row = conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone()
            if not row:
                raise VoucherError("VOUCHER_NOT_FOUND", "Voucher non trovato.", 404)
            v = dict(row)
            if v["proprietario_user_id"] != proprietario_user_id:
                raise VoucherError("VOUCHER_FORBIDDEN", "Solo il proprietario originario Ultra può trasferire il voucher.", 403)
            if v["stato"] != "attivo":
                raise VoucherError("VOUCHER_NOT_TRANSFERABLE", f"Il voucher non è trasferibile (stato: {v['stato']}).", 409)
            if is_voucher_scaduto(v, now_dt):
                conn.execute("UPDATE voucher SET stato = 'scaduto' WHERE voucher_id = ?", (voucher_id,))
                raise VoucherError("VOUCHER_EXPIRED", "Il voucher è scaduto.", 409)

            cur = conn.execute(
                """
                UPDATE voucher
                SET stato = 'trasferito', beneficiario_user_id = ?, selected_mode = NULL,
                    modalita_uso = NULL, trasferito_il = ?
                WHERE voucher_id = ? AND proprietario_user_id = ? AND stato = 'attivo'
                """,
                (beneficiario_user_id, now_iso, voucher_id, proprietario_user_id),
            )
            if cur.rowcount != 1:
                raise VoucherError("VOUCHER_CONFLICT", "Voucher già prenotato, utilizzato o trasferito.", 409)

            registra_evento_voucher(
                conn,
                voucher_id=voucher_id,
                tipo_evento="TRANSFERRED",
                attore_user_id=proprietario_user_id,
                dettagli={"beneficiario_user_id": beneficiario_user_id},
                now_iso=now_iso,
            )
            return dict(conn.execute("SELECT * FROM voucher WHERE voucher_id = ?", (voucher_id,)).fetchone())
    finally:
        conn.close()


def elenca_voucher_utente(db_target: Path | str | None, user_id: str) -> list[dict[str, Any]]:
    conn = _apri_e_assicura(db_target)
    try:
        rows = conn.execute(
            """
            SELECT * FROM voucher
            WHERE proprietario_user_id = ? OR beneficiario_user_id = ?
            ORDER BY creato_il DESC
            """,
            (user_id, user_id),
        ).fetchall()
        ha_pro_prec = ha_precedente_attivazione_pro(conn, user_id)
        prossimo = prossimo_periodo_mese()
        out: list[dict[str, Any]] = []
        for r in rows:
            v = dict(r)
            is_owner = v["proprietario_user_id"] == user_id
            v["ruolo_utente"] = "proprietario" if is_owner else "beneficiario"
            v["origine_etichetta"] = "Conversione Pro da invito" if v.get("source_referral_id") else "Voucher promozionale"
            v["prossimo_periodo_suggerito"] = prossimo
            v.pop("invited_user_id", None)
            if is_owner and v["stato"] == "attivo":
                azioni = [MODE_ULTRA_NEXT_MONTH, "TRANSFER_TO_PRO"]
            elif not is_owner and v["stato"] == "trasferito":
                azioni = [MODE_PRO_NEXT_MONTH] if ha_pro_prec else [MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH]
            elif v["stato"] == "riservato" and (v["beneficiario_user_id"] or v["proprietario_user_id"]) == user_id:
                azioni = ["RELEASE_RESERVATION"]
            else:
                azioni = []
            v["azioni_disponibili"] = azioni
            out.append(v)
        return out
    finally:
        conn.close()


def storico_eventi_voucher(db_target: Path | str | None, voucher_id: str) -> list[dict[str, Any]]:
    conn = _apri_e_assicura(db_target)
    try:
        rows = conn.execute(
            "SELECT * FROM voucher_eventi WHERE voucher_id = ? ORDER BY id ASC",
            (voucher_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
