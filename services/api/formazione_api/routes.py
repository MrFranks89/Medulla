import logging
import tempfile
from io import BytesIO
from pathlib import Path, PurePosixPath

import pypdfium2 as pdfium
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from .account.auth import utente_corrente
from .account.config import is_auth_required
from .account.db import db_transaction, open_db, resolve_db_path
from .account.modelli import Utente
from .account.policy import (
    PlanPageLimitExceeded,
    calcola_pagine_ammesse,
    is_admin_utente,
    piano_effettivo_utente,
    policy_per_utente,
    valida_pagine_piano,
)
from .account.quote_mensili import (
    MonthlyQuotaReached,
    annulla_quota_upload_fallito,
    consuma_quota_mensile,
    consuma_quota_mensile_con_esito,
    ottieni_quota_mensile,
)
from .account.spesa_scope import scope_spesa
from .documents import (
    MAX_BYTES,
    MESSAGGIO_FOGLI,
    extract_outline,
    fonte_ammessa,
    has_digital_text,
    inspect_document,
)
from .extractors import native_extract
from .generation.errors import GenerationError
from .models import ExtractionRequest, selected_pages
from .spesa_generazione import SpesaRifiuto, trascrivi_con_tetto
from .storage import get_user_store

router = APIRouter()
public_router = APIRouter()
logger = logging.getLogger(__name__)


def read_record(store, identifier, suffix):
    try:
        return store.read(identifier, suffix)
    except FileNotFoundError:
        raise HTTPException(404, 'Risorsa non trovata.')


def _arricchisci_limiti_documento(doc: dict, utente: Utente | None) -> dict:
    count = doc.get('pageCount')
    if not isinstance(count, int) or count <= 0:
        return doc
    if not is_auth_required():
        return {**doc, 'maxAllowedPages': count, 'pageLimitApplied': False}
    piano = piano_effettivo_utente(utente)
    admin = is_admin_utente(utente)
    max_pages = calcola_pagine_ammesse(piano, count, is_admin=admin)
    return {**doc, 'maxAllowedPages': max_pages, 'pageLimitApplied': max_pages < count}


@public_router.get('/health')
def health():
    from .ocr_automatico import ocr_capabilities
    return {'status': 'ok', 'mode': 'local-single-operator', **ocr_capabilities()}


@router.post('/documents', status_code=201)
async def upload(request: Request, file: UploadFile = File(...)):
    utente = getattr(request.state, 'utente', None)
    store = get_user_store(request, utente)
    base_dir = getattr(store, 'base_root', None)
    pol = policy_per_utente(utente)

    # C3: per il piano Base ogni caricamento equivale a 1 corso; se quota esaurita, blocca prima di avviare l'upload.
    if is_auth_required() and pol.upload_consuma_corso and utente and utente.user_id != 'local':
        stato_q = ottieni_quota_mensile(base_dir, utente)
        if stato_q.limite_mensile_effettivo is not None and stato_q.corsi_usati_mese >= stato_q.limite_mensile_effettivo:
            err = MonthlyQuotaReached(stato_q, pol.piano, stato_q.corsi_extra_referral < 5)
            raise HTTPException(403, detail=err.to_payload())

    identifier = store.new_id()
    filename = PurePosixPath((file.filename or 'documento').replace('\\', '/')).name
    tmp_path: Path | None = None
    quota_consumata = False
    try:
        buf = bytearray()
        while chunk := await file.read(1024 * 1024):
            if len(buf) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, 'Dimensione massima: 25 MB.')
            buf.extend(chunk)
        if not buf:
            raise ValueError('Il file è vuoto.')

        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix) as tf:
            tf.write(buf)
            tmp_path = Path(tf.name)

        kind, count = inspect_document(tmp_path, filename)
        from .upload_ocr_guard import verifica_ocr_upload
        verifica_ocr_upload(tmp_path, kind, count or 0)
        chapters = extract_outline(tmp_path, count) if kind == 'pdf' else []
        has_digital = has_digital_text(tmp_path, count) if kind == 'pdf' else (False if kind in ('image', 'audio') else True)
        result = {
            'id': identifier, 'name': filename, 'kind': kind, 'pageCount': count,
            'chapters': chapters, 'hasDigitalText': has_digital,
        }

        if is_auth_required() and pol.upload_consuma_corso and utente and utente.user_id != 'local':
            try:
                consuma_quota_mensile(base_dir, utente, resource_id=identifier, tipo_evento='upload_base')
                quota_consumata = True
            except MonthlyQuotaReached as limit_err:
                raise HTTPException(403, detail=limit_err.to_payload()) from limit_err

        store.save_bytes(identifier, 'source', bytes(buf), kind=kind, document_id=identifier, nome_file=filename)
        store.save(identifier, 'document.json', result, kind=kind, document_id=identifier, nome_file=filename)
        return _arricchisci_limiti_documento(result, utente)
    except HTTPException:
        store.delete_resource(identifier)
        if quota_consumata:
            annulla_quota_upload_fallito(base_dir, utente, resource_id=identifier)
        raise
    except Exception as error:
        store.delete_resource(identifier)
        if quota_consumata:
            annulla_quota_upload_fallito(base_dir, utente, resource_id=identifier)
        logger.warning('Document upload rejected: %s', type(error).__name__)
        detail = str(error) if isinstance(error, ValueError) else 'File corrotto o non leggibile.'
        raise HTTPException(422, detail) from error
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        await file.close()


