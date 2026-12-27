"""Consultazione amministrativa read-only di utenti, attività, storico e documenti."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import mimetypes
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from .admin_tombstones import dettaglio_tombstone, elenca_tombstone_completati
from .admin_user_delete import elimina_utente_admin
from .admin_user_ops import (
    AdminActionError,
    aggiorna_ruolo_admin,
    cambia_piano_admin,
    mappa_ruoli_admin_attivi,
    risolvi_info_admin,
)
from .auth import utente_corrente
from .db import DB_OPERATIONAL_ERRORS, open_db, resolve_db_path
from .materiali import elenca_materiali_utente
from .modelli import Utente
from .policy import richiedi_admin

router = APIRouter(prefix="/admin", tags=["admin-dashboard"])


def _base_root(request: Request):
    return request.app.state.store.base_root


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _conteggi_storage(conn: Any) -> dict[str, dict[str, int]]:
    righe = _rows(
        conn,
        """
        SELECT user_id, suffix, COUNT(DISTINCT resource_id) AS quantita
        FROM storage_oggetti
        WHERE suffix IN ('document.json', 'course.json', 'gamification.json')
        GROUP BY user_id, suffix
        """,
    )
    risultato: dict[str, dict[str, int]] = {}
    for r in righe:
        valori = risultato.setdefault(
            str(r["user_id"]),
            {"documents_count": 0, "courses_count": 0, "gamification_count": 0},
        )
        chiave = {
            "document.json": "documents_count",
            "course.json": "courses_count",
            "gamification.json": "gamification_count",
        }[str(r["suffix"])]
        valori[chiave] = int(r["quantita"] or 0)
    return risultato


def _conteggi_duelli(conn: Any) -> dict[str, int]:
    righe = _rows(
        conn,
        """
        SELECT user_id, COUNT(DISTINCT duello_id) AS quantita
        FROM (
            SELECT creatore_id AS user_id, duello_id FROM duelli
            UNION ALL
            SELECT avversario_id AS user_id, duello_id FROM duelli WHERE avversario_id IS NOT NULL
        ) partecipazioni
        GROUP BY user_id
        """,
    )
    return {str(r["user_id"]): int(r["quantita"] or 0) for r in righe}


def _sintesi_utente(
    row: dict[str, Any],
    storage_counts: dict[str, dict[str, int]],
    duel_counts: dict[str, int],
    cutoff_iso: str,
    ruoli_attivi: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    uid = str(row["user_id"])
    counts = storage_counts.get(uid, {})
    games = duel_counts.get(uid, 0) + int(counts.get("gamification_count", 0))
    admin_info = risolvi_info_admin(uid, row.get("email"), ruoli_attivi)
    attivo = bool(row.get("ultimo_accesso_il") and str(row["ultimo_accesso_il"]) >= cutoff_iso)
    return {
        "user_id": uid,
        "email": row.get("email"),
        "nome_visualizzato": row.get("nome_visualizzato"),
        "piano": row.get("piano") or "base",
        "account_status": "active" if attivo else "inactive",
        **admin_info,
        "registrato_il": row.get("creato_il"),
        "eliminato_il": None,
        "ultimo_accesso_il": row.get("ultimo_accesso_il"),
        "attivo_30_giorni": attivo,
        "documents_count": int(counts.get("documents_count", 0)),
        "courses_count": int(counts.get("courses_count", 0)),
        "duels_count": duel_counts.get(uid, 0),
        "gamification_count": int(counts.get("gamification_count", 0)),
        "gaming_count": games,
    }


@router.get("/dashboard")
def admin_dashboard(
    request: Request,
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Statistiche generali ed elenco utenti; ogni dato è protetto da ruolo admin server-side."""
    richiedi_admin(utente)
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    cutoff_iso = cutoff.isoformat()
    conn = open_db(resolve_db_path(_base_root(request)))
    try:
        storage_counts = _conteggi_storage(conn)
        duel_counts = _conteggi_duelli(conn)
        ruoli_attivi = mappa_ruoli_admin_attivi(conn)
        rows = _rows(conn, "SELECT * FROM utenti ORDER BY creato_il DESC")
        attivi_e_inattivi = [
            _sintesi_utente(r, storage_counts, duel_counts, cutoff_iso, ruoli_attivi) for r in rows
        ]
        existing_ids = {u["user_id"] for u in attivi_e_inattivi}
        cancellati = elenca_tombstone_completati(conn, existing_ids, storage_counts, duel_counts)
        tutti = attivi_e_inattivi + cancellati
        query = (q or "").strip().lower()
        filtrati = [
            u for u in tutti
            if not query or query in f"{u.get('email') or ''} {u.get('nome_visualizzato') or ''} {u['user_id']}".lower()
        ]
        stats = {
            "users_total": len(tutti),
            "users_deleted_count": len(cancellati),
            "users_total_definition": "Include account attivi, non attivi e account eliminati (tombstone completati)",
            "active_users_30d": sum(1 for u in tutti if u["account_status"] == "active"),
            "courses_generated": sum(u["courses_count"] for u in tutti),
            "gaming_developed": sum(u["gaming_count"] for u in tutti),
            "documents_uploaded": sum(u["documents_count"] for u in tutti),
            "duels_total": sum(duel_counts.values()),
            "active_definition": "Ultimo accesso negli ultimi 30 giorni (esclusi account cancellati)",
            "gaming_definition": "Duelli a cui l'utente ha partecipato + risorse gamification sviluppate",
        }
        return {
            "stats": stats,
            "users": filtrati[offset : offset + limit],
            "total": len(filtrati),
            "limit": limit,
            "offset": offset,
            "hasMore": offset + limit < len(filtrati),
        }
    finally:
        conn.close()


