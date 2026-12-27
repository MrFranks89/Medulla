"""Endpoint amministrativi read-only per diagnostica configurazione e inventario storage legacy."""
from __future__ import annotations

import os
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..storage_legacy_migration import ALLOWED_SUPABASE_BUCKET, build_legacy_inventory
from .auth import utente_corrente
from .config import is_auth_required
from .modelli import Utente
from .policy import richiedi_admin

router = APIRouter(prefix="/admin/storage-legacy", tags=["admin-storage-legacy"])

_INVENTORY_LOCK = threading.Lock()
_FORBIDDEN_QUERY_PARAMS = frozenset({"path", "data_dir", "dir", "bucket", "cmd", "command", "shell", "token"})


def _guard_strict_admin(request: Request, utente: Utente) -> None:
    """Impone autenticazione reale e ruolo admin server-side; vieta bypass locale e parametri arbitrari."""
    if not is_auth_required() or utente.user_id == "local":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ADMIN_REAL_AUTH_REQUIRED",
                "message": "Diagnostica storage disponibile solo con autenticazione reale amministratore.",
            },
        )
    richiedi_admin(utente)
    bad_params = [k for k in request.query_params.keys() if k.lower() in _FORBIDDEN_QUERY_PARAMS]
    if bad_params:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_QUERY_PARAMETERS",
                "message": "Parametri di percorso, comando o token non sono ammessi su questo endpoint.",
            },
        )


def _set_private_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"


@router.get("/config-check")
def admin_storage_legacy_config_check(
    request: Request,
    response: Response,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Verifica sintetica e sanificata della configurazione storage legacy (sola lettura)."""
    _guard_strict_admin(request, utente)
    _set_private_no_store(response)

    store = request.app.state.store
    base_root = Path(store.base_root).resolve()
    backend_name = (os.getenv("STORAGE_BACKEND") or ("supabase" if store.backend.is_remote else "local")).strip().lower()
    bucket = (
        getattr(store.backend, "bucket", None)
        or (os.getenv("SUPABASE_STORAGE_BUCKET") or ALLOWED_SUPABASE_BUCKET).strip()
    )
    service_role_configured = bool((os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip())
    database_url_configured = bool((os.getenv("DATABASE_URL") or "").strip())
    inventory_available = callable(build_legacy_inventory)
    data_dir_exists = base_root.exists() and base_root.is_dir()

    reasons: list[str] = []
    if not data_dir_exists:
        reasons.append("DATA_DIR_MISSING")
    if backend_name != "supabase":
        reasons.append("STORAGE_BACKEND_NOT_SUPABASE")
    if bucket != ALLOWED_SUPABASE_BUCKET:
        reasons.append("BUCKET_NAME_MISMATCH")
    if not service_role_configured:
        reasons.append("SUPABASE_SERVICE_ROLE_MISSING")
    if not database_url_configured:
        reasons.append("DATABASE_URL_MISSING")
    if not inventory_available:
        reasons.append("INVENTORY_MODULE_UNAVAILABLE")

    return {
        "data_dir_label": base_root.name or "data",
        "data_dir_exists": data_dir_exists,
        "storage_backend": backend_name,
        "bucket": bucket,
        "service_role_configured": service_role_configured,
        "database_url_configured": database_url_configured,
        "inventory_module_available": inventory_available,
        "ready": len(reasons) == 0,
        "reasons": reasons,
        "read_only": True,
        "migration_executed": False,
    }


@router.get("/inventory")
def admin_storage_legacy_inventory(
    request: Request,
    response: Response,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Esegue il solo inventario read-only tramite storage_legacy_migration (nessuna scrittura/migrazione)."""
    _guard_strict_admin(request, utente)
    _set_private_no_store(response)

    if not _INVENTORY_LOCK.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVENTORY_IN_PROGRESS",
                "message": "Un inventario storage è già in corso. Attendi il completamento prima di riprovare.",
            },
        )
    try:
        base_root = Path(request.app.state.store.base_root).resolve()
        try:
            raw = build_legacy_inventory(base_root, db_target=base_root)
        except Exception:
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "INVENTORY_FAILED",
                    "message": "Impossibile completare l'inventario read-only dello storage legacy.",
                },
            ) from None

        counts = dict(raw.get("counts") or {})
        local_only_count = int(counts.get("LOCAL_ONLY", 0))
        conflict_count = int(counts.get("CONFLICT", 0))
        items = raw.get("items") or []
        local_only_bytes = sum(
            int(it.get("size_bytes") or 0)
            for it in items
            if it.get("classification") == "LOCAL_ONLY"
        )
        anomalies = raw.get("anomalies") or []
        anomalies_by_type = dict(Counter(str(a.get("type") or "unknown") for a in anomalies))

        if conflict_count > 0 or len(anomalies) > 0:
            status_label = "ATTENTION_REQUIRED"
        elif local_only_count == 0:
            status_label = "NOT_NEEDED"
        else:
            status_label = "READY_FOR_BACKUP"

        return {
            "status": status_label,
            "inventoried_at": raw.get("inventoried_at"),
            "app_version": getattr(request.app, "version", "0.1.0"),
            "counts": {
                "LOCAL_ONLY": local_only_count,
                "MATCH": int(counts.get("MATCH", 0)),
                "REMOTE_ONLY": int(counts.get("REMOTE_ONLY", 0)),
                "CONFLICT": conflict_count,
            },
            "local_only_total_bytes": local_only_bytes,
            "anomalies_count": len(anomalies),
            "anomalies_by_type": anomalies_by_type,
            "read_only": True,
            "migration_executed": False,
        }
    finally:
        _INVENTORY_LOCK.release()