@router.get('/documents/{identifier}')
def get_document(identifier: str, request: Request):
    utente = getattr(request.state, 'utente', None)
    store = get_user_store(request, utente)
    doc = read_record(store, identifier, 'document.json')
    return _arricchisci_limiti_documento(doc, utente)


@router.delete('/documents/{identifier}', status_code=204)
def delete_document(
    identifier: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
):
    store = get_user_store(request, utente)
    if not store.exists(identifier, 'document.json'):
        raise HTTPException(404, 'Documento non trovato.')

    # 1. Trova tutte le estrazioni dell'utente collegate al documento (da indice/storage)
    extractions_to_delete: list[str] = []
    for ext_id in store.list_resources('extraction.json'):
        ext_data = store.load(ext_id, 'extraction.json')
        if isinstance(ext_data, dict) and ext_data.get('documentId') == identifier:
            extractions_to_delete.append(ext_id)

    # 2. Blocca eliminazione se esiste un corso pubblicato collegato
    for course_id in store.list_resources('course.json'):
        course_data = store.load(course_id, 'course.json')
        if not isinstance(course_data, dict):
            continue
        course_obj = course_data.get('course') if isinstance(course_data.get('course'), dict) else None
        doc_id = course_obj.get('documentId') if course_obj else course_data.get('documentId')
        ext_id = course_data.get('extractionId') or course_data.get('id')
        if doc_id == identifier or (ext_id and ext_id in extractions_to_delete):
            raise HTTPException(
                409,
                detail={
                    'code': 'DOCUMENT_HAS_COURSE',
                    'message': 'Impossibile eliminare: esiste un corso pubblicato collegato al documento.',
                },
            )

    # 3. Elimina le estrazioni e pulisci gli slot tecnici corsi_utente (la quota mensile NON si azzera: C5)
    base_dir = getattr(store, 'base_root', None)
    db_path = resolve_db_path(base_dir)
    conn = None
    if is_auth_required() and utente and utente.user_id != 'local':
        try:
            conn = open_db(db_path)
        except Exception:
            conn = None

    try:
        for ext_id in extractions_to_delete:
            store.delete_resource(ext_id)
            if conn is not None:
                try:
                    with db_transaction(conn):
                        conn.execute(
                            "DELETE FROM corsi_utente WHERE extraction_id = ? AND user_id = ?",
                            (ext_id, utente.user_id),
                        )
                except Exception as e:
                    logger.warning('Errore pulizia corsi_utente per %s: %s', ext_id, e)
    finally:
        if conn is not None:
            conn.close()

    # 4. Elimina file sorgente, anteprime, document.json e correlati al documento
    store.delete_resource(identifier)
    return Response(status_code=204)


