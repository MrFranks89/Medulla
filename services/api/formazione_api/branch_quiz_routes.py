"""Rotte HTTP per la preview, generazione, elenco ed eliminazione dei quiz mirati di ramo."""
import os
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .account.policy import is_admin_utente, richiedi_permesso
from .account.spesa_scope import scope_spesa
from .branch_quiz_modelli import (
    BranchQuizEstimate,
    BranchQuizEstimatePublic,
    BranchQuizPreviewRequest,
    BranchQuizRequest,
    BranchQuizResponse,
    BranchQuizResponsePublic,
    BranchQuizSource,
    BranchQuizValidation,
    CrossValidation,
    serializza_risposta_quiz as _serializza_risposta_quiz,
    serializza_stima_quiz as _serializza_stima_quiz,
    spesa_rifiuto_quiz_http as _spesa_rifiuto_http,
)
from .generation.branch_quiz import (
    aggiungi_quiz,
    chiave_idempotenza,
    elimina_quiz,
    leggi_quiz,
    seleziona_blocchi,
)
from .generation.errors import GenerationError
from .generation_routes import _generation_http_error
from .measurement.guardia import adesso
from .routes import read_record
from .storage import get_user_store
from .spesa_generazione import (
    SpesaRifiuto,
    _usd,
    limiti_configurati,
    registro,
)
from .spesa_quiz_ramo import (
    decidi_quiz,
    genera_quiz_ramo_con_tetto,
    valuta_quiz_ramo,
)

router = APIRouter()


@router.post('/extractions/{identifier}/concept-tree/quiz/preview', status_code=200)
def preview_quiz(identifier: str, request: Request, body: BranchQuizPreviewRequest) -> dict[str, Any]:
    utente = getattr(request.state, 'utente', None)
    richiedi_permesso(utente, 'mappa_concettuale')
    is_admin = is_admin_utente(utente)
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')

    try:
        record_tree = store.read(identifier, 'concept-tree.json')
    except Exception:
        raise HTTPException(409, {'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non ancora generata.'})

    if not record_tree.get('complete', True):
        raise HTTPException(409, {'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non completata o parziale.'})

    current_tree_hash = record_tree.get('treeHash', '')
    if body.treeHash and body.treeHash != current_tree_hash:
        raise HTTPException(409, {'code': 'TREE_STALE', 'message': 'La mappa concettuale è cambiata; aggiornare prima di procedere.'})

    tree = record_tree.get('tree', {})
    branches = tree.get('branches', [])
    target_branch = next((b for b in branches if b.get('id') == body.branchId), None)
    if not target_branch:
        raise HTTPException(404, {'code': 'BRANCH_NOT_FOUND', 'message': f'Ramo {body.branchId} non trovato.'})

    try:
        selezione = seleziona_blocchi(tree, body.branchId, body.nodeId, extraction.get('blocks', []))
    except GenerationError as error:
        if error.code == 'branch_not_found':
            raise HTTPException(404, {'code': 'BRANCH_NOT_FOUND', 'message': str(error)}) from error
        if error.code == 'no_source_blocks':
            raise HTTPException(422, {'code': 'NO_SOURCE_BLOCKS', 'message': str(error)}) from error
        raise _generation_http_error(error, is_admin=is_admin) from error

    provider = getattr(request.app.state, 'generation_provider', None)
    con_validatore = bool(os.getenv('VALIDATION_PROVIDER', '').strip())
    scope = scope_spesa(utente)
    try:
        stima = valuta_quiz_ramo(extraction, selezione['blocks'], provider, store, con_validatore=con_validatore)
    except SpesaRifiuto as rifiuto:
        raise _spesa_rifiuto_http(rifiuto, is_admin=is_admin) from rifiuto

    try:
        decidi_quiz(stima, store, scope=scope)
        fits_budget = True
    except SpesaRifiuto:
        fits_budget = False

    budget = limiti_configurati()['GENERATION_BUDGET_USD']
    speso = registro(store, scope=scope).speso()
    remaining_budget = max(budget - speso, Decimal(0))

    warnings = list(selezione.get('warnings', []))
    has_val = bool(stima['validatore'])
    if not has_val:
        if con_validatore:
            # VALIDATION_PROVIDER è configurata ma il preventivo del validatore non è
            # disponibile: la POST fallirebbe con 503, la preview lo segnala prima.
            warnings.append('VALIDATION_MISCONFIGURED')
        else:
            warnings.append('NO_CROSS_VALIDATION')

    return _serializza_stima_quiz(
        {
            'blockIds': [b['id'] for b in selezione['blocks']],
            'estimatedInputTokens': stima['tokenIngressoMassimi'],
            'estimatedOutputTokens': stima['tokenUscitaMassimi'],
            'expectedCostUsd': _usd(stima['costoAttesoUSD']),
            'maxCostUsd': _usd(stima['limiteSuperioreUSD']),
            'fitsBudget': fits_budget,
            'remainingBudgetUsd': _usd(remaining_budget),
            'warnings': warnings,
            'crossValidation': {
                'enabled': has_val,
                'provider': (stima['validatore'] or {}).get('fornitore'),
            },
        },
        is_admin=is_admin,
    )


