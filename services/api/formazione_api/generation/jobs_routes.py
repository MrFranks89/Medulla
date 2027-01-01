"""Rotte HTTP asincrone per job di generazione lunghi (M10): avvio rapido, polling e cancellazione."""
from __future__ import annotations

import logging
import threading
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..account.config import is_admin_email
from ..account.corsi import puo_rigenerare
from ..account.policy import PlanPageLimitExceeded, is_admin_utente, richiedi_permesso, valida_pagine_piano
from ..account.spesa_scope import scope_spesa
from ..editing_routes import arricchisci_stato_qualita_bozza
from ..esclusione_pagine import EsclusioneNonValida, applica_esclusione, non_lette_rimaste, registra_esclusione
from ..generation import GenerationError
from ..generation.cancellazione import chiave as chiave_annullamento, chiedi, chiesto, pulisci
from ..generation.index_recovery import (
    IndexWritePendingError,
    carica_indice_pendente,
    pulisci_indice_pendente,
    salva_bozza_e_indicizza,
)
from ..generation.jobs import (
    aggiorna_progresso_job,
    completa_job,
    crea_o_riusa_job,
    fallisci_job,
    imposta_waiting_retry_job,
    ottieni_job,
    ottieni_job_attivo,
)
from ..generation.job_liveness import mantieni_job_vivo
from ..generation.job_queue import rimuovi_dalla_coda, turno_coda_generazione
from ..generation.job_views import vista_job as _vista_job
from ..generation_routes import ConceptTreeRequest, GenerationRequest, _generation_http_error
from ..pagine_non_lette import messaggio_blocco
from ..ripresa_generazione import cancella as cancella_ripresa
from ..routes import read_record
from ..spesa_generazione import GENERAZIONE_IN_CORSO, SpesaRifiuto, genera_con_tetto, genera_mappa_con_tetto, valuta
from ..spesa_mappa import valuta_mappa
from ..storage import get_user_store

router = APIRouter()
logger = logging.getLogger("formazione_api.generation_jobs")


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
    if doc_total_pages is None and isinstance(extraction.get("documentId"), str):
        doc_rec = store.load(extraction["documentId"], "document.json")
        doc_total_pages = doc_rec.get("pageCount") if isinstance(doc_rec, dict) else None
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
    piano = getattr(utente_obj, "piano", None)
    provider = getattr(request.app.state, "generation_provider", None)

    if body.restart:
        pulisci_indice_pendente(store, identifier)
    elif pending_idx := carica_indice_pendente(store, identifier):
        try:
            recovered = salva_bozza_e_indicizza(
                store=store,
                base_dir=base_dir,
                user_id=user_id,
                extraction_id=identifier,
                draft_id=pending_idx["draftId"],
                saved_draft=pending_idx["draft"],
                piano=piano,
                restart=pending_idx["restart"],
                restart_consumed=pending_idx["restartConsumed"],
                save_draft_file=False,
            )
        except IndexWritePendingError as idx_err:
            raise HTTPException(503, idx_err.to_http_detail()) from idx_err
        tot_mod = len((recovered.get("course") or {}).get("modules") or []) or 1
        job_rec, _ = crea_o_riusa_job(
            base_dir, user_id=user_id, extraction_id=identifier, blocchi_totali=tot_mod, saved_chunks=tot_mod
        )
        completa_job(base_dir, job_rec["job_id"], draft_id=pending_idx["draftId"], blocchi_totali=tot_mod)
        done_job = ottieni_job(base_dir, job_rec["job_id"], user_id=user_id, verifica_lease_attivo=False) or job_rec
        if not is_admin:
            recovered = {k: v for k, v in recovered.items() if k != "usage"}
        return _vista_job(done_job, draft=recovered)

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
        with mantieni_job_vivo(base_dir, job_id):
            with turno_coda_generazione(
                job_id=job_id,
                db_target=base_dir,
                user_id=user_id,
                annullamento=lambda: chiesto(key_annullo),
                lock_occupato=GENERAZIONE_IN_CORSO.locked,
            ) as turno_ok:
                if not turno_ok:
                    fallisci_job(base_dir, job_id, stato="cancelled", code="cancelled", message="Generazione annullata dall'utente.", saved_chunks=int(stima["blocchiSalvati"]))
                    return
                aggiorna_progresso_job(base_dir, job_id, blocchi_completati=int(stima["blocchiSalvati"]), stato="running")
                try:
                    result = genera_con_tetto(
                        da_generare, provider, store, draft_id,
                        escluse=body.excludePages, ricomincia=body.restart, scope=scope, user_id=user_id,
                        title=body.title.strip(), acknowledge_warnings=body.acknowledgeWarnings,
                        questions_per_check=body.questionsPerCheck, exam_mode=body.examMode,
                        passing_score_check=body.passingScoreCheck, passing_score_gate=body.passingScoreGate,
                        max_attempts=body.maxAttempts, annullamento=lambda: chiesto(key_annullo),
                        on_progress=lambda done, total: aggiorna_progresso_job(
                            base_dir, job_id, blocchi_completati=done, blocchi_totali=total, saved_chunks=done
                        ),
                        on_waiting_retry=lambda wait_s, res_at: imposta_waiting_retry_job(
                            base_dir, job_id, retry_after_seconds=wait_s, resume_at=res_at
                        ),
                    )
                    saved_draft = arricchisci_stato_qualita_bozza({"id": draft_id, "status": "draft", "revision": 1, **registra_esclusione(result, body.excludePages)})
                    saved_draft["status"] = "draft"
                    salva_bozza_e_indicizza(
                        store=store, base_dir=base_dir, user_id=user_id, extraction_id=identifier,
                        draft_id=draft_id, saved_draft=saved_draft, piano=piano, restart=body.restart,
                    )
                    completa_job(base_dir, job_id, draft_id=draft_id, blocchi_totali=int(stima["blocchiTotali"]))
                except IndexWritePendingError as idx_err:
                    fallisci_job(base_dir, job_id, code=idx_err.code, message=idx_err.message, saved_chunks=int(stima["blocchiTotali"]), draft_id=idx_err.draft_id)
                except SpesaRifiuto as rifiuto:
                    fallisci_job(base_dir, job_id, code=rifiuto.code, message=str(rifiuto), saved_chunks=int(stima["blocchiSalvati"]))
                except GenerationError as err:
                    http_err = _generation_http_error(err, is_admin=is_admin)
                    det = http_err.detail if isinstance(http_err.detail, dict) else {"code": err.code, "message": str(err)}
                    st = "cancelled" if err.code == "cancelled" else "failed"
                    fallisci_job(
                        base_dir, job_id, stato=st, code=str(det.get("code") or err.code),
                        message=str(det.get("message") or str(err)), saved_chunks=int(det.get("savedChunks") or 0),
                        retry_after_seconds=det.get("retryAfterSeconds"), resume_at=det.get("resumeAt"),
                    )
                except Exception as exc:
                    logger.exception("Async generation job failed: %s", job_id)
                    fallisci_job(base_dir, job_id, code="internal_error", message=f"Errore imprevisto: {type(exc).__name__}")

    threading.Thread(target=_run_job, name=f"draft-{job_id[:12]}", daemon=True).start()
    return _vista_job(job)


