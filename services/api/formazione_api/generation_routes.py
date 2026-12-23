"""HTTP boundary for generation; provider is configured on the server only."""
import logging
import uuid
from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from .account.corsi import consuma_rigenerazione, puo_rigenerare, salva_corso_utente
from .account.spesa_scope import scope_spesa
from .esclusione_pagine import EsclusioneNonValida, applica_esclusione, non_lette_rimaste, registra_esclusione

from .generation import GenerationError, config_status
from .generation.soglia import errore_soglia_minima
from .generation.cancellazione import chiave as chiave_annullamento, chiedi, chiesto, pulisci
from .generation.chunks import plan_chunks
from .generation.concept_provider import extract_concept_tree
from .pagine_non_lette import messaggio_blocco
from .ripresa_generazione import cancella as cancella_ripresa
from .routes import read_record
from .storage import get_user_store
from .spesa_generazione import (
    SpesaRifiuto,
    configurazione_spesa,
    fornitore_e_modello,
    genera_con_tetto,
    genera_mappa_con_tetto,
    preventivo_pubblico,
)
from .spesa_mappa import calcola_impronta_mappa

router = APIRouter()
account_logger = logging.getLogger("formazione_api.account")


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(default='Corso dal documento', min_length=1, max_length=200)
    acknowledgeWarnings: StrictBool = False
    # Pagine escluse su richiesta dell'utente (esclusione_pagine.py): validate nella rotta per
    # rispondere 422 con un messaggio leggibile.
    excludePages: list[StrictInt] = Field(default_factory=list, max_length=10000)
    # Ricominciare da capo scartando i blocchi salvati da una generazione interrotta
    # (ripresa_generazione.py); predefinito: si riprende dal primo blocco mancante.
    restart: StrictBool = False
    # Numero di domande per ogni verifica di controllo del modulo (1..3, default 2)
    questionsPerCheck: int = Field(default=2, ge=1, le=3)
    # Modalità verifica pre-generazione: 'auto' (default), 'practice' (controllo), 'gate' (sbarramento)
    examMode: Literal['auto', 'practice', 'gate'] = 'auto'
    # Risposte corrette richieste nel test di controllo (opzionale)
    passingScoreCheck: StrictInt | None = Field(default=None, ge=1, le=10)
    # Risposte corrette richieste nell'esame di sbarramento (None = non impostato)
    passingScoreGate: StrictInt | None = Field(default=None, ge=1, le=20)
    # Tentativi massimi per verifica (None = illimitati)
    maxAttempts: StrictInt | None = Field(default=None, ge=1, le=20)

    @model_validator(mode='after')
    def _valida_soglie(self):
        n = self.questionsPerCheck
        if self.passingScoreCheck is not None:
            if self.passingScoreCheck > n:
                raise ValueError(
                    f'La soglia del test di controllo ({self.passingScoreCheck}) '
                    f'non può superare le domande per verifica ({n}).'
                )
            if err := errore_soglia_minima(self.passingScoreCheck, n):
                raise ValueError(f'Test di controllo: {err}.')
        if self.passingScoreGate is not None:
            if self.passingScoreGate > n:
                raise ValueError(
                    f"La soglia dell'esame di sbarramento ({self.passingScoreGate}) "
                    f'non può superare le domande per verifica ({n}).'
                )
            if err := errore_soglia_minima(self.passingScoreGate, n):
                raise ValueError(f'Esame di sbarramento: {err}.')
        return self


class ConceptTreeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    excludePages: list[StrictInt] = Field(default_factory=list, max_length=10000)


def _generation_http_error(error: GenerationError) -> HTTPException:
    if error.code == 'not_configured':
        status = 503
    elif error.code == 'cancelled':
        status = 409
    elif error.code.startswith('provider_') or error.code in ('invalid_generated_content', 'invented_source', 'invalid_course'):
        status = 502
    else:
        status = 422
    # `cause`: causa strutturata e già oscurata di un errore del fornitore (generation/causa.py);
    # l'app mostra `message` (apps/learner/src/api/errors.ts), che per questi errori la descrive.
    dettaglio = {'code': error.code, 'message': str(error)}
    if error.causa:
        dettaglio['cause'] = error.causa
    # Blocco fallito durante la generazione: quanti blocchi sono salvati per la ripresa e quanti in
    # totale (`savedChunks`, `totalChunks`, ripresa_generazione.Ripresa.stato), per il pannello dell'app.
    if error.ripresa:
        dettaglio.update(error.ripresa)
    return HTTPException(status, dettaglio)


