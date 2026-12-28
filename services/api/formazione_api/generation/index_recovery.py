"""Salvataggio bozza e recupero idempotente dell'indicizzazione corsi_utente (Bloccante D)."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Any

from ..account.corsi import consuma_rigenerazione, salva_corso_utente
from ..ripresa_generazione import cancella as cancella_ripresa

logger = logging.getLogger("formazione_api.account")

PENDING_INDEX_SUFFIX = "pending-index.json"
INDEX_WRITE_ERROR_CODE = "COURSES_INDEX_WRITE_ERROR"
INDEX_WRITE_ERROR_MESSAGE = (
    "Il corso è stato generato e salvato, ma non è stato possibile aggiornare l'elenco "
    "del tuo account. Riprova tra poco per completare il salvataggio senza rigenerare il corso."
)


class IndexWritePendingError(RuntimeError):
    """Sollevata se una delle scritture in corsi_utente fallisce dopo aver salvato draft.json."""

    def __init__(self, *, draft_id: str, message: str = INDEX_WRITE_ERROR_MESSAGE):
        super().__init__(message)
        self.code = INDEX_WRITE_ERROR_CODE
        self.draft_id = draft_id
        self.message = message

    def to_http_detail(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "draftId": self.draft_id,
            "indexPending": True,
        }


def carica_indice_pendente(store: Any, extraction_id: str) -> dict[str, Any] | None:
    """Restituisce il draft già salvato in attesa di indicizzazione, se presente e integro."""
    marker = store.load(extraction_id, PENDING_INDEX_SUFFIX)
    if not isinstance(marker, dict):
        return None
    draft_id = marker.get("draftId")
    if not isinstance(draft_id, str) or not draft_id.strip():
        return None
    draft = store.load(draft_id, "draft.json")
    if not isinstance(draft, dict) or not isinstance(draft.get("course"), dict):
        return None
    return {
        "draftId": draft_id,
        "draft": draft,
        "restart": bool(marker.get("restart", False)),
        "restartConsumed": bool(marker.get("restartConsumed", False)),
    }


def pulisci_indice_pendente(store: Any, extraction_id: str) -> None:
    try:
        store.delete(extraction_id, PENDING_INDEX_SUFFIX)
    except Exception:
        pass


def salva_bozza_e_indicizza(
    *,
    store: Any,
    base_dir: Path | str | None,
    user_id: str,
    extraction_id: str,
    draft_id: str,
    saved_draft: dict[str, Any],
    piano: str | None,
    restart: bool = False,
    restart_consumed: bool = False,
    save_draft_file: bool = True,
) -> dict[str, Any]:
    """Salva draft.json + marker pendente e completa in modo idempotente le 2 scritture corsi_utente.

    Se la 1ª o la 2ª scrittura DB fallisce, il marker pendente rimane nello storage così il retry
    successivo riprende solo l'indicizzazione sullo stesso draft_id senza nuove chiamate AI.
    """
    if save_draft_file:
        store.save(draft_id, "draft.json", saved_draft)

    marker = {
        "draftId": draft_id,
        "extractionId": extraction_id,
        "restart": bool(restart),
        "restartConsumed": bool(restart_consumed),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    store.save(extraction_id, PENDING_INDEX_SUFFIX, marker)

    try:
        if restart and not restart_consumed:
            consuma_rigenerazione(base_dir, user_id, extraction_id)
            marker["restartConsumed"] = True
            store.save(extraction_id, PENDING_INDEX_SUFFIX, marker)
        salva_corso_utente(base_dir, user_id, draft_id, piano, tipo="corso", raise_on_error=True)
        salva_corso_utente(base_dir, user_id, extraction_id, piano, tipo="estrazione", raise_on_error=True)
    except Exception as idx_err:
        logger.exception(
            "salva_bozza_e_indicizza: errore indicizzazione corsi_utente "
            "(user_id=%s, draft_id=%s, extraction_id=%s)",
            user_id,
            draft_id,
            extraction_id,
        )
        raise IndexWritePendingError(draft_id=draft_id) from idx_err

    pulisci_indice_pendente(store, extraction_id)
    cancella_ripresa(store.root, extraction_id, store=store)
    return saved_draft