@router.get('/documents/{identifier}/pages/{page}/preview')
def preview(identifier: str, page: int, request: Request):
    store = get_user_store(request)
    document = read_record(store, identifier, 'document.json')
    if document['kind'] == 'image':
        if page != 1:
            raise HTTPException(422, "La foto è un documento di una sola pagina.")
    elif document['kind'] != 'pdf' or not 1 <= page <= document['pageCount']:
        raise HTTPException(422, 'Anteprima disponibile solo per pagine PDF valide.')

    preview_suffix = f'preview.p{page}.png'
    try:
        cached = store.read_bytes(identifier, preview_suffix)
        return Response(cached, media_type='image/png', headers={'X-Original-Page': str(page)})
    except FileNotFoundError:
        pass

    source_path = store.materialize_path(identifier, 'source')
    if document['kind'] == 'image':
        from PIL import Image, ImageOps
        with Image.open(source_path) as img:
            img = ImageOps.exif_transpose(img).convert('RGB')
            output = BytesIO()
            img.save(output, 'PNG')
        png_bytes = output.getvalue()
        store.save_bytes(identifier, preview_suffix, png_bytes, content_type='image/png', document_id=identifier)
        return Response(png_bytes, media_type='image/png', headers={'X-Original-Page': '1'})
    try:
        with pdfium.PdfDocument(str(source_path)) as pdf:
            selected = pdf[page - 1]
            try:
                width, height = selected.get_size()
                bitmap = selected.render(scale=min(1.5, 1400 / max(width, height)))
                try:
                    output = BytesIO()
                    bitmap.to_pil().save(output, format='PNG')
                finally:
                    bitmap.close()
            finally:
                selected.close()
        png_bytes = output.getvalue()
        store.save_bytes(identifier, preview_suffix, png_bytes, content_type='image/png', document_id=identifier)
        return Response(png_bytes, media_type='image/png', headers={'X-Original-Page': str(page)})
    except Exception as error:
        logger.error('PDF preview failed: %s', type(error).__name__)
        raise HTTPException(422, 'Impossibile generare anteprima PDF.') from error


