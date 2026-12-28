"""Diagnosi read-only e proposta dry-run per corsi/storage di un singolo account (solo admin)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..storage_legacy_migration import build_legacy_inventory
from .auth import utente_corrente
from .corsi import CoursesStorageError, elenco_corsi_utente
from .db import open_db, resolve_db_path
from .modelli import Utente
from .policy import richiedi_admin

router = APIRouter(prefix="/admin", tags=["admin-courses-diagnostics"])


def diagnosi_corsi_account(
    *,
    base_root: Path,
    user_id: str,
    user_store: Any,
) -> dict[str, Any]:
    """Raccoglie diagnosi read-only per un singolo account e proposta dry-run senza mutazioni."""
    db_path = resolve_db_path(base_root)
    conn = open_db(db_path)
    try:
        u_row = conn.execute("SELECT user_id, email FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
        if not u_row:
            raise HTTPException(404, detail={"code": "USER_NOT_FOUND", "message": "Utente non trovato."})

        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT extraction_id, stato, tipo, creato_il, aggiornato_il
                FROM corsi_utente
                WHERE user_id = ?
                ORDER BY aggiornato_il DESC
                """,
                (user_id,),
            ).fetchall()
        ]
    finally:
        conn.close()

    by_type = {
        "corso": [r for r in rows if r.get("tipo") == "corso"],
        "estrazione": [r for r in rows if r.get("tipo") == "estrazione"],
    }
    indexed_ids = {str(r["extraction_id"]) for r in rows}

    api_status = "ok"
    api_error_code: str | None = None
    api_courses: list[dict[str, Any]] = []
    try:
        api_courses = elenco_corsi_utente(db_path, user_id, store=user_store)
    except CoursesStorageError as exc:
        api_status = "error"
        api_error_code = exc.code

    storage_items: list[dict[str, Any]] = []
    seen_storage_ids: set[str] = set()
    for suffix in ("course.json", "draft.json"):
        for rid in user_store.list_resources(suffix):
            seen_storage_ids.add(rid)

    unindexed_in_storage: list[dict[str, Any]] = []
    for rid in sorted(seen_storage_ids):
        has_course = user_store.exists(rid, "course.json")
        has_draft = user_store.exists(rid, "draft.json")
        readable = False
        try:
            loaded = user_store.load(rid, "course.json") if has_course else user_store.load(rid, "draft.json")
            readable = isinstance(loaded, dict)
        except Exception:
            readable = False
        item = {
            "resourceId": rid,
            "hasCourseJson": has_course,
            "hasDraftJson": has_draft,
            "readable": readable,
            "indexed": rid in indexed_ids,
        }
        storage_items.append(item)
        if rid not in indexed_ids:
            unindexed_in_storage.append(
                {
                    "resourceId": rid,
                    "ownerUserId": user_id,
                    "ownershipProof": f"storage_user_scope:{user_id}",
                    "suggestedTipo": "corso",
                    "suggestedStato": "attivo",
                    "readable": readable,
                }
            )

    legacy = build_legacy_inventory(base_root, db_target=base_root)
    return {
        "userId": user_id,
        "readOnly": True,
        "coursesApi": {
            "status": api_status,
            "errorCode": api_error_code,
            "count": len(api_courses),
            "degradedCount": sum(1 for c in api_courses if c.get("metadataStatus") != "ok"),
        },
        "corsiUtenteRows": {
            "total": len(rows),
            "corsi": by_type["corso"],
            "estrazioni": by_type["estrazione"],
        },
        "storageCourses": storage_items,
        "unindexedInStorage": [u["resourceId"] for u in unindexed_in_storage],
        "legacyInventorySummary": {
            "counts": legacy.get("counts") or {},
            "note": "Conteggi aggregati globali read-only: nessun file legacy viene spostato o attribuito.",
        },
        "dryRunReconciliationProposal": {
            "dryRun": True,
            "applied": False,
            "candidates": unindexed_in_storage,
        },
    }


@router.get("/users/{user_id}/courses-diagnostics")
def get_admin_user_courses_diagnostics(
    user_id: str,
    request: Request,
    response: Response,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Diagnosi read-only corsi/storage di un singolo utente (solo admin, zero mutazioni)."""
    richiedi_admin(utente)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    store = request.app.state.store
    user_store = store.per_utente(user_id)
    return diagnosi_corsi_account(base_root=Path(store.base_root), user_id=user_id, user_store=user_store)
