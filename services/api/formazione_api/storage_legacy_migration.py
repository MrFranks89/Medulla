"""Inventario read-only, backup verificato e migrazione idempotente file legacy Render -> Supabase."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .account.db import DB_OPERATIONAL_ERRORS, applica_migrazioni, open_db, resolve_db_path
from .account.percorsi import UUID_CANONICO_REGEX
from .storage import Store
from .storage_backend import StorageBackend, SupabaseStorageBackend, create_storage_backend
from .storage_legacy_backup import (
    create_verified_backup_from_inventory,
    sha256_file as _sha256_file,
    verify_backup_manifest,
)

ALLOWED_SUPABASE_BUCKET = "medulla-storage"
_FILE_RE = re.compile(r"^([a-f0-9]{32})\.([A-Za-z0-9._-]{1,64})$")
_IGNORED_NAMES = {"accounts.sqlite3", "accounts.sqlite3-wal", "accounts.sqlite3-shm", "spesa.json"}
_IGNORED_DIRS = {".cache", "materialize_cache", "__pycache__"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _object_key(user_id: str, resource_id: str, suffix: str) -> str:
    if user_id == "local":
        return f"local/{resource_id}.{suffix}"
    return f"users/{user_id}/{resource_id}.{suffix}"


def _extract_metadata(folder: Path, resource_id: str, suffix: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Recupera metadati tecnici non sensibili (kind, document_id, nome_file) senza esporre contenuti."""
    meta: dict[str, Any] = {"kind": None, "document_id": None, "nome_file": None}
    anomalies: list[dict[str, Any]] = []
    doc_path = folder / f"{resource_id}.document.json"
    if doc_path.exists():
        try:
            raw = json.loads(doc_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                meta["kind"] = raw.get("kind")
                meta["document_id"] = raw.get("id") or raw.get("documentId") or resource_id
                meta["nome_file"] = raw.get("name")
        except Exception:
            if suffix == "document.json":
                anomalies.append({"type": "unreadable_json", "resource_id": resource_id, "suffix": suffix})
    elif suffix == "source":
        anomalies.append({"type": "missing_metadata", "resource_id": resource_id, "suffix": suffix})

    if suffix.endswith(".json") and suffix != "document.json":
        target = folder / f"{resource_id}.{suffix}"
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                meta["document_id"] = meta["document_id"] or raw.get("documentId")
                meta["nome_file"] = meta["nome_file"] or raw.get("name")
        except Exception:
            anomalies.append({"type": "unreadable_json", "resource_id": resource_id, "suffix": suffix})
    return meta, anomalies


def _load_remote_index(db_target: Path | str | None) -> dict[str, dict[str, Any]]:
    conn = open_db(resolve_db_path(db_target))
    try:
        try:
            rows = conn.execute(
                "SELECT object_key, user_id, resource_id, suffix, size_bytes, sha256, kind, document_id, nome_file FROM storage_oggetti"
            ).fetchall()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            rows = []
        return {str(r["object_key"]): dict(r) for r in rows}
    finally:
        conn.close()


def _scan_dir(base_root: Path, folder: Path, user_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if not folder.exists():
        return entries, anomalies

    seen_keys: set[str] = set()
    for p in sorted(folder.iterdir()):
        if p.is_dir():
            continue
        if p.name in _IGNORED_NAMES or p.name.endswith(".tmp"):
            continue
        rel = p.relative_to(base_root).as_posix()
        m = _FILE_RE.fullmatch(p.name)
        if not m:
            anomalies.append({"type": "unexpected_name", "user_id": user_id, "relative_path": rel})
            continue
        resource_id, suffix = m.group(1), m.group(2)
        key = _object_key(user_id, resource_id, suffix)
        if key in seen_keys:
            anomalies.append({"type": "duplicate", "object_key": key, "relative_path": rel})
            continue
        seen_keys.add(key)
        size_bytes, digest = _sha256_file(p)
        meta, meta_anomalies = _extract_metadata(folder, resource_id, suffix)
        for a in meta_anomalies:
            a.setdefault("user_id", user_id)
            a.setdefault("relative_path", rel)
            anomalies.append(a)
        entries.append(
            {
                "user_id": user_id,
                "resource_id": resource_id,
                "suffix": suffix,
                "relative_path": rel,
                "object_key": key,
                "size_bytes": size_bytes,
                "sha256": digest,
                "kind": meta["kind"],
                "document_id": meta["document_id"],
                "nome_file": meta["nome_file"],
            }
        )
    return entries, anomalies


def build_legacy_inventory(
    base_root: Path | str,
    *,
    db_target: Path | str | None = None,
) -> dict[str, Any]:
    """Produce l'inventario read-only dei file locali e lo confronta con storage_oggetti."""
    root = Path(base_root).resolve()
    now_iso = datetime.now(timezone.utc).isoformat()
    local_items: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    if root.exists():
        # 1. File nella radice legacy ('local')
        loc_entries, loc_anoms = _scan_dir(root, root, "local")
        local_items.extend(loc_entries)
        anomalies.extend(loc_anoms)

        # 2. Directory per-utente: utenti/<uuid>/
        utenti_dir = root / "utenti"
        if utenti_dir.exists() and utenti_dir.is_dir():
            for child in sorted(utenti_dir.iterdir()):
                if not child.is_dir() or child.name in _IGNORED_DIRS:
                    continue
                if not UUID_CANONICO_REGEX.match(child.name):
                    anomalies.append(
                        {
                            "type": "orphan",
                            "user_id": child.name,
                            "relative_path": child.relative_to(root).as_posix(),
                        }
                    )
                    continue
                u_entries, u_anoms = _scan_dir(root, child, child.name.lower())
                local_items.extend(u_entries)
                anomalies.extend(u_anoms)

    remote_index = _load_remote_index(db_target or root)
    classified: list[dict[str, Any]] = []
    counts = {"LOCAL_ONLY": 0, "REMOTE_ONLY": 0, "MATCH": 0, "CONFLICT": 0}
    local_keys: set[str] = set()

    for item in local_items:
        key = item["object_key"]
        local_keys.add(key)
        rem = remote_index.get(key)
        if rem is None:
            status = "LOCAL_ONLY"
        elif str(rem.get("sha256") or "") == item["sha256"]:
            status = "MATCH"
        else:
            status = "CONFLICT"
        counts[status] += 1
        classified.append({**item, "classification": status})

    for key, rem in sorted(remote_index.items()):
        if key not in local_keys:
            counts["REMOTE_ONLY"] += 1
            classified.append(
                {
                    "user_id": rem["user_id"],
                    "resource_id": rem["resource_id"],
                    "suffix": rem["suffix"],
                    "relative_path": None,
                    "object_key": key,
                    "size_bytes": int(rem.get("size_bytes") or 0),
                    "sha256": str(rem.get("sha256") or ""),
                    "kind": rem.get("kind"),
                    "document_id": rem.get("document_id"),
                    "nome_file": rem.get("nome_file"),
                    "classification": "REMOTE_ONLY",
                }
            )

    return {
        "inventoried_at": now_iso,
        "base_root": str(root),
        "counts": counts,
        "items": classified,
        "anomalies": anomalies,
    }


def create_verified_backup(base_root: Path | str, backup_dir: Path | str) -> dict[str, Any]:
    """Crea un backup byte-for-byte fuori da base_root e verifica gli SHA-256 dopo la copia."""
    return create_verified_backup_from_inventory(base_root, backup_dir, build_legacy_inventory)


def _content_type_for(suffix: str, kind: str | None) -> str:
    if suffix.endswith(".json"):
        return "application/json"
    if suffix.endswith(".png"):
        return "image/png"
    if kind == "pdf":
        return "application/pdf"
    if kind == "text":
        return "text/plain; charset=utf-8"
    guessed, _ = mimetypes.guess_type(f"file.{suffix}")
    return guessed or "application/octet-stream"


def _blocked(
    reason: str,
    *,
    dry_run: bool,
    matches: list[dict[str, Any]],
    remote_only: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
    rollback_plan: dict[str, Any],
    conflicts: list[str] | None = None,
    migrated: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "reason": reason,
        "dry_run": dry_run,
        "migrated": migrated or [],
        "already_present": [it["object_key"] for it in matches],
        "conflicts": conflicts or [],
        "remote_only": [it["object_key"] for it in remote_only],
        "anomalies": anomalies,
        "rollback_plan": rollback_plan,
    }


def migrate_legacy_storage(
    base_root: Path | str,
    *,
    backend: StorageBackend | None = None,
    db_target: Path | str | None = None,
    backup_dir: Path | str | None = None,
    dry_run: bool = True,
    allow_non_supabase: bool = False,
) -> dict[str, Any]:
    """Trasferisce in modo idempotente i soli file LOCAL_ONLY verso lo Storage remoto."""
    root = Path(base_root).resolve()
    inv = build_legacy_inventory(root, db_target=db_target or root)
    items = inv["items"]
    local_only = [it for it in items if it["classification"] == "LOCAL_ONLY"]
    matches = [it for it in items if it["classification"] == "MATCH"]
    conflicts = [it for it in items if it["classification"] == "CONFLICT"]
    remote_only = [it for it in items if it["classification"] == "REMOTE_ONLY"]
    rollback_plan = {
        "original_local_files_preserved": True,
        "backup_dir": str(Path(backup_dir).resolve()) if backup_dir else None,
        "steps": [
            "Non eliminare i file locali originali né il backup prima del collaudo post-migrazione.",
            "In caso di anomalia, mantenere il backup verificato e ripristinare da backup_manifest.json.",
        ],
    }
    common = dict(matches=matches, remote_only=remote_only, anomalies=inv["anomalies"], rollback_plan=rollback_plan)

    if conflicts:
        return _blocked("CONFLICTS_DETECTED", dry_run=dry_run, conflicts=[it["object_key"] for it in conflicts], **common)
    if dry_run:
        return {
            "status": "PASS",
            "reason": "DRY_RUN",
            "dry_run": True,
            "planned_migrations": [it["object_key"] for it in local_only],
            "migrated": [],
            "already_present": [it["object_key"] for it in matches],
            "conflicts": [],
            "remote_only": [it["object_key"] for it in remote_only],
            "anomalies": inv["anomalies"],
            "rollback_plan": rollback_plan,
        }

    backup_ok, backup_reason, backup_manifest = verify_backup_manifest(backup_dir)
    if not backup_ok:
        return _blocked(f"BACKUP_NOT_VERIFIED: {backup_reason}", dry_run=False, **common)

    target_backend = backend or create_storage_backend(root)
    if not target_backend.is_remote:
        return _blocked("TARGET_BACKEND_NOT_REMOTE", dry_run=False, **common)
    if isinstance(target_backend, SupabaseStorageBackend):
        if target_backend.bucket != ALLOWED_SUPABASE_BUCKET:
            return _blocked(f"INVALID_BUCKET: atteso {ALLOWED_SUPABASE_BUCKET}", dry_run=False, **common)
    elif not allow_non_supabase:
        return _blocked("NON_SUPABASE_BACKEND_NOT_ALLOWED", dry_run=False, **common)

    base_store = Store(root, backend=target_backend)
    migrated: list[dict[str, Any]] = []
    for item in local_only:
        src_path = root / str(item["relative_path"])
        raw_bytes = src_path.read_bytes()
        src_sha = _sha256_bytes(raw_bytes)
        if src_sha != item["sha256"]:
            return _blocked(
                f"SOURCE_CHANGED_DURING_MIGRATION: {item['object_key']}",
                dry_run=False,
                conflicts=[item["object_key"]],
                migrated=migrated,
                **common,
            )
        user_store = base_store.per_utente(str(item["user_id"]))
        key = user_store.save_bytes(
            str(item["resource_id"]),
            str(item["suffix"]),
            raw_bytes,
            content_type=_content_type_for(str(item["suffix"]), item.get("kind")),
            kind=item.get("kind"),
            document_id=item.get("document_id"),
            nome_file=item.get("nome_file"),
        )
        remote_sha = _sha256_bytes(target_backend.get_bytes(key))
        if remote_sha != src_sha:
            return _blocked(
                f"REMOTE_SHA_MISMATCH: {key}",
                dry_run=False,
                conflicts=[key],
                migrated=migrated,
                **common,
            )
        migrated.append({"object_key": key, "size_bytes": len(raw_bytes), "sha256": remote_sha})

    return {
        "status": "PASS",
        "reason": "MIGRATED",
        "dry_run": False,
        "migrated": migrated,
        "already_present": [it["object_key"] for it in matches],
        "conflicts": [],
        "remote_only": [it["object_key"] for it in remote_only],
        "anomalies": inv["anomalies"],
        "backup": {
            "dir": str(Path(backup_dir).resolve()) if backup_dir else None,
            "file_count": backup_manifest["file_count"] if backup_manifest else 0,
            "total_bytes": backup_manifest["total_bytes"] if backup_manifest else 0,
        },
        "rollback_plan": rollback_plan,
    }
