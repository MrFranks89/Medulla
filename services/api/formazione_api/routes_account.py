"""Rotte per la gestione dell'account utente (GET /me, PATCH /me, GET /auth/config)."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from .account.auth import utente_corrente
from .account.config import (
    get_default_piano,
    get_limite_corsi_default,
    get_supabase_url,
    is_auth_required,
)
from .account.corsi import elenco_corsi_utente, elimina_corso_utente
from .account.db import resolve_db_path
from .account.modelli import PatchMeRichiesta, Utente, UtenteVista
from .account.repo_utenti import aggiorna_nome_visualizzato, conta_corsi_utente, elimina_utente_completo
from .storage import get_user_store

router = APIRouter(tags=["account"])
public_router = APIRouter(tags=["auth"])


def _conta_corsi_reali(root: Path) -> int:
    """Conta le estrazioni reali presenti sul file system locale."""
    try:
        return len(list(root.glob("*.extracted.json")))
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
    """Restituisce la vista dell'utente corrente e i limiti applicati."""
    store = getattr(request.app.state, "store", None)
    base_dir = store.base_root if store else None

    if not is_auth_required():
        corsi_usati = _conta_corsi_reali(store.root) if store else 0
        return UtenteVista(
            user_id="local",
            email=None,
            nome_visualizzato="Utente Locale",
            piano_effettivo=get_default_piano(),
            limite_base=None,
            corsi_extra_referral=0,
            limite_effettivo=None,
            corsi_usati=corsi_usati,
            auth_required=False,
        )

    db_path = resolve_db_path(base_dir)
    corsi_usati = conta_corsi_utente(db_path, utente.user_id)
    piano_effettivo = utente.piano or get_default_piano()

    if utente.limite_corsi is not None:
        limite_base = utente.limite_corsi
    elif piano_effettivo == "pro":
        limite_base = None
    else:
        limite_base = get_limite_corsi_default()

    limite_effettivo = None if limite_base is None else (limite_base + utente.corsi_extra_referral)

    return UtenteVista(
        user_id=utente.user_id,
        email=utente.email,
        nome_visualizzato=utente.nome_visualizzato,
        piano_effettivo=piano_effettivo,
        limite_base=limite_base,
        corsi_extra_referral=utente.corsi_extra_referral,
        limite_effettivo=limite_effettivo,
        corsi_usati=corsi_usati,
        auth_required=True,
    )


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
    if is_auth_required() and utente and utente.user_id != "local" and store is not None:
        store = store.per_utente(utente.user_id)
    return {"courses": elenco_corsi_utente(db_path, user_id, store=store)}


@router.delete("/account/courses/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account_course(
    extraction_id: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> Response:
    """Elimina un corso dall'account dell'utente corrente e rimuove i relativi file su disco."""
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


@router.delete("/account/me", status_code=status.HTTP_204_NO_CONTENT)
@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> Response:
    """Elimina completamente l'account dell'utente corrente e cancella i suoi file su disco."""
    if not is_auth_required() or utente.user_id == "local":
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

    # 1. Eliminazione dati da SQLite e inserimento in utenti_eliminati
    elimina_utente_completo(db_path, utente.user_id)

    # 2. Rimozione fisica della cartella dati utente su disco
    user_store = get_user_store(request, utente)
    if user_store and user_store.root.exists():
        # Salvaguardia: non cancellare mai base_root
        if store and user_store.root != store.base_root:
            shutil.rmtree(user_store.root, ignore_errors=True)

    # 3. Credenziali sul servizio di autenticazione esterno: non cancellabili
    #    con la sola chiave client. Si registra una richiesta per l'amministratore.
    logging.getLogger(__name__).warning(
        "Richiesta eliminazione credenziali auth per utente %s: "
        "rimozione da completare dall'amministratore sul servizio di autenticazione.",
        utente.user_id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)

