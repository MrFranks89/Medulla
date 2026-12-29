"""Guardie OCR pre-quota per upload immagini/PDF solo scansioni e compensazione quota su errore server (2.2)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pypdf import PdfReader

from .account.quote_mensili import annulla_quota_upload_fallito
from .ocr_automatico import ocr_capabilities

logger = logging.getLogger("formazione_api.upload_ocr_guard")


def pdf_solo_scansioni(path: Path, count: int) -> bool:
    """True se il PDF ha pagine ma nessuna contiene testo digitale selezionabile."""
    if not count or count <= 0:
        return False
    try:
        with path.open("rb") as source:
            reader = PdfReader(source, strict=False)
            for page in reader.pages:
                if (page.extract_text() or "").strip():
                    return False
        return True
    except Exception:
        logger.warning("Impossibile verificare testo digitale PDF %s", path.name, exc_info=True)
        return False


def verifica_ocr_upload(path: Path, kind: str, count: int) -> None:
    """Rifiuta immagini e PDF di sole scansioni PRIMA di consumare la quota quando l'OCR non è disponibile."""
    if ocr_capabilities().get("ocrAvailable"):
        return
    if kind == "image":
        raise HTTPException(
            503,
            detail={
                "code": "OCR_UNAVAILABLE",
                "message": "Il riconoscimento testo da foto (OCR) non è disponibile su questo server: la tua quota non è stata scalata.",
            },
        )
    if kind == "pdf" and pdf_solo_scansioni(path, count):
        raise HTTPException(
            503,
            detail={
                "code": "OCR_UNAVAILABLE",
                "message": "Questo PDF contiene solo pagine scansionate senza testo digitale e il servizio OCR non è disponibile su questo server: la tua quota non è stata scalata.",
            },
        )


def ha_estrazione_riuscita(store: Any, document_id: str) -> bool:
    """True se esiste già almeno un'estrazione salvata con blocchi leggibili per questo documento."""
    try:
        for ext_id in store.list_resources("extraction.json"):
            ext = store.load(ext_id, "extraction.json")
            if isinstance(ext, dict) and ext.get("documentId") == document_id and (ext.get("blocks") or []):
                return True
    except Exception:
        logger.warning("Controllo estrazioni esistenti fallito per %s", document_id, exc_info=True)
    return False


def compensa_quota_estrazione_fallita(
    *,
    base_dir: Any,
    utente: Any,
    pol: Any,
    store: Any,
    identifier: str,
    quota_nuova: bool,
    estrazione_salvata: bool,
    causa_server: bool,
) -> None:
    """Ripristina la quota se l'estrazione fallisce (anche Base su causa server), mai dopo un'estrazione riuscita."""
    if estrazione_salvata or ha_estrazione_riuscita(store, identifier):
        return
    if (quota_nuova and not pol.upload_consuma_corso) or (pol.upload_consuma_corso and causa_server):
        annulla_quota_upload_fallito(base_dir, utente, resource_id=identifier)


def elabora_upload_sincrono(
    *,
    raw_bytes: bytes,
    filename: str,
    store: Any,
    base_dir: Any,
    utente: Any,
    pol: Any,
    arricchisci_fn: Any,
) -> dict[str, Any]:
    """Esegue in threadpool (2.6) validazione, ispezione, quota Base e salvataggio su Storage."""
    import tempfile
    from .account.config import is_auth_required
    from .account.quote_mensili import MonthlyQuotaReached, consuma_quota_mensile
    from .documents import extract_outline, has_digital_text, inspect_document

    identifier = store.new_id()
    tmp_path: Path | None = None
    quota_consumata = False
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix) as tf:
            tf.write(raw_bytes)
            tmp_path = Path(tf.name)

        kind, count = inspect_document(tmp_path, filename)
        verifica_ocr_upload(tmp_path, kind, count or 0)
        chapters = extract_outline(tmp_path, count) if kind == "pdf" else []
        has_digital = has_digital_text(tmp_path, count) if kind == "pdf" else (False if kind in ("image", "audio") else True)
        result = {
            "id": identifier, "name": filename, "kind": kind, "pageCount": count,
            "chapters": chapters, "hasDigitalText": has_digital,
        }
        if is_auth_required() and pol.upload_consuma_corso and utente and utente.user_id != "local":
            try:
                consuma_quota_mensile(base_dir, utente, resource_id=identifier, tipo_evento="upload_base")
                quota_consumata = True
            except MonthlyQuotaReached as limit_err:
                raise HTTPException(403, detail=limit_err.to_payload()) from limit_err

        store.save_bytes(identifier, "source", raw_bytes, kind=kind, document_id=identifier, nome_file=filename)
        store.save(identifier, "document.json", result, kind=kind, document_id=identifier, nome_file=filename)
        return arricchisci_fn(result, utente)
    except HTTPException:
        store.delete_resource(identifier)
        if quota_consumata:
            annulla_quota_upload_fallito(base_dir, utente, resource_id=identifier)
        raise
    except Exception as error:
        store.delete_resource(identifier)
        if quota_consumata:
            annulla_quota_upload_fallito(base_dir, utente, resource_id=identifier)
        logger.warning("Document upload rejected: %s", type(error).__name__)
        detail = str(error) if isinstance(error, ValueError) else "File corrotto o non leggibile."
        raise HTTPException(422, detail) from error
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