def _escludi(extraction: dict, pagine: list[int]) -> dict:
    try:
        return applica_esclusione(extraction, pagine)
    except EsclusioneNonValida as error:
        raise HTTPException(422, {'code': error.code, 'message': str(error)}) from error


@router.get('/generation/config')
def configuration(request: Request):
    scope = scope_spesa(getattr(request.state, 'utente', None))
    return {**config_status(), 'spending': configurazione_spesa(request.app.state.store, scope=scope)}


@router.get('/extractions/{identifier}/generation-estimate')
def generation_estimate(identifier: str, request: Request, excludePages: list[int] = Query(default=[])):
    """Costo massimo garantito prima di generare: stessa decisione applicata da generate_course,
    sulle stesse pagine (esclusione compresa). `unreadPages`: pagine non lette che bloccano ancora."""
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')
    scope = scope_spesa(getattr(request.state, 'utente', None))
    stima = preventivo_pubblico(_escludi(extraction, excludePages),
                                getattr(request.app.state, 'generation_provider', None), store, excludePages, scope=scope)
    pagine = non_lette_rimaste(extraction, excludePages)
    stima = {**stima, 'unreadPages': pagine, 'excludedPages': sorted(excludePages)}
    if pagine and stima['allowed']:
        # Come generate_course: le pagine non lette rimaste bloccano prima del fornitore.
        stima.update(allowed=False, refusal={'code': 'unread_pages', 'message': messaggio_blocco(pagine)})
    return stima


@router.post('/extractions/{identifier}/generate', status_code=201)
def generate_course(identifier: str, body: GenerationRequest, request: Request):
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')
    if not body.title.strip():
        raise HTTPException(422, {'code': 'invalid_title', 'message': 'Inserire un titolo.'})
    # Vale anche con «Ho verificato»: da una scansione non letta il corso nascerebbe dalle sole
    # intestazioni e la pagina resterebbe esclusa in silenzio. Si esclude solo dichiarandolo: con
    # una nuova selezione che non la contiene, con `excludePages` (esclusione_pagine.py), oppure la
    # si legge con l'OCR (pagine_non_lette.py).
    da_generare = _escludi(extraction, body.excludePages)
    if pagine := non_lette_rimaste(extraction, body.excludePages):
        raise HTTPException(422, {'code': 'unread_pages', 'message': messaggio_blocco(pagine), 'pages': pagine})
    draft_id = store.new_id()
    utente_obj = getattr(request.state, 'utente', None)
    scope = scope_spesa(utente_obj)
    base_dir = getattr(store, 'base_root', None)
    user_id = getattr(utente_obj, 'user_id', None) or 'local'
    # Annullamento cooperativo (generation/cancellazione.py): a inizio corsa nessun residuo.
    key_annullo = chiave_annullamento(user_id, identifier, 'corso')
    pulisci(key_annullo)
    if body.restart:
        from .account.config import is_admin_email

        if not is_admin_email(getattr(utente_obj, 'email', None)):
            ammesso, usate, max_rig = puo_rigenerare(base_dir, user_id, identifier)
            if not ammesso:
                raise HTTPException(403, {
                    'code': 'regeneration_limit_reached',
                    'message': f'Hai esaurito le {max_rig} rigenerazioni disponibili per questo corso.'
                })
    try:
        # Preventivo, limiti del server e registro prima di qualunque chiamata (spesa_generazione.py).
        # Blocchi salvati da una generazione interrotta: riusati se l'impronta coincide (stesse pagine
        # escluse, stesso fornitore e modello...), scartati con `restart` (ripresa_generazione.py).
        result = genera_con_tetto(da_generare, getattr(request.app.state, 'generation_provider', None), store, draft_id,
                                  escluse=body.excludePages, ricomincia=body.restart,
                                  scope=scope,
                                  title=body.title.strip(), acknowledge_warnings=body.acknowledgeWarnings,
                                  questions_per_check=body.questionsPerCheck,
                                  exam_mode=body.examMode,
                                  passing_score_check=body.passingScoreCheck,
                                  passing_score_gate=body.passingScoreGate,
                                  max_attempts=body.maxAttempts,
                                  annullamento=lambda: chiesto(key_annullo))
    except SpesaRifiuto as rifiuto:
        detail = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        raise HTTPException(rifiuto.status, detail) from rifiuto
    except GenerationError as error:
        raise _generation_http_error(error) from error
    result = {'id': draft_id, 'status': 'draft', 'revision': 1, **registra_esclusione(result, body.excludePages)}
    result['status'] = 'draft'
    store.save(draft_id, 'draft.json', result)
    try:
        if body.restart:
            consuma_rigenerazione(base_dir, user_id, identifier)
        piano = getattr(utente_obj, 'piano', None)
        salva_corso_utente(base_dir, user_id, draft_id, piano, tipo='corso')
        salva_corso_utente(base_dir, user_id, identifier, piano, tipo='estrazione')
    except Exception:
        account_logger.exception(
            "generate_course: errore registrazione metadati corso (user_id=%s, draft_id=%s, extraction_id=%s)",
            user_id,
            draft_id,
            identifier,
        )
    # Solo a bozza salvata: se il salvataggio fallisse, i blocchi resterebbero riusabili.
    cancella_ripresa(store.root, identifier)
    return result


