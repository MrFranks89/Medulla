"""Audit cambi piano e calcolo downgrade sicuro dopo rimborso/chargeback (P1)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, open_db, resolve_db_path


def registra_audit_piano(
    conn: Any,
    *,
    user_id: str,
    piano_precedente: str | None,
    piano_nuovo: str,
    motivo: str,
    transaction_id: str | None,
    evento_webhook_id: str | None,
    dettagli: dict[str, Any],
    now_iso: str,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_cambi_piano (
            user_id, piano_precedente, piano_nuovo, motivo,
            transaction_id, evento_webhook_id, dettagli_json, creato_il
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            piano_precedente,
            piano_nuovo,
            motivo,
            transaction_id,
            evento_webhook_id,
            json.dumps(dettagli, ensure_ascii=False),
            now_iso,
        ),
    )


def calcola_piano_dopo_rimborso(conn: Any, *, user_id: str, refunded_tx_id: str) -> tuple[str, str | None]:
    """Determina il piano residuo valido dopo rimborso/chargeback proteggendo acquisti successivi validi."""
    rows = conn.execute(
        """
        SELECT transaction_id, piano, completato_il FROM transazioni_acquisto
        WHERE user_id = ? AND stato = 'completed' AND transaction_id != ?
        ORDER BY completato_il DESC
        """,
        (user_id, refunded_tx_id),
    ).fetchall()
    if not rows:
        return "base", None
    for r in rows:
        if str(r["piano"]).lower() == "ultra":
            return "ultra", r["transaction_id"]
    return str(rows[0]["piano"]).lower(), rows[0]["transaction_id"]


def storico_audit_cambi_piano(db_target: Path | str | None, user_id: str) -> list[dict[str, Any]]:
    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            rows = conn.execute(
                "SELECT * FROM audit_cambi_piano WHERE user_id = ? ORDER BY id ASC",
                (user_id,),
            ).fetchall()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            rows = []
        return [dict(r) for r in rows]
    finally:
        conn.close()