@router.post('/documents/{identifier}/extract', status_code=201)
def extract(identifier: str, body: ExtractionRequest, request: Request):
    utente = getattr(request.state, 'utente', None)
    store = get_user_store(request, utente)
    document = read_record(store, identifier, 'document.json')
    if not fonte_ammessa(document):
        raise HTTPException(422, MESSAGGIO_FOGLI)
    try:
        pages_res = selected_pages(body.selection, document['pageCount'], document['kind'])
        if isinstance(pages_res, list):
            pages = pages_res
            start, end = (pages[0], pages[-1]) if pages else (None, None)
        else:
            start, end = pages_res
            pages = list(range(start, end + 1)) if start and end else None
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    selected_count = len(pages) if pages is not None else (end - start + 1 if start else None)
    # C2: regola pagine Base applicata lato server (N < 30 -> N, N >= 30 -> floor(N / 2)).
    try:
        valida_pagine_piano(utente, totale_pagine=document.get('pageCount'), pagine_selezionate=selected_count)
    except PlanPageLimitExceeded as page_err:
        raise HTTPException(403, detail=page_err.to_payload()) from page_err

    base_dir = getattr(store, 'base_root', None)
    pol = policy_per_utente(utente)
    extraction_id = store.new_id()

    quota_nuova = False
    estrazione_salvata = False
    if is_auth_required() and utente and utente.user_id != 'local':
        tipo_ev = 'upload_base' if pol.upload_consuma_corso else (f'corso_{pol.piano}' if pol.piano in ('pro', 'ultra') else 'estrazione')
        try:
            _, quota_nuova = consuma_quota_mensile_con_esito(base_dir, utente, resource_id=identifier, tipo_evento=tipo_ev)
        except MonthlyQuotaReached as limit_err:
            raise HTTPException(403, detail=limit_err.to_payload()) from limit_err

    def _compensa_quota(causa_server: bool = False) -> None:
        from .upload_ocr_guard import compensa_quota_estrazione_fallita
        compensa_quota_estrazione_fallita(
            base_dir=base_dir, utente=utente, pol=pol, store=store, identifier=identifier,
            quota_nuova=quota_nuova, estrazione_salvata=estrazione_salvata, causa_server=causa_server,
        )

    try:
        source_path = store.materialize_path(identifier, 'source')
        if document['kind'] == 'audio':
            engine = 'trascrizione'
        elif document['kind'] == 'image':
            engine = 'docling'
        else:
            engine = body.engine
        scope = scope_spesa(utente)
        if engine == 'trascrizione':
            import mutagen
            from .trascrizione import trascrivi
            audio_info = mutagen.File(source_path)
            durata = getattr(audio_info.info, 'length', 0) if audio_info and audio_info.info else 0
            client_audio = getattr(request.app.state, 'groq_client', None)
            provider_audio = getattr(request.app.state, 'transcription_provider', None)
            blocks, warnings, status, _ = trascrivi_con_tetto(
                store,
                durata,
                lambda: trascrivi(source_path, nome=document.get('name'), client=client_audio, provider=provider_audio),
                scope=scope,
            )
        elif engine == 'native':
            blocks, warnings, status = native_extract(source_path, document['kind'], start, end, pages=pages)
            from .ocr_automatico import filtra_avvisi_nativi, ocr_automatico_attivo, ocr_capabilities
            from .pagine_non_lette import pagine_non_lette
            if ocr_automatico_attivo():
                if pagine_non_lette(warnings):
                    from .docling_adapter import docling_extract
                    blocks, warnings, status = docling_extract(source_path, document['kind'], start, end)
                    engine = 'docling'
                else:
                    warnings = filtra_avvisi_nativi(warnings)
            elif not blocks and pagine_non_lette(warnings) and not ocr_capabilities().get('ocrAvailable'):
                raise RuntimeError('Le pagine selezionate sono scansioni senza testo digitale e il servizio OCR non è disponibile.')
        else:
            from .docling_adapter import docling_extract
            blocks, warnings, status = docling_extract(source_path, document['kind'], start, end)

        result = {
            'id': extraction_id, 'documentId': identifier, 'selection': body.selection.model_dump(),
            'pageCount': selected_count, 'documentPageCount': document.get('pageCount'),
            'blocks': blocks, 'warnings': warnings, 'status': status, 'engine': engine,
        }
        if engine == 'docling':
            from .ocr_archivio import archivia
            user_id = getattr(utente, 'user_id', None) or 'local'
            destinazione = archivia(
                base_dir, user_id, identifier, extraction_id,
                document.get('name', 'documento'), blocks, body.selection.model_dump(),
            )
            if destinazione:
                result['ocrArchivedTo'] = destinazione
        store.save(
            extraction_id,
            'extraction.json',
            result,
            kind=document.get('kind'),
            document_id=identifier,
            nome_file=document.get('name'),
        )
        estrazione_salvata = True
        if is_auth_required() and utente and utente.user_id != 'local':
            from .account.corsi import salva_corso_utente
            salva_corso_utente(base_dir, utente.user_id, extraction_id, pol.piano, stato='attivo', tipo='estrazione')
        return result
    except SpesaRifiuto as rifiuto:
        _compensa_quota(causa_server=True)
        detail = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        raise HTTPException(rifiuto.status, detail) from rifiuto
    except GenerationError as error:
        _compensa_quota(causa_server=(error.code == 'not_configured'))
        status_code = 503 if error.code == 'not_configured' else 422
        raise HTTPException(status_code, {'code': error.code, 'message': str(error)}) from error
    except RuntimeError as error:
        _compensa_quota(causa_server=True)
        logger.warning('Extraction unavailable: %s', type(error).__name__)
        raise HTTPException(503, str(error)) from error
    except Exception as error:
        _compensa_quota(causa_server=True)
        logger.error('Extraction failed: %s', type(error).__name__)
        raise HTTPException(422, 'Estrazione non riuscita; verificare il documento.') from error


@router.get('/extractions/{identifier}')
def get_extraction(identifier: str, request: Request):
    store = get_user_store(request)
    return read_record(store, identifier, 'extraction.json')