@router.post('/extractions/{identifier}/concept-tree/quiz', status_code=201)
def generate_quiz(identifier: str, request: Request, body: BranchQuizRequest, response: Response) -> dict[str, Any]:
    utente = getattr(request.state, 'utente', None)
    richiedi_permesso(utente, 'mappa_concettuale')
    is_admin = is_admin_utente(utente)
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')

    # 1. Controllo idempotenza: se già presente e valida -> restituzione a costo zero
    key = body.idempotencyKey or chiave_idempotenza(
        identifier, body.branchId, body.nodeId, body.treeHash, body.questionCount
    )
    quiz_esistenti = leggi_quiz(store.root, identifier, store=store) if store.backend.is_remote else leggi_quiz(store.root, identifier)
    for q in quiz_esistenti:
        if q.get('idempotencyKey') == key:
            if q.get('branchId') != body.branchId or (q.get('nodeId') or None) != (body.nodeId or None):
                raise HTTPException(409, {'code': 'IDEMPOTENCY_KEY_CONFLICT', 'message': 'Chiave già usata per un altro ramo o nodo.'})
            stale = False
            try:
                record_tree = store.read(identifier, 'concept-tree.json')
                hash_corrente = record_tree.get('treeHash', '')
                stale = bool(hash_corrente) and q.get('treeHash') != hash_corrente
            except Exception:
                pass
            response.status_code = 200
            return _serializza_risposta_quiz({**q, 'cached': True, 'stale': stale}, is_admin=is_admin)

    # 2. Controllo mappa concettuale esistente e valida
    try:
        record_tree = store.read(identifier, 'concept-tree.json')
    except Exception:
        raise HTTPException(409, {'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non ancora generata.'})

    if not record_tree.get('complete', True):
        raise HTTPException(409, {'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non completata o parziale.'})

    if body.treeHash != record_tree.get('treeHash', ''):
        raise HTTPException(409, {'code': 'TREE_STALE', 'message': 'La mappa concettuale è cambiata; ricaricare prima di generare il quiz.'})

    tree = record_tree.get('tree', {})
    branches = tree.get('branches', [])
    target_branch = next((b for b in branches if b.get('id') == body.branchId), None)
    if not target_branch:
        raise HTTPException(404, {'code': 'BRANCH_NOT_FOUND', 'message': f'Ramo {body.branchId} non trovato.'})

    # 3. Selezione blocchi
    try:
        selezione = seleziona_blocchi(tree, body.branchId, body.nodeId, extraction.get('blocks', []))
    except GenerationError as error:
        if error.code == 'branch_not_found':
            raise HTTPException(404, {'code': 'BRANCH_NOT_FOUND', 'message': str(error)}) from error
        if error.code == 'no_source_blocks':
            raise HTTPException(422, {'code': 'NO_SOURCE_BLOCKS', 'message': str(error)}) from error
        raise _generation_http_error(error, is_admin=is_admin) from error

    # 4. Generazione con guardia di spesa e lock
    provider = getattr(request.app.state, 'generation_provider', None)
    corsa_id = uuid.uuid4().hex
    quiz_id = uuid.uuid4().hex

    nodi_prompt = ([n for n in target_branch.get('nodes', []) if n.get('id') == body.nodeId]
                   if body.nodeId else target_branch.get('nodes', []))
    titolo = target_branch.get('title', '')
    if body.nodeId and nodi_prompt:
        titolo = f"{titolo} — {nodi_prompt[0].get('title', '')}"

    scope = scope_spesa(utente)
    try:
        esito = genera_quiz_ramo_con_tetto(
            extraction,
            selezione['blocks'],
            provider,
            store,
            branch_id=body.branchId,
            node_id=body.nodeId,
            tree_hash=body.treeHash,
            question_count=body.questionCount,
            nodi_ramo=nodi_prompt,
            titolo_ramo=titolo,
            corsa_id=corsa_id,
            extraction_id=identifier,
            idempotency_key=key,
            scope=scope,
        )
    except SpesaRifiuto as rifiuto:
        raise _spesa_rifiuto_http(rifiuto, is_admin=is_admin) from rifiuto
    except GenerationError as error:
        if error.code == 'generation_in_progress':
            raise HTTPException(409, {'code': 'generation_in_progress', 'message': str(error)}) from error
        raise _generation_http_error(error, is_admin=is_admin) from error

    if 'cached_record' in esito:
        cached_rec = esito['cached_record']
        stale = False
        try:
            record_tree = store.read(identifier, 'concept-tree.json')
            hash_corrente = record_tree.get('treeHash', '')
            stale = bool(hash_corrente) and cached_rec.get('treeHash') != hash_corrente
        except Exception:
            pass
        response.status_code = 200
        return _serializza_risposta_quiz({**cached_rec, 'cached': True, 'stale': stale}, is_admin=is_admin)

    # 5. Costruzione del record da persistere
    sources = [
        {
            'blockId': b['id'],
            'ref': b.get('label') or (f"p. {b['page']}" if b.get('page') is not None else b['id']),
        }
        for b in selezione['blocks']
    ]

    record_quiz = {
        'quizId': quiz_id,
        'extractionId': identifier,
        'idempotencyKey': key,
        'branchId': body.branchId,
        'nodeId': body.nodeId,
        'treeHash': body.treeHash,
        'attempt': 1,
        'questionCount': len(esito['questions']),
        'questions': esito['questions'],
        'sources': sources,
        'validation': esito.get('validation'),
        'costUsd': esito.get('costUsd', '0'),
        'warnings': [*selezione.get('warnings', []), *esito.get('warnings', [])],
        'createdAt': adesso(),
        'crossValidation': esito.get('crossValidation', {'enabled': False, 'provider': None}),
    }

    if store.backend.is_remote:
        aggiungi_quiz(store.root, identifier, record_quiz, store=store)
    else:
        aggiungi_quiz(store.root, identifier, record_quiz)
    return _serializza_risposta_quiz(record_quiz, is_admin=is_admin)