@router.post('/extractions/{identifier}/concept-tree', status_code=200)
def concept_tree(identifier: str, request: Request, body: ConceptTreeRequest | None = None):
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')
    exclude_pages = body.excludePages if body is not None else []
    da_generare = _escludi(extraction, exclude_pages)
    provider = getattr(request.app.state, 'concept_provider', None)
    if provider is None:
        gen_provider = getattr(request.app.state, 'generation_provider', None)
        if gen_provider is not None and hasattr(gen_provider, 'concept_tree'):
            provider = gen_provider

    fornitore, modello = fornitore_e_modello(provider)
    if provider is not None:
        fornitore = fornitore or getattr(provider, 'provider_name', None) or 'anthropic'
        modello = modello or getattr(provider, 'model', None) or 'claude-haiku-5-5'

    if fornitore and modello:
        try:
            chunks = plan_chunks(da_generare.get('blocks', []))
            impronta_attesa = calcola_impronta_mappa(fornitore, modello, chunks, escluse=exclude_pages)
            record = store.read(identifier, 'concept-tree.json')
            if record.get('impronta') == impronta_attesa:
                tree = record.get('tree', {})
                return {
                    **tree,
                    'complete': record.get('complete', True),
                    'treeHash': record.get('treeHash', ''),
                    'warnings': record.get('warnings', []),
                }
        except Exception:
            pass

    corsa_id = uuid.uuid4().hex
    utente_obj = getattr(request.state, 'utente', None)
    scope = scope_spesa(utente_obj)
    user_id = getattr(utente_obj, 'user_id', None) or 'local'
    key_annullo = chiave_annullamento(user_id, identifier, 'mappa')
    pulisci(key_annullo)
    try:
        esito = genera_mappa_con_tetto(extraction, provider, store, corsa_id=corsa_id, escluse=exclude_pages, scope=scope,
                                       annullamento=lambda: chiesto(key_annullo))
    except SpesaRifiuto as rifiuto:
        detail = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        raise HTTPException(rifiuto.status, detail) from rifiuto
    except GenerationError as error:
        raise _generation_http_error(error) from error

    tree = esito.get('tree', {})
    return {
        **tree,
        'complete': esito.get('complete', True),
        'treeHash': esito.get('treeHash', ''),
        'warnings': esito.get('warnings', []),
    }


@router.get('/extractions/{identifier}/concept-tree', status_code=200)
def get_concept_tree(identifier: str, request: Request):
    store = get_user_store(request)
    record = read_record(store, identifier, 'concept-tree.json')
    tree = record.get('tree', {})
    return {
        **tree,
        'complete': record.get('complete', True),
        'treeHash': record.get('treeHash', ''),
        'warnings': record.get('warnings', []),
    }


@router.post('/extractions/{identifier}/generation/cancel', status_code=200)
def cancel_generation(identifier: str, request: Request):
    """Pulsante «Interrompi» dell'app: il ciclo a blocchi si ferma al blocco successivo."""
    utente_obj = getattr(request.state, 'utente', None)
    user_id = getattr(utente_obj, 'user_id', None) or 'local'
    chiedi(chiave_annullamento(user_id, identifier, 'corso'))
    return {'cancelled': True}


@router.post('/extractions/{identifier}/concept-tree/cancel', status_code=200)
def cancel_concept_tree(identifier: str, request: Request):
    """Come sopra, per la mappa concettuale."""
    utente_obj = getattr(request.state, 'utente', None)
    user_id = getattr(utente_obj, 'user_id', None) or 'local'
    chiedi(chiave_annullamento(user_id, identifier, 'mappa'))
    return {'cancelled': True}


@router.get('/drafts/{identifier}')
def get_draft(identifier: str, request: Request):
    store = get_user_store(request)
    return read_record(store, identifier, 'draft.json')
