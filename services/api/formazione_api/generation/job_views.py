"""Serializzazione HTTP della vista stato job di generazione asincrona."""
from __future__ import annotations

from typing import Any


def vista_job(
    job: dict[str, Any],
    *,
    draft: dict[str, Any] | None = None,
    concept_tree: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "jobId": job["job_id"],
        "jobKind": job.get("job_kind") or "course",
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
        out["error"] = {
            "code": job["errore_code"],
            "message": job.get("errore_message") or "Generazione non riuscita.",
        }
    if draft is not None:
        out["draft"] = draft
    if concept_tree is not None:
        out["conceptTree"] = concept_tree
    return out
