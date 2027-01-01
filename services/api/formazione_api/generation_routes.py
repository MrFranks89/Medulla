"""HTTP boundary for generation; provider is configured on the server only."""
import logging
import uuid
from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from .account.corsi import consuma_rigenerazione, puo_rigenerare, salva_corso_utente
from .account.policy import PlanPageLimitExceeded, is_admin_utente, richiedi_permesso, valida_pagine_piano
from .account.spesa_scope import scope_spesa
from .editing_routes import arricchisci_stato_qualita_bozza
from .esclusione_pagine import EsclusioneNonValida, applica_esclusione, non_lette_rimaste, registra_esclusione

from .generation import GenerationError, config_status
from .generation.index_recovery import (
    IndexWritePendingError,
    carica_indice_pendente,
    pulisci_indice_pendente,
    salva_bozza_e_indicizza,
)
from .generation.rate_limit_coord import USER_FRIENDLY_429_MESSAGE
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


def _generation_http_error(error: GenerationError, *, is_admin: bool = True) -> HTTPException:
    if error.code == 'rate_limit_cooldown':
        status = 429
    elif error.code in ('not_configured', 'checkpoint_unavailable'):
        status = 503
    elif error.code in ('cancelled', 'generation_lease_lost'):
        status = 409
    elif error.code.startswith('provider_') or error.code in (
        'invalid_generated_content',
        'incomplete_quiz_generation',
        'invented_source',
        'invalid_course',
    ):
        status = 502
    else:
        status = 422
    messaggio = str(error)
    if not is_admin:
        e_rate_limit = (
            error.code == 'rate_limit_cooldown'
            or (error.causa or {}).get('statoHttp') == 429
            or (error.causa or {}).get('tipo') == 'rate_limit'
        )
        if e_rate_limit:
            messaggio = USER_FRIENDLY_429_MESSAGE
        elif error.code.startswith('provider_'):
            messaggio = (
                'Errore temporaneo del servizio di generazione. '
                'I blocchi completati sono salvati: puoi riprovare.'
            )
    dettaglio: dict = {'code': error.code, 'message': messaggio}
    if is_admin and error.causa:
        dettaglio['cause'] = error.causa
    if error.ripresa:
        dettaglio.update(error.ripresa)
    if error.retry_after_seconds is not None and 'retryAfterSeconds' not in dettaglio:
        dettaglio['retryAfterSeconds'] = error.retry_after_seconds
    if error.resume_at and 'resumeAt' not in dettaglio:
        dettaglio['resumeAt'] = error.resume_at
    return HTTPException(status, dettaglio)


def _escludi(extraction: dict, pagine: list[int]) -> dict:
    try:
        return applica_esclusione(extraction, pagine)
    except EsclusioneNonValida as error:
        raise HTTPException(422, {'code': error.code, 'message': str(error)}) from error


def _filtra_stima_per_ruolo(stima: dict, is_admin: bool) -> dict:
    """Annotazione 1 e 2: nasconde token, costi, provider e modello agli utenti non amministratori."""
    if is_admin:
        return stima
    filtrata = {
        'available': bool(stima.get('available')),
        'allowed': bool(stima.get('allowed')),
        'chunks': stima.get('chunks'),
        'savedChunks': stima.get('savedChunks'),
        'totalChunks': stima.get('totalChunks'),
        'isLongJob': bool(stima.get('isLongJob', False)),
        'unreadPages': stima.get('unreadPages', []),
        'excludedPages': stima.get('excludedPages', []),
    }
    if stima.get('retryAfterSeconds') is not None:
        filtrata['retryAfterSeconds'] = stima['retryAfterSeconds']
    if stima.get('resumeAt'):
        filtrata['resumeAt'] = stima['resumeAt']
    if stima.get('refusal'):
        ref = dict(stima['refusal'])
        if ref.get('code') in ('over_course_limit', 'over_budget'):
            ref['message'] = 'La generazione non è disponibile con la selezione attuale.'
        filtrata['refusal'] = ref
    return filtrata


@router.get('/generation/config')
def configuration(request: Request):
    utente = getattr(request.state, 'utente', None)
    status = config_status()
    if not is_admin_utente(utente):
        return {'configured': bool(status.get('configured')), 'available': bool(status.get('configured'))}
    scope = scope_spesa(utente)
    return {**status, 'spending': configurazione_spesa(request.app.state.store, scope=scope)}