@router.post("/extractions/{identifier}/concept-tree-jobs", status_code=202)
def start_concept_tree_job(
    identifier: str,
    request: Request,
    body: ConceptTreeRequest | None = None,
) -> dict[str, Any]:
    """Avvia (o riusa se già attivo) un job persistente per la mappa concettuale."""
    utente_obj = getattr(request.state, "utente", None)
    richiedi_permesso(utente_obj, "mappa_concettuale")
    store = get_user_store(request, utente_obj)
    extraction = read_record(store, identifier, "extraction.json")
    exclude_pages = body.excludePages if body is not None else []
    try:
        applica_esclusione(extraction, exclude_pages)
    except EsclusioneNonValida as err:
        raise HTTPException(422, {"code": err.code, "message": str(err)}) from err

    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    is_admin = is_admin_utente(utente_obj)
    scope = scope_spesa(utente_obj)
    provider = getattr(request.app.state, "concept_provider", None)
    if provider is None:
        gen_p = getattr(request.app.state, "generation_provider", None)
        if gen_p is not None and hasattr(gen_p, "concept_tree"):
            provider = gen_p

    try:
        stima = valuta_mappa(extraction, provider, store, escluse=exclude_pages, scope=scope)
    except SpesaRifiuto as rifiuto:
        raise HTTPException(rifiuto.status, {"code": rifiuto.code, "message": str(rifiuto)}) from rifiuto
    except GenerationError as err:
        raise _generation_http_error(err, is_admin=is_admin) from err

    tot = len(stima["chunks"])
    saved = tot - len(stima["chunks_da_generare"])
    job, reused = crea_o_riusa_job(
        base_dir,
        user_id=user_id,
        extraction_id=identifier,
        blocchi_totali=tot,
        saved_chunks=saved,
        job_kind="concept_tree",
    )
    if reused:
        return _vista_job(job)

    job_id = job["job_id"]
    key_annullo = chiave_annullamento(user_id, identifier, "mappa")
    pulisci(key_annullo)

    def _run_map_job() -> None:
        latest_saved = [saved]
        with mantieni_job_vivo(base_dir, job_id):
            with turno_coda_generazione(
                job_id=job_id,
                db_target=base_dir,
                user_id=user_id,
                annullamento=lambda: chiesto(key_annullo),
                lock_occupato=GENERAZIONE_IN_CORSO.locked,
            ) as turno_ok:
                if not turno_ok:
                    fallisci_job(base_dir, job_id, stato="cancelled", code="cancelled", message="Generazione annullata dall'utente.", saved_chunks=latest_saved[0])
                    return
                aggiorna_progresso_job(base_dir, job_id, blocchi_completati=saved, stato="running")

                def _on_map_progress(done: int, total: int) -> None:
                    latest_saved[0] = done
                    aggiorna_progresso_job(base_dir, job_id, blocchi_completati=done, blocchi_totali=total, saved_chunks=done)

                try:
                    genera_mappa_con_tetto(
                        extraction, provider, store, corsa_id=job_id, escluse=exclude_pages,
                        scope=scope, user_id=user_id, annullamento=lambda: chiesto(key_annullo),
                        on_progress=_on_map_progress,
                        on_waiting_retry=lambda wait_s, res_at: imposta_waiting_retry_job(
                            base_dir, job_id, retry_after_seconds=wait_s, resume_at=res_at, saved_chunks=latest_saved[0]
                        ),
                    )
                    completa_job(base_dir, job_id, draft_id=identifier, blocchi_totali=tot)
                except SpesaRifiuto as rifiuto:
                    fallisci_job(base_dir, job_id, code=rifiuto.code, message=str(rifiuto), saved_chunks=latest_saved[0])
                except GenerationError as err:
                    http_err = _generation_http_error(err, is_admin=is_admin)
                    det = http_err.detail if isinstance(http_err.detail, dict) else {"code": err.code, "message": str(err)}
                    st = "cancelled" if err.code == "cancelled" else "failed"
                    fallisci_job(
                        base_dir, job_id, stato=st, code=str(det.get("code") or err.code),
                        message=str(det.get("message") or str(err)), saved_chunks=latest_saved[0],
                        retry_after_seconds=det.get("retryAfterSeconds"), resume_at=det.get("resumeAt"),
                    )
                except Exception as exc:
                    logger.exception("Async concept-tree job failed: %s", job_id)
                    fallisci_job(base_dir, job_id, code="internal_error", message=f"Errore imprevisto: {type(exc).__name__}")

    threading.Thread(target=_run_map_job, name=f"map-{job_id[:12]}", daemon=True).start()
    return _vista_job(job)


