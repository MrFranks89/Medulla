"""Rotte HTTP per il Coach Orale (Voice Recall - TASK-12/13)."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from .account.policy import is_admin_utente, richiedi_permesso
from .account.spesa_scope import scope_spesa
from .generation.causa import errore_fornitore
from .generation.validazione import crea_valutatore_orale
from .measurement.guardia import adesso
from .routes import read_record
from .storage import get_user_store
from .spesa_generazione import (
    GENERAZIONE_IN_CORSO,
    SpesaRifiuto,
    _usd,
    importo_regolato,
    registro,
)
from .spesa_trascrizione import trascrivi_con_tetto
from .spesa_voice_recall import decidi_voice, valuta_voice
from .trascrizione import ESTENSIONI_AUDIO, trascrivi
from .voice_recall import (
    VoiceRecallEstimate,
    VoiceRecallEstimatePublic,
    VoiceRecallPreviewRequest,
    VoiceRecallResponse,
    VoiceRecallResponsePublic,
    VoiceRecallScope,
    ValutazioneDettaglio,
    ValutazioneDettaglioPublic,
    clamp_risposta_llm,
    componi_valutazione,
    copertura,
    prompt_valutazione_orale,
)

from .voice_recall_helpers import (
    risolvi_scope_e_dati as _risolvi_scope_e_dati,
    spesa_rifiuto_voice_http as _spesa_rifiuto_voice,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=['voice-recall'])

ESTENSIONI_VALIDE = {'.webm', '.wav', '.mp3', '.m4a', '.ogg'}


@router.post('/extractions/{identifier}/voice-recall/preview')
def preview_voice_recall(identifier: str, body: VoiceRecallPreviewRequest, request: Request):
    """Calcola la stima preventiva di spesa per la sessione di voice recall."""
    utente = getattr(request.state, 'utente', None)
    richiedi_permesso(utente, 'ripetizione_voce')
    is_admin = is_admin_utente(utente)
    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')
    try:
        tree_record = store.read(identifier, 'concept-tree.json')
    except FileNotFoundError:
        raise HTTPException(409, detail={'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non ancora generata.'})
    tree = tree_record.get('tree', {})
    if not body.branchId and not body.nodeId:
        raise HTTPException(422, detail={'code': 'SCOPE_MANCANTE', 'message': 'Specificare almeno branchId o nodeId.'})

    branch_id, node_id, titolo, summary, key_terms, blocchi_sel = _risolvi_scope_e_dati(
        tree, body.branchId, body.nodeId, extraction
    )

    warnings: list[str] = []
    if not blocchi_sel:
        warnings.append('NO_SOURCE_BLOCKS')

    valutatore_override = getattr(request.app.state, 'voice_evaluator', None)
    scope = scope_spesa(utente)
    try:
        stima = valuta_voice(
            extraction=extraction,
            blocchi=blocchi_sel,
            summary=summary,
            key_terms=key_terms,
            input_tipo=body.inputTipo,
            durata_secondi=float(body.durationSeconds or 300),
            store=store,
            valutatore_override=valutatore_override,
            scope=scope,
        )
    except SpesaRifiuto as rifiuto:
        raise _spesa_rifiuto_voice(rifiuto, is_admin=is_admin)

    if not is_admin:
        return VoiceRecallEstimatePublic(
            blockIds=[b['id'] for b in blocchi_sel],
            fitsBudget=stima['fitsBudget'],
            warnings=warnings,
        ).model_dump()

    return VoiceRecallEstimate(
        blockIds=[b['id'] for b in blocchi_sel],
        costoTrascrizioneUsd=stima['costoTrascrizioneUsd'],
        costoValutazioneMaxUsd=stima['costoValutazioneMaxUsd'],
        maxCostUsd=stima['maxCostUsd'],
        fitsBudget=stima['fitsBudget'],
        remainingBudgetUsd=stima['remainingBudgetUsd'],
        valutatore={'enabled': stima['valutatore']['enabled'], 'provider': stima['valutatore']['provider']},
        warnings=warnings,
    ).model_dump()


@router.post('/extractions/{identifier}/voice-recall')
async def esegui_voice_recall(
    identifier: str,
    request: Request,
    audio: UploadFile = File(None),
    text: str = Form(None),
    branchId: str = Form(None),
    nodeId: str = Form(None),
    language: str = Form('it'),
):
    """Valuta l'esposizione orale dello studente su un nodo o ramo concettuale senza bloccare l'event loop."""
    audio_bytes: bytes | None = None
    audio_filename: str | None = None
    if audio is not None:
        audio_filename = audio.filename or ''
        ext = Path(audio_filename).suffix.lower()
        if ext not in ESTENSIONI_VALIDE:
            raise HTTPException(422, detail={'code': 'AUDIO_FORMAT_NON_SUPPORTATO', 'message': f'Formato audio non supportato ({ext}).'})
        audio_bytes = await audio.read()
        await audio.close()
        if len(audio_bytes) > 25 * 1024 * 1024:
            raise HTTPException(413, detail={'code': 'AUDIO_TOO_LARGE', 'message': 'File audio superiore a 25 MB.'})

    return await run_in_threadpool(
        _esegui_voice_recall_sync,
        identifier=identifier,
        request=request,
        audio_bytes=audio_bytes,
        audio_filename=audio_filename,
        text=text,
        branchId=branchId,
        nodeId=nodeId,
        language=language,
    )


def _esegui_voice_recall_sync(
    *,
    identifier: str,
    request: Request,
    audio_bytes: bytes | None,
    audio_filename: str | None,
    text: str | None,
    branchId: str | None,
    nodeId: str | None,
    language: str,
):
    utente = getattr(request.state, 'utente', None)
    richiedi_permesso(utente, 'ripetizione_voce')
    is_admin = is_admin_utente(utente)
    # 1. Validazione input primari
    if audio_bytes is None and (text is None or not text.strip()):
        raise HTTPException(422, detail={'code': 'INPUT_MANCANTE', 'message': 'Fornire esattamente uno tra audio e text.'})
    if audio_bytes is not None and (text is not None and text.strip()):
        raise HTTPException(422, detail={'code': 'INPUT_AMBIGUO', 'message': 'Fornire solo uno tra audio e text, non entrambi.'})
    if not branchId and not nodeId:
        raise HTTPException(422, detail={'code': 'SCOPE_MANCANTE', 'message': 'Specificare almeno branchId o nodeId.'})

    store = get_user_store(request)
    extraction = read_record(store, identifier, 'extraction.json')
    try:
        tree_record = store.read(identifier, 'concept-tree.json')
    except FileNotFoundError:
        raise HTTPException(409, detail={'code': 'TREE_NOT_READY', 'message': 'Mappa concettuale non ancora generata.'})
    tree = tree_record.get('tree', {})
    branch_id, node_id, titolo, summary, key_terms, blocchi_sel = _risolvi_scope_e_dati(
        tree, branchId, nodeId, extraction
    )

    warnings: list[str] = []
    if not blocchi_sel:
        warnings.append('NO_SOURCE_BLOCKS')

    input_tipo = 'audio' if audio_bytes is not None else 'testo'
    temp_audio_path = None
    durata_misurata = None
    costo_trascrizione_reale = Decimal(0)

    try:
        # 2. Gestione Audio
        if audio_bytes is not None:
            ext = Path(audio_filename or '').suffix.lower()
            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tf:
                tf.write(audio_bytes)
                temp_audio_path = Path(tf.name)

            import mutagen
            try:
                audio_info = mutagen.File(temp_audio_path)
                durata_misurata = float(getattr(audio_info.info, 'length', 0) if audio_info and audio_info.info else 0)
            except Exception:
                durata_misurata = 0.0

            if durata_misurata > 300.0:
                raise HTTPException(422, detail={'code': 'AUDIO_TOO_LONG', 'message': 'Durata audio superiore a 300 secondi.'})

        # 3. Guardia di spesa preventiva
        valutatore_override = getattr(request.app.state, 'voice_evaluator', None)
        scope = scope_spesa(utente)
        try:
            stima = valuta_voice(
                extraction=extraction,
                blocchi=blocchi_sel,
                summary=summary,
                key_terms=key_terms,
                input_tipo=input_tipo,
                durata_secondi=durata_misurata,
                store=store,
                valutatore_override=valutatore_override,
                scope=scope,
            )
            decidi_voice(stima, store, scope=scope)
        except SpesaRifiuto as rifiuto:
            raise _spesa_rifiuto_voice(rifiuto, is_admin=is_admin)

        # 4. Trascrizione (E.2-1: la rotta NON tiene GENERAZIONE_IN_CORSO qui)
        if audio_bytes is not None:
            client_audio = getattr(request.app.state, 'groq_client', None)
            provider_audio = getattr(request.app.state, 'transcription_provider', None)
            try:
                blocks_tr, _, _, durata_reale = trascrivi_con_tetto(
                    store,
                    durata_misurata or 1.0,
                    lambda: trascrivi(temp_audio_path, client=client_audio, provider=provider_audio, nome=audio_filename),
                    scope=scope,
                )
                durata_misurata = durata_reale
                trascrizione = ' '.join(b.get('text', '') for b in blocks_tr).strip()
            except SpesaRifiuto as sr:
                raise _spesa_rifiuto_voice(sr, is_admin=is_admin)
            except Exception as e:
                logger.exception("Errore durante la trascrizione audio")
                msg_tr = str(e) if is_admin else 'Servizio di trascrizione temporaneamente non disponibile. Riprova o usa la modalità testo.'
                raise HTTPException(503, detail={'code': 'not_configured', 'message': msg_tr})

            # Controllo parole parlate
            if len(trascrizione.split()) < 5:
                raise HTTPException(422, detail={'code': 'NO_SPEECH_DETECTED', 'message': 'Meno di 5 parole rilevate nell’audio.'})
        else:
            trascrizione = text.strip()
            if len(trascrizione.split()) < 5 or len(trascrizione) < 5:
                raise HTTPException(422, detail={'code': 'TEXT_TOO_SHORT', 'message': 'Testo troppo breve: inserire almeno 5 parole.'})

        # 5. Copertura keyTerms deterministica
        coperti_det, mancanti_det, score_copertura = copertura(key_terms, trascrizione)

        # 6. Valutatore LLM
        valutatore = getattr(request.app.state, 'voice_evaluator', None) or crea_valutatore_orale()
        costo_valutazione_reale = Decimal(0)
        llm_risposta = None
        provider_usato = None

        if valutatore is None:
            warnings.append('LLM_NON_CONFIGURATO')
        else:
            # Controllo chiave / configurazione
            provider_usato = valutatore.provider_name
            # Il lock di generazione si acquisisce solo qui
            if not GENERAZIONE_IN_CORSO.acquire(blocking=False):
                raise HTTPException(409, detail={'code': 'generation_in_progress', 'message': "Un'altra generazione è in corso."})
            try:
                # Ricontrollo budget dentro lock
                try:
                    decidi_voice(stima, store, scope=scope)
                except SpesaRifiuto as rifiuto:
                    raise _spesa_rifiuto_voice(rifiuto, is_admin=is_admin)
                prompt_llm = prompt_valutazione_orale(
                    titolo=titolo,
                    summary=summary,
                    key_terms=key_terms,
                    blocchi_testo=[b.get('text', '') for b in blocchi_sel],
                    trascrizione=trascrizione,
                )
                reg = registro(store, scope=scope)
                corsa_id = str(uuid.uuid4())
                corsa = dict(
                    id=corsa_id,
                    avviata=adesso(),
                    chiusa=None,
                    limiteMassimoUSD=stima['costoValutazioneMaxUsd'],
                    addebitatoUSD=Decimal(0),
                    chiamate=[],
                    tipo='valutazione_orale',
                )
                reg.aggiorna_corsa(corsa)
                try:
                    risp_grezza = valutatore.valuta(prompt_llm)
                    llm_risposta = clamp_risposta_llm(risp_grezza)
                    # Calcolo spesa reale regolata
                    info_v = stima['valutatore']
                    if info_v.get('limite') and info_v.get('listino'):
                        imp = importo_regolato(valutatore.last_usage, info_v['limite'], info_v['listino'])
                        costo_valutazione_reale = imp if imp is not None else Decimal(stima['costoValutazioneMaxUsd'])
                    else:
                        costo_valutazione_reale = Decimal(0)
                    corsa['chiamate'].append(dict(
                        ruolo='valutazione_orale',
                        fornitore=valutatore.provider_name,
                        modello=valutatore.model,
                        usage=valutatore.last_usage,
                        costoUSD=_usd(costo_valutazione_reale),
                    ))
                    corsa['addebitatoUSD'] = costo_valutazione_reale
                    corsa['chiusa'] = adesso()
                    reg.aggiorna_corsa(corsa)
                except Exception as exc:
                    logger.warning(f"Chiamata LLM fallita: {exc}")
                    warnings.append('LLM_FALLITO')
                    corsa['chiusa'] = adesso()
                    corsa['addebitatoUSD'] = Decimal(stima['costoValutazioneMaxUsd'])
                    reg.aggiorna_corsa(corsa)
            finally:
                GENERAZIONE_IN_CORSO.release()

        # 7. Composizione del punteggio
        score_llm = llm_risposta.score if llm_risposta else None
        score_f, covered_f, missing_f, advice_f, modalita_f, warnings_comp = componi_valutazione(
            score_llm,
            score_copertura,
            coperti_det,
            mancanti_det,
            llm_risposta,
            key_terms_presenti=bool(key_terms),
            valutatore_presente=(valutatore is not None),
        )
        for w in warnings_comp:
            if w not in warnings:
                warnings.append(w)

        # Calcolo spesa totale dichiarata
        costo_totale = Decimal(stima['costoTrascrizioneUsd']) + costo_valutazione_reale

        if not is_admin:
            return VoiceRecallResponsePublic(
                transcript=trascrizione,
                score=score_f,
                covered=covered_f,
                missing=missing_f,
                advice=advice_f,
                warnings=warnings,
                inputTipo=input_tipo,
                durataSecondi=durata_misurata,
                scope=VoiceRecallScope(branchId=branch_id, nodeId=node_id),
                valutazione=ValutazioneDettaglioPublic(
                    modalita=modalita_f,
                    scoreCopertura=score_copertura,
                    scoreLLM=score_llm,
                ),
                fonti=[b['id'] for b in blocchi_sel],
            ).model_dump()

        return VoiceRecallResponse(
            transcript=trascrizione,
            score=score_f,
            covered=covered_f,
            missing=missing_f,
            advice=advice_f,
            warnings=warnings,
            costUsd=_usd(costo_totale),
            inputTipo=input_tipo,
            durataSecondi=durata_misurata,
            scope=VoiceRecallScope(branchId=branch_id, nodeId=node_id),
            valutazione=ValutazioneDettaglio(
                modalita=modalita_f,
                scoreCopertura=score_copertura,
                scoreLLM=score_llm,
                provider=provider_usato if llm_risposta else None,
            ),
            fonti=[b['id'] for b in blocchi_sel],
        ).model_dump()

    finally:
        if temp_audio_path and temp_audio_path.exists():
            try:
                temp_audio_path.unlink()
            except Exception:
                pass