@router.get("/users/{user_id}")
def admin_user_history(
    user_id: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Storiografico completo in sola lettura: account, piani, inviti, gaming, documenti e corsi."""
    richiedi_admin(utente)
    base_root = _base_root(request)
    conn = open_db(resolve_db_path(base_root))
    try:
        row = conn.execute("SELECT * FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
        storage_counts = _conteggi_storage(conn)
        duel_counts = _conteggi_duelli(conn)
        if not row:
            tomb = dettaglio_tombstone(conn, user_id, storage_counts, duel_counts)
            if tomb is not None:
                return tomb
            raise HTTPException(404, detail={"code": "USER_NOT_FOUND", "message": "Utente non trovato."})
        ruoli_attivi = mappa_ruoli_admin_attivi(conn)
        cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        summary = _sintesi_utente(dict(row), storage_counts, duel_counts, cutoff_iso, ruoli_attivi)
        try:
            job_row = conn.execute("SELECT * FROM eliminazioni_account_job WHERE user_id = ?", (user_id,)).fetchone()
            deletion_job = dict(job_row) if job_row else None
        except DB_OPERATIONAL_ERRORS:
            deletion_job = None
        all_users = {
            str(r["user_id"]): r
            for r in _rows(conn, "SELECT user_id, email, nome_visualizzato FROM utenti")
        }
        invites_sent = _rows(
            conn,
            "SELECT * FROM referral_accrediti WHERE invitante_user_id = ? ORDER BY creato_il DESC",
            (user_id,),
        )
        invites_received = _rows(
            conn,
            "SELECT * FROM referral_accrediti WHERE invitato_user_id = ? ORDER BY creato_il DESC",
            (user_id,),
        )
        for item in invites_sent:
            other = all_users.get(str(item["invitato_user_id"]), {})
            item["invitato_email"] = other.get("email")
            item["invitato_nome"] = other.get("nome_visualizzato")
        for item in invites_received:
            other = all_users.get(str(item["invitante_user_id"]), {})
            item["invitante_email"] = other.get("email")
            item["invitante_nome"] = other.get("nome_visualizzato")
        duels = _rows(
            conn,
            """
            SELECT * FROM duelli
            WHERE creatore_id = ? OR avversario_id = ?
            ORDER BY creato_il DESC
            """,
            (user_id, user_id),
        )
        plan_history = _rows(
            conn,
            "SELECT * FROM audit_cambi_piano WHERE user_id = ? ORDER BY creato_il ASC, id ASC",
            (user_id,),
        )
        transactions = _rows(
            conn,
            "SELECT * FROM transazioni_acquisto WHERE user_id = ? ORDER BY creato_il DESC",
            (user_id,),
        )
        accesses = _rows(
            conn,
            "SELECT visto_il, device_hash, ip_hash FROM accessi_recenti WHERE user_id = ? ORDER BY visto_il DESC LIMIT 100",
            (user_id,),
        )
        registrations = [{"tipo": "registrazione", "data": row["creato_il"]}]
        registrations.extend({"tipo": "accesso", **r} for r in accesses)
        try:
            admin_audit = _rows(
                conn,
                "SELECT * FROM audit_admin WHERE target_user_id = ? ORDER BY creato_il DESC, id DESC LIMIT 100",
                (user_id,),
            )
        except DB_OPERATIONAL_ERRORS:
            admin_audit = []
    finally:
        conn.close()

    user_store = request.app.state.store.per_utente(user_id)
    documents = []
    for item in elenca_materiali_utente(user_store):
        doc_id = item.get("documentId")
        if not doc_id:
            continue
        documents.append({
            **item,
            "canViewSource": user_store.exists(str(doc_id), "source"),
            "sourceUrl": f"/admin/users/{user_id}/documents/{doc_id}/source",
        })
    gamification = []
    for resource_id in user_store.list_resources("gamification.json"):
        data = user_store.load(resource_id, "gamification.json") or {}
        gamification.append({
            "resource_id": resource_id,
            "xp": data.get("xp"),
            "livello": data.get("livello"),
        })
    return {
        "user": summary,
        "is_deleted_tombstone": False,
        "deletion_job": deletion_job,
        "registrations": registrations,
        "plan_history": plan_history,
        "admin_audit": admin_audit,
        "transactions": transactions,
        "invites_sent": invites_sent,
        "invites_received": invites_received,
        "duels": duels,
        "gamification": gamification,
        "documents": documents,
    }


class AdminPlanChangeRequest(BaseModel):
    piano: str = Field(min_length=3, max_length=16)


class AdminRoleUpdateRequest(BaseModel):
    is_admin: bool


class AdminDeleteUserRequest(BaseModel):
    confirm_email: str = Field(min_length=3, max_length=254)


@router.patch("/users/{user_id}/plan")
def patch_admin_user_plan(
    user_id: str,
    body: AdminPlanChangeRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Cambio piano manuale controllato (upgrade/downgrade) con audit transazionale."""
    richiedi_admin(utente)
    try:
        return cambia_piano_admin(_base_root(request), target_user_id=user_id, nuovo_piano=body.piano, attore=utente)
    except AdminActionError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.patch("/users/{user_id}/admin-role")
def patch_admin_user_role(
    user_id: str,
    body: AdminRoleUpdateRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Promozione o revoca ruolo amministratore con protezioni anti-lockout."""
    richiedi_admin(utente)
    try:
        return aggiorna_ruolo_admin(_base_root(request), target_user_id=user_id, grant=body.is_admin, attore=utente)
    except AdminActionError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.delete("/users/{user_id}")
def delete_admin_user(
    user_id: str,
    request: Request,
    body: AdminDeleteUserRequest = Body(...),
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Eliminazione completa e riprendibile dell'account (Supabase Auth + Storage + DB + Audit)."""
    richiedi_admin(utente)
    auth_client = getattr(request.app.state, "supabase_auth_admin", None)
    try:
        return elimina_utente_admin(
            _base_root(request),
            target_user_id=user_id,
            confirm_email=body.confirm_email,
            attore=utente,
            store=request.app.state.store,
            auth_admin_client=auth_client,
        )
    except AdminActionError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.get("/users/{user_id}/documents/{document_id}/source")
def admin_user_document_source(
    user_id: str,
    document_id: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> Response:
    """Restituisce il sorgente originale solo all'amministratore, senza modificare ownership o storage."""
    richiedi_admin(utente)
    conn = open_db(resolve_db_path(_base_root(request)))
    try:
        exists_user = conn.execute("SELECT 1 FROM utenti WHERE user_id = ?", (user_id,)).fetchone()
    finally:
        conn.close()
    if not exists_user:
        raise HTTPException(404, detail={"code": "USER_NOT_FOUND", "message": "Utente non trovato."})
    try:
        user_store = request.app.state.store.per_utente(user_id)
    except ValueError:
        raise HTTPException(404, detail={"code": "USER_NOT_FOUND", "message": "Utente non trovato."}) from None
    document = user_store.load(document_id, "document.json")
    if not isinstance(document, dict):
        raise HTTPException(404, detail={"code": "DOCUMENT_NOT_FOUND", "message": "Documento non trovato."})
    try:
        content = user_store.read_bytes(document_id, "source")
    except FileNotFoundError:
        raise HTTPException(404, detail={"code": "SOURCE_NOT_FOUND", "message": "File sorgente non trovato."}) from None
    name = PurePosixPath(str(document.get("name") or "documento").replace("\\", "/")).name
    kind = str(document.get("kind") or "")
    guessed_mime, _ = mimetypes.guess_type(name)
    if kind == "pdf":
        media_type = "application/pdf"
    elif kind == "text":
        media_type = "text/plain; charset=utf-8"
    elif kind == "image":
        media_type = guessed_mime if (guessed_mime and guessed_mime.startswith("image/")) else "image/jpeg"
    elif kind == "audio":
        media_type = guessed_mime if (guessed_mime and guessed_mime.startswith("audio/")) else "application/octet-stream"
    else:
        media_type = "application/octet-stream"
    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in {'"', '\\'} else "_" for c in name)
    return Response(
        content,
        media_type=media_type,
        headers={
            "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
