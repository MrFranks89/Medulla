"""Backup esterno verificato SHA-256 per la migrazione storage legacy Render -> Supabase."""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


def sha256_file(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as f:
        while chunk := f.read(65536):
            total += len(chunk)
            h.update(chunk)
    return total, h.hexdigest()


def create_verified_backup_from_inventory(
    base_root: Path | str,
    backup_dir: Path | str,
    inventory_fn: Callable[[Path], dict[str, Any]],
) -> dict[str, Any]:
    """Crea un backup byte-for-byte fuori da base_root e verifica gli SHA-256 dopo la copia."""
    src_root = Path(base_root).resolve()
    dst_root = Path(backup_dir).resolve()
    if dst_root == src_root or src_root in dst_root.parents:
        raise ValueError("La directory di backup deve essere esterna alla directory sorgente.")

    dst_root.mkdir(parents=True, exist_ok=True)
    inventory = inventory_fn(src_root)
    local_items = [it for it in inventory["items"] if it["relative_path"]]

    manifest_files: list[dict[str, Any]] = []
    total_bytes = 0
    for item in local_items:
        rel = str(item["relative_path"])
        src_file = src_root / rel
        dst_file = dst_root / "files" / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        copied_size, copied_sha = sha256_file(dst_file)
        if copied_size != item["size_bytes"] or copied_sha != item["sha256"]:
            raise RuntimeError(f"Checksum backup non coerente per {rel}")
        total_bytes += copied_size
        manifest_files.append(
            {
                "object_key": item["object_key"],
                "relative_path": rel,
                "size_bytes": copied_size,
                "sha256": copied_sha,
            }
        )

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_root": str(src_root),
        "backup_dir": str(dst_root),
        "file_count": len(manifest_files),
        "total_bytes": total_bytes,
        "verified": True,
        "restore_procedure": (
            "Copiare i file da <backup_dir>/files/ verso la directory dati preservando i percorsi "
            "relativi e verificare ogni SHA-256 rispetto a backup_manifest.json."
        ),
        "files": manifest_files,
    }
    (dst_root / "backup_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def verify_backup_manifest(backup_dir: Path | str | None) -> tuple[bool, str, dict[str, Any] | None]:
    """Verifica esistenza, leggibilità e checksum SHA-256 di tutti i file nel backup."""
    if not backup_dir:
        return False, "Directory di backup non specificata.", None
    bdir = Path(backup_dir).resolve()
    manifest_path = bdir / "backup_manifest.json"
    if not manifest_path.exists():
        return False, "backup_manifest.json assente.", None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return False, "backup_manifest.json illeggibile.", None

    files = manifest.get("files")
    if not isinstance(files, list):
        return False, "Manifest backup privo di elenco file.", None

    for entry in files:
        rel = str(entry.get("relative_path") or "")
        expected_sha = str(entry.get("sha256") or "")
        fpath = bdir / "files" / rel
        if not fpath.exists():
            return False, f"File mancante nel backup: {rel}", None
        _, actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            return False, f"Checksum corrotto nel backup: {rel}", None
    return True, "OK", manifest
