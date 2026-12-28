"""Garbage collector per anteprime e file temporanei orfani con dry-run, età minima e audit (M5)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import time
from typing import Any

from .account.db import DB_OPERATIONAL_ERRORS, open_db, resolve_db_path

_PREVIEW_RE = re.compile(r"^([a-f0-9]{32})\.preview\.p\d+\.png$")
_SOURCE_RE = re.compile(r"^([a-f0-9]{32})\.source$")
_TMP_RE = re.compile(r"\.tmp$")

_PROTETTI_SUFFISSI = (
    ".document.json",
    ".extraction.json",
    ".draft.json",
    ".course.json",
    ".ripresa-generazione.json",
    ".concept-tree.json",
    ".concept-cache.json",
    ".pending-index.json",
)


def _risorse_in_uso_da_db(base_root: Path) -> set[str]:
    """Raccoglie gli extraction_id legati a lease o draft_jobs attivi per non toccarli mai."""
    attivi: set[str] = set()
    db_path = resolve_db_path(base_root)
    if not db_path.exists():
        return attivi
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = open_db(db_path)
    try:
        try:
            for row in conn.execute(
                "SELECT extraction_id FROM generazione_lease WHERE scade_il > ?",
                (now_iso,),
            ).fetchall():
                if row["extraction_id"]:
                    attivi.add(str(row["extraction_id"]))
        except DB_OPERATIONAL_ERRORS:
            pass
        try:
            for row in conn.execute(
                "SELECT extraction_id FROM draft_jobs WHERE stato IN ('queued', 'running', 'waiting_retry')"
            ).fetchall():
                if row["extraction_id"]:
                    attivi.add(str(row["extraction_id"]))
        except DB_OPERATIONAL_ERRORS:
            pass
    finally:
        conn.close()
    return attivi


def _scansiona_directory(
    dir_path: Path,
    *,
    scope: str,
    base_root: Path,
    min_age_seconds: float,
    now_ts: float,
    attivi_db: set[str],
) -> list[dict[str, Any]]:
    if not dir_path.exists() or not dir_path.is_dir():
        return []
    # Raccogli gli ID documento ancora referenziati in questa directory utente.
    doc_ids_validi: set[str] = set()
    for entry in dir_path.iterdir():
        if entry.is_file() and entry.name.endswith(".document.json"):
            doc_ids_validi.add(entry.name.split(".", 1)[0])

    candidati: list[dict[str, Any]] = []
    for entry in sorted(dir_path.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        nome = entry.name
        if nome.endswith(_PROTETTI_SUFFISSI) or ".sqlite3" in nome or nome.startswith("registro-spesa"):
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        age_s = now_ts - st.st_mtime
        if age_s < min_age_seconds:
            continue

        motivo: str | None = None
        res_id: str | None = None
        if _TMP_RE.search(nome):
            motivo = "orphan_temp_file"
            res_id = nome.split(".", 1)[0]
        elif m := _PREVIEW_RE.match(nome):
            res_id = m.group(1)
            if res_id not in doc_ids_validi:
                motivo = "orphan_preview"
        elif m := _SOURCE_RE.match(nome):
            res_id = m.group(1)
            if res_id not in doc_ids_validi:
                motivo = "orphan_materialized_source"

        if not motivo:
            continue
        if res_id and res_id in attivi_db:
            continue

        rel = entry.relative_to(base_root).as_posix()
        candidati.append(
            {
                "path": str(entry),
                "relative_path": rel,
                "scope": scope,
                "reason": motivo,
                "size_bytes": int(st.st_size),
                "age_seconds": round(age_s, 1),
            }
        )
    return candidati


def esegui_gc_storage(
    base_root: Path | str,
    *,
    min_age_seconds: float = 3600.0,
    dry_run: bool = True,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Individua e (solo con dry_run=False) rimuove anteprime/temporanei orfani con audit completo."""
    root = Path(base_root)
    now_ts = time.time() if now_epoch is None else float(now_epoch)
    attivi_db = _risorse_in_uso_da_db(root)

    candidati = _scansiona_directory(
        root,
        scope="local",
        base_root=root,
        min_age_seconds=min_age_seconds,
        now_ts=now_ts,
        attivi_db=attivi_db,
    )
    utenti_dir = root / "utenti"
    if utenti_dir.exists() and utenti_dir.is_dir():
        for u_dir in sorted(utenti_dir.iterdir(), key=lambda p: p.name):
            if u_dir.is_dir():
                candidati.extend(
                    _scansiona_directory(
                        u_dir,
                        scope=f"user:{u_dir.name}",
                        base_root=root,
                        min_age_seconds=min_age_seconds,
                        now_ts=now_ts,
                        attivi_db=attivi_db,
                    )
                )

    total_reclaimable = sum(c["size_bytes"] for c in candidati)
    deleted: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    if not dry_run:
        for item in candidati:
            p = Path(item["path"])
            try:
                p.unlink(missing_ok=True)
                deleted.append(item)
            except OSError as exc:
                errors.append({"relative_path": item["relative_path"], "error": str(exc)})

    return {
        "dry_run": dry_run,
        "min_age_seconds": min_age_seconds,
        "candidate_count": len(candidati),
        "total_bytes_reclaimable": total_reclaimable,
        "deleted_count": len(deleted),
        "reclaimed_bytes": sum(d["size_bytes"] for d in deleted),
        "candidates": [
            {k: v for k, v in c.items() if k != "path"}
            for c in candidati
        ],
        "errors": errors,
    }