@router.get("/extractions/{identifier}/active-job")
def get_active_job(
    identifier: str,
    request: Request,
    jobKind: str = Query(default="course"),
) -> dict[str, Any]:
    """Ritorna l'eventuale job attivo (queued/running/waiting_retry) per ripresa dopo refresh."""
    utente_obj = getattr(request.state, "utente", None)
    store = get_user_store(request, utente_obj)
    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    kind = "concept_tree" if jobKind == "concept_tree" else "course"
    job = ottieni_job_attivo(base_dir, user_id=user_id, extraction_id=identifier, job_kind=kind)
    if job is None:
        return {"active": False, "job": None}
    return {"active": True, "job": _vista_job(job)}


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
    concept_tree = None
    if job["stato"] == "completed":
        if (job.get("job_kind") or "course") == "concept_tree":
            rec = store.load(job["extraction_id"], "concept-tree.json")
            if isinstance(rec, dict):
                tree = rec.get("tree") if isinstance(rec.get("tree"), dict) else {}
                concept_tree = {
                    **tree,
                    "complete": rec.get("complete", True),
                    "treeHash": rec.get("treeHash", ""),
                    "warnings": rec.get("warnings", []),
                }
        elif job.get("draft_id"):
            draft = store.load(job["draft_id"], "draft.json")
            if isinstance(draft, dict):
                draft = arricchisci_stato_qualita_bozza(draft)
                if not is_admin_utente(utente_obj):
                    draft = {k: v for k, v in draft.items() if k != "usage"}
    return _vista_job(job, draft=draft, concept_tree=concept_tree)


@router.post("/generation/jobs/{job_id}/cancel")
def cancel_generation_job(job_id: str, request: Request) -> dict[str, Any]:
    utente_obj = getattr(request.state, "utente", None)
    store = get_user_store(request, utente_obj)
    base_dir = getattr(store, "base_root", None)
    user_id = getattr(utente_obj, "user_id", None) or "local"
    job = ottieni_job(base_dir, job_id, user_id=user_id, verifica_lease_attivo=False)
    if job is None:
        raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "Job di generazione non trovato."})
    kind_key = "mappa" if (job.get("job_kind") or "course") == "concept_tree" else "corso"
    chiedi(chiave_annullamento(user_id, job["extraction_id"], kind_key))
    fallisci_job(
        base_dir,
        job_id,
        stato="cancelled",
        code="cancelled",
        message="Generazione annullata dall'utente.",
        saved_chunks=int(job.get("saved_chunks") or 0),
    )
    rimuovi_dalla_coda(job_id)
    updated = ottieni_job(base_dir, job_id, user_id=user_id, verifica_lease_attivo=False) or job
    return {"cancelled": True, "jobId": job_id, "status": updated["stato"]}
