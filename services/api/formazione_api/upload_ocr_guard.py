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