@router.get('/extractions/{identifier}/generation-estimate')
def generation_estimate(identifier: str, request: Request, excludePages: list[int] = Query(default=[])):
    """Costo massimo garantito prima di generare: stessa decisione applicata da generate_course,
    sulle stesse pagine (esclusione compresa). `unreadPages`: pagine non lette che bloccano ancora."""
    utente = getattr(request.state, 'utente', None)
    store = get_user_store(request, utente)
    extraction = read_record(store, identifier, 'extraction.json')
    scope = scope_spesa(utente)
    stima = preventivo_pubblico(_escludi(extraction, excludePages),
                                getattr(request.app.state, 'generation_provider', None), store, excludePages, scope=scope)
    pagine = non_lette_rimaste(extraction, excludePages)
    stima = {**stima, 'unreadPages': pagine, 'excludedPages': sorted(excludePages)}
    if pagine and stima['allowed']:
        # Come generate_course: le pagine non lette rimaste bloccano prima del fornitore.
        stima.update(allowed=False, refusal={'code': 'unread_pages', 'message': messaggio_blocco(pagine)})
    return _filtra_stima_per_ruolo(stima, is_admin_utente(utente))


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
    utente_obj = getattr(request.state, 'utente', None)
    # C2: doppio controllo server-side sulla regola pagine Base anche in fase di generazione.
    doc_total_pages = extraction.get('documentPageCount')
    if doc_total_pages is None and isinstance(extraction.get('documentId'), str):
        doc_rec = store.load(extraction['documentId'], 'document.json')
        doc_total_pages = doc_rec.get('pageCount') if isinstance(doc_rec, dict) else None
    pagine_effettive = {b.get('page') for b in da_generare.get('blocks', []) if isinstance(b.get('page'), int)}
    conteggio_eff = len(pagine_effettive) if pagine_effettive else extraction.get('pageCount')
    try:
        valida_pagine_piano(utente_obj, totale_pagine=doc_total_pages, pagine_selezionate=conteggio_eff)
    except PlanPageLimitExceeded as page_err:
        raise HTTPException(403, detail=page_err.to_payload()) from page_err
    base_dir = getattr(store, 'base_root', None)
    user_id = getattr(utente_obj, 'user_id', None) or 'local'
    piano = getattr(utente_obj, 'piano', None)
    # Bloccante D: se esiste una bozza già generata in attesa di sola indicizzazione DB,
    # completa l'indicizzazione idempotente senza nuove chiamate AI né duplicati.
    if body.restart:
        pulisci_indice_pendente(store, identifier)
    elif pending_idx := carica_indice_pendente(store, identifier):
        try:
            recovered = salva_bozza_e_indicizza(
                store=store,
                base_dir=base_dir,
                user_id=user_id,
                extraction_id=identifier,
                draft_id=pending_idx['draftId'],
                saved_draft=pending_idx['draft'],
                piano=piano,
                restart=pending_idx['restart'],
                restart_consumed=pending_idx['restartConsumed'],
                save_draft_file=False,
            )
        except IndexWritePendingError as idx_err:
            raise HTTPException(503, idx_err.to_http_detail()) from idx_err
        if not is_admin_utente(utente_obj):
            recovered = {k: v for k, v in recovered.items() if k != 'usage'}
        return recovered
    draft_id = store.new_id()
    scope = scope_spesa(utente_obj)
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
                                  scope=scope, user_id=user_id,
                                  title=body.title.strip(), acknowledge_warnings=body.acknowledgeWarnings,
                                  questions_per_check=body.questionsPerCheck,
                                  exam_mode=body.examMode,
                                  passing_score_check=body.passingScoreCheck,
                                  passing_score_gate=body.passingScoreGate,
                                  max_attempts=body.maxAttempts,
                                  annullamento=lambda: chiesto(key_annullo))
    except SpesaRifiuto as rifiuto:
        msg = str(rifiuto)
        if not is_admin_utente(utente_obj) and rifiuto.code in ('over_course_limit', 'over_budget'):
            msg = 'La generazione non è disponibile con la selezione attuale.'
        detail = {'code': rifiuto.code, 'message': msg}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        raise HTTPException(rifiuto.status, detail) from rifiuto
    except GenerationError as error:
        raise _generation_http_error(error, is_admin=is_admin_utente(utente_obj)) from error
    result = arricchisci_stato_qualita_bozza({'id': draft_id, 'status': 'draft', 'revision': 1, **registra_esclusione(result, body.excludePages)})
    result['status'] = 'draft'
    try:
        salva_bozza_e_indicizza(
            store=store, base_dir=base_dir, user_id=user_id, extraction_id=identifier,
            draft_id=draft_id, saved_draft=result, piano=piano, restart=body.restart,
        )
    except IndexWritePendingError as idx_err:
        raise HTTPException(503, idx_err.to_http_detail()) from idx_err
    if not is_admin_utente(utente_obj):
        result = {k: v for k, v in result.items() if k != 'usage'}
    return result


@router.post('/extractions/{identifier}/concept-tree', status_code=200)
def concept_tree(identifier: str, request: Request, body: ConceptTreeRequest | None = None):
    richiedi_permesso(getattr(request.state, 'utente', None), 'mappa_concettuale')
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
                                       user_id=user_id, annullamento=lambda: chiesto(key_annullo))
    except SpesaRifiuto as rifiuto:
        detail = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        raise HTTPException(rifiuto.status, detail) from rifiuto
    except GenerationError as error:
        raise _generation_http_error(error, is_admin=is_admin_utente(utente_obj)) from error

    tree = esito.get('tree', {})
    return {
        **tree,
        'complete': esito.get('complete', True),
        'treeHash': esito.get('treeHash', ''),
        'warnings': esito.get('warnings', []),
    }


@router.get('/extractions/{identifier}/concept-tree', status_code=200)
def get_concept_tree(identifier: str, request: Request):
    richiedi_permesso(getattr(request.state, 'utente', None), 'mappa_concettuale')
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
    return arricchisci_stato_qualita_bozza(read_record(store, identifier, 'draft.json'), forza_campi=False)
