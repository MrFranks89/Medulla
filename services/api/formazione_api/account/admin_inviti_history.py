"""Caricamento e arricchimento read-only dello storico inviti e accrediti referral per console admin."""
from __future__ import annotations

import json
from typing import Any

from .db import DB_OPERATIONAL_ERRORS

_INVITI_COLUMNS = (
    "invito_id, invitante_user_id, invitato_user_id, email_invitata_norm, "
    "codice_referral, canale, stato, email_stato, creato_il, scade_il, registrato_il"
)


def _rows_safe(conn: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except DB_OPERATIONAL_ERRORS:
        return []


def _parse_segnali(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if not raw or not isinstance(raw, str):
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _scegli_log_referral(
    inv: dict[str, Any],
    logs_by_pair: dict[tuple[str, str], list[dict[str, Any]]],
    logs_by_invitee: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    invitato_id = str(inv.get("invitato_user_id") or "")
    invitante_id = str(inv.get("invitante_user_id") or "")
    codice = str(inv.get("codice_referral") or "")
    if not invitato_id:
        return None
    candidati = logs_by_pair.get((invitato_id, invitante_id), [])
    if not candidati and codice:
        candidati = [r for r in logs_by_invitee.get(invitato_id, []) if str(r.get("codice") or "") == codice]
    if not candidati:
        return None
    # Preferisce l'esito più recente con stesso codice; evita che un ritentativo 'GIA_ACCREDITATO'
    # mascheri un esito precedente specifico se disponibile.
    con_codice = [r for r in candidati if str(r.get("codice") or "") == codice] or candidati
    non_duplicato = [r for r in con_codice if str(r.get("esito") or "") != "GIA_ACCREDITATO"]
    return non_duplicato[0] if non_duplicato else con_codice[0]


def _arricchisci_invito(
    raw: dict[str, Any],
    *,
    direzione: str,
    all_users: dict[str, dict[str, Any]],
    accrediti_by_pair: dict[tuple[str, str], dict[str, Any]],
    logs_by_pair: dict[tuple[str, str], list[dict[str, Any]]],
    logs_by_invitee: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    invitante_id = str(raw.get("invitante_user_id") or "")
    invitato_id = str(raw.get("invitato_user_id") or "") or None
    stato = str(raw.get("stato") or "")
    item: dict[str, Any] = {
        "invito_id": raw.get("invito_id"),
        "invitante_user_id": invitante_id,
        "invitato_user_id": invitato_id,
        "email_invitata_norm": raw.get("email_invitata_norm"),
        "codice_referral": raw.get("codice_referral"),
        "canale": raw.get("canale"),
        "stato": stato,
        "email_stato": raw.get("email_stato"),
        "creato_il": raw.get("creato_il"),
        "scade_il": raw.get("scade_il"),
        "registrato_il": raw.get("registrato_il"),
    }
    if direzione == "sent":
        other = all_users.get(invitato_id, {}) if invitato_id else {}
        item["invitato_email"] = other.get("email") or raw.get("email_invitata_norm")
        item["invitato_nome"] = other.get("nome_visualizzato")
    else:
        other = all_users.get(invitante_id, {})
        item["invitante_email"] = other.get("email")
        item["invitante_nome"] = other.get("nome_visualizzato")

    accredito = accrediti_by_pair.get((invitato_id, invitante_id)) if invitato_id else None
    log = _scegli_log_referral(item, logs_by_pair, logs_by_invitee) if invitato_id else None
    if accredito is not None:
        item["referral_accreditato"] = True
        item["referral_esito"] = "ACCREDITATO"
        item["referral_accreditato_il"] = accredito.get("creato_il")
        item["referral_log_creato_il"] = log.get("creato_il") if log else None
        item["referral_segnali"] = _parse_segnali(log.get("segnali")) if log else []
    elif log is not None:
        item["referral_accreditato"] = False
        item["referral_esito"] = str(log.get("esito") or "NON_ACCREDITATO")
        item["referral_accreditato_il"] = None
        item["referral_log_creato_il"] = log.get("creato_il")
        item["referral_segnali"] = _parse_segnali(log.get("segnali"))
    else:
        item["referral_accreditato"] = False
        item["referral_esito"] = "NON_ACCREDITATO" if stato == "registered" else None
        item["referral_accreditato_il"] = None
        item["referral_log_creato_il"] = None
        item["referral_segnali"] = []
    return item


def carica_storico_inviti_utente(
    conn: Any,
    user_id: str,
    all_users: dict[str, dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Restituisce (invites_sent, invites_received, referral_credits_sent, referral_credits_received).

    Non seleziona mai `token_hash` e non usa JOIN moltiplicativi su `referral_log`.
    """
    raw_sent = _rows_safe(
        conn,
        f"SELECT {_INVITI_COLUMNS} FROM inviti WHERE invitante_user_id = ? ORDER BY creato_il DESC, invito_id DESC",
        (user_id,),
    )
    raw_received = _rows_safe(
        conn,
        f"SELECT {_INVITI_COLUMNS} FROM inviti WHERE invitato_user_id = ? ORDER BY creato_il DESC, invito_id DESC",
        (user_id,),
    )
    accrediti_rows = _rows_safe(
        conn,
        "SELECT invitato_user_id, invitante_user_id, codice, creato_il FROM referral_accrediti "
        "WHERE invitante_user_id = ? OR invitato_user_id = ? ORDER BY creato_il DESC",
        (user_id, user_id),
    )
    log_rows = _rows_safe(
        conn,
        "SELECT id, invitato_user_id, invitante_user_id, codice, esito, segnali, creato_il FROM referral_log "
        "WHERE invitante_user_id = ? OR invitato_user_id = ? ORDER BY creato_il DESC, id DESC",
        (user_id, user_id),
    )

    accrediti_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    credits_sent: list[dict[str, Any]] = []
    credits_received: list[dict[str, Any]] = []
    for acc in accrediti_rows:
        invitato = str(acc.get("invitato_user_id") or "")
        invitante = str(acc.get("invitante_user_id") or "")
        accrediti_by_pair[(invitato, invitante)] = acc
        if invitante == user_id:
            other = all_users.get(invitato, {})
            credits_sent.append({
                **acc,
                "invitato_email": other.get("email"),
                "invitato_nome": other.get("nome_visualizzato"),
            })
        if invitato == user_id:
            other = all_users.get(invitante, {})
            credits_received.append({
                **acc,
                "invitante_email": other.get("email"),
                "invitante_nome": other.get("nome_visualizzato"),
            })

    logs_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    logs_by_invitee: dict[str, list[dict[str, Any]]] = {}
    for lg in log_rows:
        invitato = str(lg.get("invitato_user_id") or "")
        invitante = str(lg.get("invitante_user_id") or "")
        if invitato and invitante:
            logs_by_pair.setdefault((invitato, invitante), []).append(lg)
        if invitato:
            logs_by_invitee.setdefault(invitato, []).append(lg)

    invites_sent = [
        _arricchisci_invito(
            r,
            direzione="sent",
            all_users=all_users,
            accrediti_by_pair=accrediti_by_pair,
            logs_by_pair=logs_by_pair,
            logs_by_invitee=logs_by_invitee,
        )
        for r in raw_sent
    ]
    invites_received = [
        _arricchisci_invito(
            r,
            direzione="received",
            all_users=all_users,
            accrediti_by_pair=accrediti_by_pair,
            logs_by_pair=logs_by_pair,
            logs_by_invitee=logs_by_invitee,
        )
        for r in raw_received
    ]
    return invites_sent, invites_received, credits_sent, credits_received
