"""Rotte HTTP asincrone per job di generazione lunghi (M10): avvio rapido, polling e cancellazione."""
from __future__ import annotations

import logging
import threading
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..account.config import is_admin_email
from ..account.corsi import consuma_rigenerazione, puo_rigenerare, salva_corso_utente
from ..account.policy import PlanPageLimitExceeded, is_admin_utente, valida_pagine_piano
from ..account.spesa_scope import scope_spesa
from ..esclusione_pagine import EsclusioneNonValida, applica_esclusione, non_lette_rimaste, registra_esclusione
from ..generation import GenerationError
from ..generation.cancellazione import chiave as chiave_annullamento, chiedi, chiesto, pulisci
from ..generation.jobs import (
    aggiorna_progresso_job,
    completa_job,
    crea_o_riusa_job,
    fallisci_job,
    ottieni_job,
)
from ..generation_routes import GenerationRequest, _generation_http_error
from ..pagine_non_lette import messaggio_blocco
from ..ripresa_generazione import cancella as cancella_ripresa
from ..routes import read_record
from ..spesa_generazione import SpesaRifiuto, genera_con_tetto, valuta
from ..storage import get_user_store

router = APIRouter()
logger = logging.getLogger("formazione_api.generation_jobs")


def _vista_job(job: dict[str, Any], *, draft: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "jobId": job["job_id"],
        "extractionId": job["extraction_id"],
        "status": job["stato"],
        "progress": {
            "completed": int(job.get("blocchi_completati") or 0),
            "total": int(job.get("blocchi_totali") or 0),
        },
        "savedChunks": int(job.get("saved_chunks") or 0),
        "draftId": job.get("draft_id"),
        "createdAt": job.get("creato_il"),
        "updatedAt": job.get("aggiornato_il"),
        "completedAt": job.get("completato_il"),
    }
    if job.get("retry_after_seconds") is not None:
        out["retryAfterSeconds"] = job["retry_after_seconds"]
    if job.get("resume_at"):
        out["resumeAt"] = job["resume_at"]
    if job.get("errore_code"):
        out["error"] = {"code": job["errore_code"], "message": job.get("errore_message") or "Generazione non riuscita."}
    if draft is not None:
        out["draft"] = draft
    return out


