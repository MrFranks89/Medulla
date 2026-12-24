"""Servizio autorevole 'I tuoi materiali': elenco unificato documenti, estrazioni, bozze e corsi (A2)."""
from __future__ import annotations

from typing import Any

from ..storage import Store
from ..storage_index import elenca_oggetti_utente


def elenca_materiali_utente(store: Store) -> list[dict[str, Any]]:
    """Restituisce tutti i materiali dell'account con stato reale, date e azioni possibili."""
    doc_ids = store.list_resources("document.json")
    ext_ids = store.list_resources("extraction.json")
    draft_ids = store.list_resources("draft.json")
    course_ids = store.list_resources("course.json")

    meta_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    if store._index_enabled():
        for row in elenca_oggetti_utente(store.base_root, user_id=store.user_id):
            meta_by_key[(row["resource_id"], row["suffix"])] = row

    ext_by_doc: dict[str, dict[str, Any]] = {}
    orphan_exts: list[dict[str, Any]] = []
    for ext_id in ext_ids:
        ext = store.load(ext_id, "extraction.json")
        if not isinstance(ext, dict):
            continue
        doc_id = ext.get("documentId")
        if isinstance(doc_id, str) and doc_id in doc_ids:
            ext_by_doc[doc_id] = ext
        else:
            orphan_exts.append(ext)

    course_by_ext: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for cid in course_ids:
        rec = store.load(cid, "course.json")
        if not isinstance(rec, dict):
            continue
        src_ext = rec.get("extractionId") or cid
        course_by_ext[src_ext] = (cid, "published", rec)
        course_by_ext[cid] = (cid, "published", rec)

    for did in draft_ids:
        if did in course_by_ext:
            continue
        rec = store.load(did, "draft.json")
        if not isinstance(rec, dict):
            continue
        src_ext = rec.get("extractionId") or did
        course_by_ext.setdefault(src_ext, (did, "draft", rec))
        course_by_ext.setdefault(did, (did, "draft", rec))

    materiali: list[dict[str, Any]] = []
    for doc_id in doc_ids:
        doc = store.load(doc_id, "document.json")
        if not isinstance(doc, dict):
            continue
        ext = ext_by_doc.get(doc_id)
        ext_id = ext.get("id") if isinstance(ext, dict) else None
        course_info = course_by_ext.get(ext_id) if ext_id else None

        if course_info:
            course_id, status, _ = course_info
        elif ext_id:
            course_id, status = None, "extracted"
        else:
            course_id, status = None, "uploaded"

        meta = meta_by_key.get((doc_id, "document.json"))
        created_at = meta["creato_il"] if meta else None
        updated_at = meta["aggiornato_il"] if meta else None
        if ext_id and (ext_meta := meta_by_key.get((ext_id, "extraction.json"))):
            updated_at = ext_meta["aggiornato_il"] or updated_at

        materiali.append({
            "documentId": doc_id,
            "extractionId": ext_id,
            "courseId": course_id,
            "name": doc.get("name") or "Documento",
            "kind": doc.get("kind") or "pdf",
            "pageCount": doc.get("pageCount"),
            "status": status,
            "createdAt": created_at,
            "updatedAt": updated_at,
            "canDelete": status != "published",
            "canReopen": True,
        })

    for ext in orphan_exts:
        ext_id = ext.get("id")
        if not ext_id:
            continue
        course_info = course_by_ext.get(ext_id)
        course_id, status = (course_info[0], course_info[1]) if course_info else (None, "extracted")
        meta = meta_by_key.get((ext_id, "extraction.json"))
        materiali.append({
            "documentId": ext.get("documentId"),
            "extractionId": ext_id,
            "courseId": course_id,
            "name": "Estrazione salvata",
            "kind": "extraction",
            "pageCount": ext.get("pageCount"),
            "status": status,
            "createdAt": meta["creato_il"] if meta else None,
            "updatedAt": meta["aggiornato_il"] if meta else None,
            "canDelete": status != "published",
            "canReopen": True,
        })

    return materiali


MAX_PAGE_LIMIT = 50


def elenca_materiali_paginati(
    store: Store,
    *,
    q: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """M8: paginazione server-side stabile con ricerca e filtri sui soli materiali dell'utente."""
    eff_limit = max(1, min(int(limit), MAX_PAGE_LIMIT))
    eff_offset = max(0, int(offset))
    tutti = elenca_materiali_utente(store)

    q_norm = (q or "").strip().lower()
    kind_norm = (kind or "").strip().lower()
    status_norm = (status or "").strip().lower()

    filtrati = []
    for item in tutti:
        if q_norm:
            haystack = f"{item.get('name', '')} {item.get('kind', '')}".lower()
            if q_norm not in haystack:
                continue
        if kind_norm and str(item.get("kind", "")).lower() != kind_norm:
            continue
        if status_norm and str(item.get("status", "")).lower() != status_norm:
            continue
        filtrati.append(item)

    # Ordinamento deterministico (data decrescente, poi ID stabile) -> nessun duplicato tra pagine.
    filtrati.sort(
        key=lambda m: (
            str(m.get("updatedAt") or m.get("createdAt") or ""),
            str(m.get("documentId") or m.get("extractionId") or ""),
        ),
        reverse=True,
    )

    total = len(filtrati)
    page_items = filtrati[eff_offset : eff_offset + eff_limit]
    has_more = (eff_offset + len(page_items)) < total
    return {
        "materials": page_items,
        "total": total,
        "limit": eff_limit,
        "offset": eff_offset,
        "hasMore": has_more,
        "nextOffset": (eff_offset + len(page_items)) if has_more else None,
    }
