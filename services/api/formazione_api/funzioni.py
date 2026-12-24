"""Catalogo delle funzioni didattiche allineato alla policy centralizzata Base / Pro / Ultra (C1, C4)."""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .account.policy import is_admin_utente, normalizza_piano, policy_piano

router = APIRouter()

CATALOGO_FUNZIONI: dict[str, dict[str, str]] = {
    'mappa_concettuale': {'livello': 'pro', 'descrizione': 'Mappa concettuale e quiz mirati per ramo'},
    'gamification': {'livello': 'ultra', 'descrizione': 'Ripasso dinamico, XP, streak, flashcard'},
    'giochi_singoli': {'livello': 'ultra', 'descrizione': 'Ripasso dinamico e sfida a tempo'},
    'coach_orale': {'livello': 'ultra', 'descrizione': 'Ripetizione a voce con valutazione AI'},
    'gioco_gruppo_sfida': {'livello': 'pro', 'descrizione': 'Duelli e sfide'},
}

_MAPPA_PERMESSO = {
    'mappa_concettuale': 'mappa_concettuale',
    'gamification': 'ripasso_dinamico_sfida',
    'giochi_singoli': 'ripasso_dinamico_sfida',
    'coach_orale': 'ripetizione_voce',
    'gioco_gruppo_sfida': 'duelli_creazione',
}


def piano_corrente() -> Literal['base', 'pro', 'ultra']:
    """Legge il piano attivo da ambiente (default 'base', fallback sicuro a 'base')."""
    return normalizza_piano(os.getenv('PIANO_FUNZIONI', 'base'))


def funzione_abilitata(chiave: str, piano: str, *, is_admin: bool = False) -> bool:
    """Verifica se una funzione del catalogo è abilitata secondo la policy centralizzata."""
    if chiave not in CATALOGO_FUNZIONI:
        return False
    pol = policy_piano(piano, is_admin=is_admin)
    attr = _MAPPA_PERMESSO.get(chiave)
    return bool(getattr(pol.permessi, attr, False)) if attr else False


def funzione_attiva(chiave: str, piano: str | None = None, *, is_admin: bool = False) -> bool:
    """Verifica se una determinata funzione del catalogo è abilitata per il piano attuale o specificato."""
    if piano is None:
        piano = piano_corrente()
    return funzione_abilitata(chiave, piano, is_admin=is_admin)


def richiedi_funzione(chiave: str, utente: object = None) -> None:
    """Guardia HTTP che solleva 403 FEATURE_NOT_ENABLED se la funzione non è attiva per l'utente o piano."""
    admin = is_admin_utente(utente) if utente is not None else False
    piano = getattr(utente, 'piano', None) or piano_corrente()
    if not funzione_abilitata(chiave, piano, is_admin=admin):
        livello = CATALOGO_FUNZIONI.get(chiave, {}).get('livello', 'pro').capitalize()
        raise HTTPException(
            status_code=403,
            detail={'code': 'FEATURE_NOT_ENABLED', 'message': f"La funzione '{chiave}' richiede il piano {livello}."},
        )


def guardia_funzione(chiave: str):
    """Dependency factory per FastAPI che applica richiedi_funzione leggendo l'utente dalla richiesta."""
    def _dipendenza(request: Request) -> None:
        utente = getattr(request.state, 'utente', None)
        richiedi_funzione(chiave, utente=utente)

    return _dipendenza


class FunzioneVoce(BaseModel):
    chiave: str
    livello: str
    descrizione: str
    attiva: bool


class CatalogoFunzioniResponse(BaseModel):
    piano: str
    funzioni: list[FunzioneVoce]


@router.get('/funzioni', response_model=CatalogoFunzioniResponse)
def get_funzioni(request: Request) -> CatalogoFunzioniResponse:
    """Restituisce il catalogo delle funzioni e lo stato di attivazione per l'utente corrente."""
    utente = getattr(request.state, 'utente', None)
    admin = is_admin_utente(utente) if utente is not None else False
    piano = getattr(utente, 'piano', None) or piano_corrente()
    voci: list[FunzioneVoce] = []
    for k, v in CATALOGO_FUNZIONI.items():
        voci.append(
            FunzioneVoce(
                chiave=k,
                livello=v['livello'],
                descrizione=v['descrizione'],
                attiva=funzione_attiva(k, piano=piano, is_admin=admin),
            )
        )
    return CatalogoFunzioniResponse(piano=normalizza_piano(piano), funzioni=voci)