@router.post("/extractions/{identifier}/generate-jobs", status_code=202)
def start_generation_job(identifier: str, body: GenerationRequest, request: Request) -> dict[str, Any]:
    """Avvia (o riusa se già attivo) un job persistente di generazione asincrona (M10)."""
    store = get_user_store(request)
    extraction = read_record(store, identifier, "extraction.json")
    if not body.title.strip():
        raise HTTPException(422, {"code": "invalid_title", "message": "Inserire un titolo."})
    try:
        da_generare = applica_esclusione(extraction, body.excludePages)
    except EsclusioneNonValida as err:
        raise HTTPException(422, {"code": err.code, "message": str(err)}) from err
    if pagine := non_lette_rimaste(extraction, body.excludePages):
        raise HTTPException(422, {"code": "unread_pages", "message": messaggio_blocco(pagine), "pages": pagine})

    utente_obj = getattr(request.state, "utente", None)
    doc_total_pages = extraction.get("documentPageCount")
    pagine_effettive = {b.get("page") for b in da_generare.get("blocks", []) if isinstance(b.get("page"), int)}
    conteggio_eff = len(pagine_effettive) if pagine_effettive else extraction.get("pageCount")
    try:
        valida_pagine_piano(utente_obj, totale_pagine=doc_total_pages, pagine_selezionate=conteggio_eff)
    except PlanPageLimitExceeded as page_err:
        raise HTTPException(403, detail=page_err.to_payload()) from page_err

    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    is_admin = is_admin_utente(utente_obj)
    scope = scope_spesa(utente_obj)
    provider = getattr(request.app.state, "generation_provider", None)

    if body.restart and not is_admin_email(getattr(utente_obj, "email", None)):
        ammesso, _, max_rig = puo_rigenerare(base_dir, user_id, identifier)
        if not ammesso:
            raise HTTPException(403, {"code": "regeneration_limit_reached", "message": f"Hai esaurito le {max_rig} rigenerazioni disponibili."})

    try:
        stima = valuta(da_generare, provider, store, body.excludePages, body.restart)
    except SpesaRifiuto as rifiuto:
        raise HTTPException(rifiuto.status, {"code": rifiuto.code, "message": str(rifiuto)}) from rifiuto
    except GenerationError as err:
        raise _generation_http_error(err, is_admin=is_admin) from err

    job, reused = crea_o_riusa_job(
        base_dir,
        user_id=user_id,
        extraction_id=identifier,
        blocchi_totali=int(stima["blocchiTotali"]),
        saved_chunks=int(stima["blocchiSalvati"]),
    )
    if reused:
        return _vista_job(job)

    job_id = job["job_id"]
    draft_id = store.new_id()
    key_annullo = chiave_annullamento(user_id, identifier, "corso")
    pulisci(key_annullo)

    def _run_job() -> None:
        aggiorna_progresso_job(base_dir, job_id, blocchi_completati=int(stima["blocchiSalvati"]), stato="running")
        try:
            result = genera_con_tetto(
                da_generare,
                provider,
                store,
                draft_id,
                escluse=body.excludePages,
                ricomincia=body.restart,
                scope=scope,
                user_id=user_id,
                title=body.title.strip(),
                acknowledge_warnings=body.acknowledgeWarnings,
                questions_per_check=body.questionsPerCheck,
                exam_mode=body.examMode,
                passing_score_check=body.passingScoreCheck,
                passing_score_gate=body.passingScoreGate,
                max_attempts=body.maxAttempts,
                annullamento=lambda: chiesto(key_annullo),
                on_progress=lambda done, total: aggiorna_progresso_job(
                    base_dir, job_id, blocchi_completati=done, blocchi_totali=total, saved_chunks=done
                ),
            )
            saved_draft = {"id": draft_id, "status": "draft", "revision": 1, **registra_esclusione(result, body.excludePages)}
            saved_draft["status"] = "draft"
            store.save(draft_id, "draft.json", saved_draft)
            if body.restart:
                consuma_rigenerazione(base_dir, user_id, identifier)
            piano = getattr(utente_obj, "piano", None)
            salva_corso_utente(base_dir, user_id, draft_id, piano, tipo="corso")
            salva_corso_utente(base_dir, user_id, identifier, piano, tipo="estrazione")
            cancella_ripresa(store.root, identifier, store=store)
            completa_job(base_dir, job_id, draft_id=draft_id, blocchi_totali=int(stima["blocchiTotali"]))
        except SpesaRifiuto as rifiuto:
            fallisci_job(base_dir, job_id, code=rifiuto.code, message=str(rifiuto), saved_chunks=int(stima["blocchiSalvati"]))
        except GenerationError as err:
            http_err = _generation_http_error(err, is_admin=is_admin)
            det = http_err.detail if isinstance(http_err.detail, dict) else {"code": err.code, "message": str(err)}
            st = "cancelled" if err.code == "cancelled" else "failed"
            fallisci_job(
                base_dir,
                job_id,
                stato=st,
                code=str(det.get("code") or err.code),
                message=str(det.get("message") or str(err)),
                saved_chunks=int(det.get("savedChunks") or 0),
                retry_after_seconds=det.get("retryAfterSeconds"),
                resume_at=det.get("resumeAt"),
            )
        except Exception as exc:
            logger.exception("Async generation job failed: %s", job_id)
            fallisci_job(base_dir, job_id, code="internal_error", message=f"Errore imprevisto: {type(exc).__name__}")

    threading.Thread(target=_run_job, name=f"draft-{job_id[:12]}", daemon=True).start()
    return _vista_job(job)


@router.get("/generation/jobs/{job_id}")
def get_generation_job(job_id: str, request: Request) -> dict[str, Any]:
    """Polling leggero stato avanzamento job (isolato per utente proprietario)."""
    utente_obj = getattr(request.state, "utente", None)
    store = get_user_store(request, utente_obj)
    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    job = ottieni_job(base_dir, job_id, user_id=user_id)
    if job is None:
        raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "Job di generazione non trovato."})
    draft = None
    if job["stato"] == "completed" and job.get("draft_id"):
        draft = store.load(job["draft_id"], "draft.json")
        if isinstance(draft, dict) and not is_admin_utente(utente_obj):
            draft = {k: v for k, v in draft.items() if k != "usage"}
    return _vista_job(job, draft=draft)


@router.post("/generation/jobs/{job_id}/cancel")
def cancel_generation_job(job_id: str, request: Request) -> dict[str, Any]:
    utente_obj = getattr(request.state, "utente", None)
    store = get_user_store(request, utente_obj)
    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    job = ottieni_job(base_dir, job_id, user_id=user_id, verifica_lease_attivo=False)
    if job is None:
        raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "Job di generazione non trovato."})
    chiedi(chiave_annullamento(user_id, job["extraction_id"], "corso"))
    return {"cancelled": True, "jobId": job_id}