@router.get('/extractions/{identifier}/concept-tree/quiz', status_code=200)
def list_quizzes(
    identifier: str,
    request: Request,
    branchId: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    utente = getattr(request.state, 'utente', None)
    richiedi_permesso(utente, 'mappa_concettuale')
    is_admin = is_admin_utente(utente)
    store = get_user_store(request)
    current_tree_hash = ''
    try:
        record_tree = store.read(identifier, 'concept-tree.json')
        current_tree_hash = record_tree.get('treeHash', '')
    except Exception:
        pass

    quizzes = leggi_quiz(store.root, identifier, store=store) if store.backend.is_remote else leggi_quiz(store.root, identifier)
    risultati = []
    for q in quizzes:
        if branchId and q.get('branchId') != branchId:
            continue
        q_copy = dict(q)
        q_copy['stale'] = bool(current_tree_hash and q.get('treeHash') != current_tree_hash)
        risultati.append(_serializza_risposta_quiz(q_copy, is_admin=is_admin))

    return risultati


@router.delete('/extractions/{identifier}/concept-tree/quiz/{quiz_id}', status_code=200)
def delete_quiz(identifier: str, quiz_id: str, request: Request) -> dict[str, bool]:
    richiedi_permesso(getattr(request.state, 'utente', None), 'mappa_concettuale')
    store = get_user_store(request)
    read_record(store, identifier, 'extraction.json')
    rimosso = elimina_quiz(store.root, identifier, quiz_id, store=store) if store.backend.is_remote else elimina_quiz(store.root, identifier, quiz_id)
    if not rimosso:
        raise HTTPException(404, {'code': 'QUIZ_NOT_FOUND', 'message': f'Quiz {quiz_id} non trovato.'})
    return {'ok': True}
