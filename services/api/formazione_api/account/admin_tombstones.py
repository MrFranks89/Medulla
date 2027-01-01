"""Sintesi e dettaglio read-only per tombstone di utenti eliminati (eliminazioni_account_job)."""
from __future__ import annotations

from typing import Any

from .db import DB_OPERATIONAL_ERRORS


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def sintesi_tombstone(
    job: dict[str, Any],
    storage_counts: dict[str, dict[str, int]],
    duel_counts: dict[str, int],
) -> dict[str, Any]:
    """Costruisce la riga di riepilogo per un account con eliminazione amministrativa completed."""
    uid = str(job["user_id"])
    counts = storage_counts.get(uid, {})
    games = duel_counts.get(uid, 0) + int(counts.get("gamification_count", 0))
    return {
        "user_id": uid,
        "email": job.get("target_email_norm"),
        "nome_visualizzato": None,
        "piano": job.get("target_piano"),
        "account_status": "deleted",
        "is_admin": False,
        "admin_source": None,
        "admin_revocable": False,
        "admin_granted_by": None,
        "admin_granted_at": None,
        "registrato_il": job.get("target_registrato_il"),
        "eliminato_il": job.get("completato_il"),
        "ultimo_accesso_il": None,
        "attivo_30_giorni": False,
        "documents_count": int(counts.get("documents_count", 0)),
        "courses_count": int(counts.get("courses_count", 0)),
        "duels_count": duel_counts.get(uid, 0),
        "gamification_count": int(counts.get("gamification_count", 0)),
        "gaming_count": games,
    }


def elenca_tombstone_completati(
    conn: Any,
    existing_user_ids: set[str],
    storage_counts: dict[str, dict[str, int]],
    duel_counts: dict[str, int],
) -> list[dict[str, Any]]:
    """Restituisce i tombstone completed non presenti in utenti (senza duplicati)."""
    try:
        jobs = _rows(
            conn,
            "SELECT * FROM eliminazioni_account_job WHERE stato = 'completed' ORDER BY completato_il DESC",
        )
    except DB_OPERATIONAL_ERRORS:
        return []
    out: list[dict[str, Any]] = []
    seen = set(existing_user_ids)
    for job in jobs:
        uid = str(job["user_id"])
        if uid in seen:
            continue
        seen.add(uid)
        out.append(sintesi_tombstone(job, storage_counts, duel_counts))
    return out


def dettaglio_tombstone(
    conn: Any,
    user_id: str,
    storage_counts: dict[str, dict[str, int]],
    duel_counts: dict[str, int],
) -> dict[str, Any] | None:
    """Costruisce il dettaglio storico/audit di un utente eliminato (senza 404 né documenti)."""
    try:
        row = conn.execute(
            "SELECT * FROM eliminazioni_account_job WHERE user_id = ? AND stato = 'completed'",
            (user_id,),
        ).fetchone()
    except DB_OPERATIONAL_ERRORS:
        return None
    if not row:
        return None
    job = dict(row)
    summary = sintesi_tombstone(job, storage_counts, duel_counts)
    try:
        plan_history = _rows(
            conn,
            "SELECT * FROM audit_cambi_piano WHERE user_id = ? ORDER BY creato_il ASC, id ASC",
            (user_id,),
        )
    except DB_OPERATIONAL_ERRORS:
        plan_history = []
    try:
        admin_audit = _rows(
            conn,
            "SELECT * FROM audit_admin WHERE target_user_id = ? ORDER BY creato_il DESC, id DESC LIMIT 100",
            (user_id,),
        )
    except DB_OPERATIONAL_ERRORS:
        admin_audit = []
    return {
        "user": summary,
        "is_deleted_tombstone": True,
        "deletion_job": job,
        "registrations": [],
        "plan_history": plan_history,
        "admin_audit": admin_audit,
        "transactions": [],
        "invites_sent": [],
        "invites_received": [],
        "referral_credits_sent": [],
        "referral_credits_received": [],
        "duels": [],
        "gamification": [],
        "documents": [],
    }
