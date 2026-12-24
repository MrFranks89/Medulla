"""Indice metadati relazionale e controllo proprietà per oggetti persistenti (A1)."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .account.db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .storage_backend import StorageBackend

logger = logging.getLogger("formazione_api.storage")

_ID_RE = re.compile(r"^([a-f0-9]{32})\.(.+)$")


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM storage_oggetti LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def registra_oggetto(
    db_target: Path | str | None,
    *,
    object_key: str,
    user_id: str,
    resource_id: str,
    suffix: str,
    size_bytes: int,
    sha256: str,
    kind: str | None = None,
    document_id: str | None = None,
    nome_file: str | None = None,
) -> None:
    """Registra o aggiorna i metadati dell'oggetto in una transazione atomica."""
    now = datetime.now(timezone.utc).isoformat()
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            existing = conn.execute(
                "SELECT user_id, creato_il FROM storage_oggetti WHERE object_key = ?",
                (object_key,),
            ).fetchone()
            if existing and existing["user_id"] != user_id:
                raise PermissionError("Violazione proprietà oggetto storage.")
            creato_il = existing["creato_il"] if existing else now
            conn.execute(
                """
                INSERT OR REPLACE INTO storage_oggetti (
                    object_key, user_id, resource_id, suffix, kind, document_id,
                    nome_file, size_bytes, sha256, creato_il, aggiornato_il
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    object_key,
                    user_id,
                    resource_id,
                    suffix,
                    kind,
                    document_id,
                    nome_file,
                    int(size_bytes),
                    sha256,
                    creato_il,
                    now,
                ),
            )
    finally:
        conn.close()


def ottieni_oggetto(db_target: Path | str | None, *, object_key: str, user_id: str) -> dict[str, Any] | None:
    """Restituisce i metadati solo se l'oggetto appartiene esattamente a `user_id`."""
    conn = _apri_e_assicura(db_target)
    try:
        row = conn.execute(
            "SELECT * FROM storage_oggetti WHERE object_key = ? AND user_id = ?",
            (object_key, user_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def esiste_per_altro_utente(db_target: Path | str | None, *, resource_id: str, suffix: str, user_id: str) -> bool:
    """True se la risorsa appartiene a un utente diverso."""
    conn = _apri_e_assicura(db_target)
    try:
        row = conn.execute(
            "SELECT 1 FROM storage_oggetti WHERE resource_id = ? AND suffix = ? AND user_id != ? LIMIT 1",
            (resource_id, suffix, user_id),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def elimina_oggetto(db_target: Path | str | None, *, object_key: str, user_id: str) -> bool:
    """Elimina la riga metadati se di proprietà di `user_id`."""
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            cur = conn.execute(
                "DELETE FROM storage_oggetti WHERE object_key = ? AND user_id = ?",
                (object_key, user_id),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


def elimina_risorsa_utente(db_target: Path | str | None, *, resource_id: str, user_id: str) -> list[str]:
    """Elimina tutti i metadati della risorsa per l'utente e ritorna le chiavi rimosse."""
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            rows = conn.execute(
                "SELECT object_key FROM storage_oggetti WHERE resource_id = ? AND user_id = ?",
                (resource_id, user_id),
            ).fetchall()
            keys = [r["object_key"] for r in rows]
            if keys:
                conn.execute(
                    "DELETE FROM storage_oggetti WHERE resource_id = ? AND user_id = ?",
                    (resource_id, user_id),
                )
            return keys
    finally:
        conn.close()


def elimina_tutti_oggetti_utente(db_target: Path | str | None, *, user_id: str) -> list[str]:
    """Elimina tutti i metadati di un utente (es. cancellazione account) e ritorna le chiavi."""
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            rows = conn.execute(
                "SELECT object_key FROM storage_oggetti WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            keys = [r["object_key"] for r in rows]
            if keys:
                conn.execute("DELETE FROM storage_oggetti WHERE user_id = ?", (user_id,))
            return keys
    finally:
        conn.close()


def elenca_oggetti_utente(
    db_target: Path | str | None,
    *,
    user_id: str,
    suffix: str | None = None,
) -> list[dict[str, Any]]:
    """Elenca i metadati degli oggetti posseduti da `user_id`."""
    conn = _apri_e_assicura(db_target)
    try:
        if suffix is not None:
            rows = conn.execute(
                """
                SELECT * FROM storage_oggetti
                WHERE user_id = ? AND suffix = ?
                ORDER BY aggiornato_il DESC
                """,
                (user_id, suffix),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM storage_oggetti
                WHERE user_id = ?
                ORDER BY aggiornato_il DESC
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def migra_oggetti_locali(
    base_dir: Path | str,
    db_target: Path | str | None,
    backend: StorageBackend,
    *,
    user_id: str = "local",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Migrazione/recupero controllato di file locali esistenti verso backend+indice.

    Non cancella mai i file originali su disco; con dry_run=True esegue solo inventario.
    """
    base = Path(base_dir)
    scan_dir = base if user_id == "local" else (base / "users" / user_id)
    trovati: list[str] = []
    migrati: list[str] = []
    saltati: list[str] = []

    if not scan_dir.exists():
        return {"dryRun": dry_run, "found": 0, "migrated": 0, "skipped": 0, "keys": []}

    for path in sorted(scan_dir.iterdir()):
        if not path.is_file() or path.name.endswith(".tmp"):
            continue
        match = _ID_RE.match(path.name)
        if not match:
            continue
        res_id, suffix = match.group(1), match.group(2)
        obj_key = f"local/{res_id}.{suffix}" if user_id == "local" else f"users/{user_id}/{res_id}.{suffix}"
        trovati.append(obj_key)
        if dry_run:
            continue
        if ottieni_oggetto(db_target, object_key=obj_key, user_id=user_id) and backend.exists(obj_key):
            saltati.append(obj_key)
            continue
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        ctype = "application/json" if suffix.endswith(".json") else "application/octet-stream"
        backend.put_bytes(obj_key, data, content_type=ctype)
        try:
            registra_oggetto(
                db_target,
                object_key=obj_key,
                user_id=user_id,
                resource_id=res_id,
                suffix=suffix,
                size_bytes=len(data),
                sha256=digest,
            )
        except Exception:
            backend.delete(obj_key)
            raise
        migrati.append(obj_key)

    return {
        "dryRun": dry_run,
        "found": len(trovati),
        "migrated": len(migrati),
        "skipped": len(saltati),
        "keys": trovati,
    }
