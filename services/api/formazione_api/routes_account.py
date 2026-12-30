"""Rotte account, materiali, policy e quote mensili (GET/PATCH/DELETE /me, /account/materials, /account/policy)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from .account.auth import utente_corrente, utente_corrente_self_delete
from .account.config import get_supabase_url, is_auth_required
from .account.corsi import CoursesStorageError, elenco_corsi_utente, elimina_corso_utente
from .account.db import resolve_db_path
from .account.materiali import MAX_PAGE_LIMIT, elenca_materiali_paginati
from .account.modelli import PatchMeRichiesta, Utente, UtenteVista
from .account.policy import is_admin_utente, piano_effettivo_utente, policy_per_utente
from .account.quote_mensili import consuma_quiz_piano, ottieni_quota_mensile
from .account.repo_utenti import aggiorna_nome_visualizzato, elimina_utente_completo
from .storage import get_user_store

router = APIRouter(tags=["account"])
public_router = APIRouter(tags=["auth"])
self_delete_router = APIRouter(tags=["account"])


class QuizUsageRequest(BaseModel):
    quantita: int = Field(default=1, ge=1, le=50)


def _conta_corsi_reali(root: Path) -> int:
    try:
        return len(list(root.glob("*.extraction.json")))
    except Exception:
        return 0


@public_router.get("/auth/config")
def get_auth_config() -> dict[str, str | bool | None]:
    """Endpoint pubblico che espone la configurazione client e le capability minime."""
    from .ocr_automatico import ocr_capabilities

    auth_on = is_auth_required()
    caps = ocr_capabilities()
    return {
        "auth_required": auth_on,
        "supabase_url": get_supabase_url() if auth_on else None,
        "ocrAvailable": caps["ocrAvailable"],
        "ocrAutoDefault": caps["ocrAutoDefault"],
    }


@router.get("/account/me", response_model=UtenteVista)
@router.get("/me", response_model=UtenteVista)
def get_me(request: Request, utente: Utente = Depends(utente_corrente)) -> UtenteVista:
    """Restituisce la vista autorevole dell'utente corrente, ruolo admin, policy e quota mensile."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    pol = policy_per_utente(utente)
    admin = is_admin_utente(utente)
    piano = piano_effettivo_utente(utente)

    if not is_auth_required():
        corsi_usati = _conta_corsi_reali(store.root) if store else 0
        return UtenteVista(
            user_id="local",
            email=None,
            nome_visualizzato="Utente Locale",
            piano_effettivo=piano,
            is_admin=admin,
            limite_base=None,
            corsi_extra_referral=0,
            limite_effettivo=None,
            corsi_usati=corsi_usati,
            auth_required=False,
            permessi=pol.permessi.model_dump(),
            quota_mensile=None,
        )

    db_path = resolve_db_path(base_dir)
    quota = ottieni_quota_mensile(db_path, utente)

    return UtenteVista(
        user_id=utente.user_id,
        email=utente.email,
        nome_visualizzato=utente.nome_visualizzato,
        piano_effettivo=piano,
        is_admin=admin,
        limite_base=quota.limite_mensile_base,
        corsi_extra_referral=quota.corsi_extra_referral,
        limite_effettivo=quota.limite_mensile_effettivo,
        corsi_usati=quota.corsi_usati_mese,
        auth_required=True,
        permessi=pol.permessi.model_dump(),
        quota_mensile=quota.model_dump(),
    )


@router.get("/account/policy")
def get_account_policy(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Policy centralizzata del piano e stato quota mensile per sincronizzazione frontend/server."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    pol = policy_per_utente(utente)
    quota = ottieni_quota_mensile(base_dir, utente) if is_auth_required() else None
    return {
        "policy": pol.model_dump(),
        "quota": quota.model_dump() if quota else None,
    }


@router.post("/account/quiz-usage")
def post_quiz_usage(
    body: QuizUsageRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Applica lato server il limite quiz mensile configurato per il piano Base (C1/C4)."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    return consuma_quiz_piano(base_dir, utente, quantita=body.quantita)


@router.get("/account/materials")
def get_account_materials(
    request: Request,
    utente: Utente = Depends(utente_corrente),
    q: str | None = Query(default=None, max_length=120),
    kind: str | None = Query(default=None, max_length=32),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    limit: int = Query(default=20, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Restituisce 'I tuoi materiali' con paginazione server-side stabile, ricerca e filtri (M8)."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    user_store = get_user_store(request, utente) if store is not None else None
    if user_store is not None:
        page = elenca_materiali_paginati(
            user_store,
            q=q,
            kind=kind,
            status=status_filter,
            limit=limit,
            offset=offset,
        )
    else:
        page = {"materials": [], "total": 0, "limit": limit, "offset": offset, "hasMore": False, "nextOffset": None}
    quota = ottieni_quota_mensile(base_dir, utente).model_dump() if is_auth_required() else None
    return {**page, "quota": quota}


@router.patch("/me")
def patch_me(
    richiesta: PatchMeRichiesta,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, str | None]:
    """Aggiorna il nome visualizzato dell'utente corrente (richiede auth)."""
    if not is_auth_required():
        raise HTTPException(
            status_code=409,
            detail={
                "code": "AUTH_REQUIRED_FOR_FEATURE",
                "message": "Operazione non disponibile in modalità locale senza autenticazione.",
            },
        )

    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    db_path = resolve_db_path(base_dir)

    utente_aggiornato = aggiorna_nome_visualizzato(
        db_path,
        user_id=utente.user_id,
        nome=richiesta.nome_visualizzato,
    )
    return {"nome_visualizzato": utente_aggiornato.nome_visualizzato}


@router.get("/account/courses")
def get_account_courses(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, list[dict]]:
    """Restituisce l'elenco dei corsi salvati per l'account con lo stato e le rigenerazioni."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    db_path = resolve_db_path(base_dir)
    user_id = utente.user_id if is_auth_required() else "local"
    user_store = get_user_store(request, utente) if store is not None else None
    try:
        return {"courses": elenco_corsi_utente(db_path, user_id, store=user_store)}
    except CoursesStorageError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc


@router.delete("/account/courses/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account_course(
    extraction_id: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> Response:
    """Elimina un corso dall'account dell'utente corrente e rimuove i relativi file."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    db_path = resolve_db_path(base_dir)
    user_id = utente.user_id if is_auth_required() else "local"
    user_store = get_user_store(request, utente) if store is not None else None
    try:
        eliminato = elimina_corso_utente(db_path, user_id, extraction_id, store=user_store)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail={"code": "DB_ERROR", "message": "Errore interno durante l'eliminazione del corso."},
        )
    if not eliminato:
        raise HTTPException(status_code=404, detail={"code": "COURSE_NOT_FOUND", "message": "Corso non trovato."})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@self_delete_router.delete("/account/me", status_code=status.HTTP_204_NO_CONTENT)
@self_delete_router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    request: Request,
    utente: Utente = Depends(utente_corrente_self_delete),
) -> Response:
    """Elimina completamente l'account corrente (Storage + Supabase Auth + DB, riprendibile su errore)."""
    if not is_auth_required() or utente.user_id == "local":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "AUTH_REQUIRED_FOR_FEATURE",
                "message": "Operazione non disponibile in modalità locale senza autenticazione.",
            },
        )

    from .account.admin_user_ops import AdminActionError
    from .account.user_self_delete import elimina_utente_self

    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None
    auth_client = getattr(request.app.state, "supabase_auth_admin", None)
    try:
        elimina_utente_self(
            base_dir,
            utente=utente,
            store=store,
            auth_admin_client=auth_client,
        )
    except AdminActionError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
