"""Validazione qualitativa dei contenuti generati (D1): rilevazione segnaposto e completezza quiz."""
from __future__ import annotations

import re
from typing import Any

from .chunks import Chunk, SourcePiece
from .errors import GenerationError

# Pattern mirati per testi segnaposto/fittizi prodotti da compilazione meccanica dello schema JSON
# (es. "Titolo slide 1.1.1", "Testo slide 1.1.1", "Lorem ipsum", "TODO", "Contenuto da inserire").
_PLACEHOLDER_INLINE_RE = re.compile(
    r"\b(?:"
    r"titolo\s+slide(?:\s+\d+(?:\.\d+)*)?|"
    r"testo\s+slide(?:\s+\d+(?:\.\d+)*)?|"
    r"contenuto\s+slide\s+\d+(?:\.\d+)*|"
    r"titolo\s+modulo\s+\d+(?:\.\d+)*|"
    r"titolo\s+lezione\s+\d+(?:\.\d+)*|"
    r"lorem\s+ipsum|"
    r"placeholder|"
    r"segnaposto|"
    r"testo\s+di\s+esempio|"
    r"contenuto\s+di\s+esempio|"
    r"titolo\s+di\s+esempio|"
    r"da\s+(?:compilare|inserire|completare)|"
    r"todo|tbd|fixme"
    r")\b|"
    r"\[\s*(?:inserire|titolo|testo|contenuto|placeholder|todo)[^\]]{0,40}\]",
    re.IGNORECASE,
)

# Pattern che valgono come segnaposto quando rappresentano l'INTERO testo del campo
_PLACEHOLDER_FULL_RE = re.compile(
    r"^(?:"
    r"(?:slide|testo|contenuto|domanda|opzione)\s+\d+(?:\.\d+)*"
    r"|titolo\s+\d+\.\d+(?:\.\d+)*"
    r"|n/?a|tbd|todo|\.{3,}|-{3,}"
    r")$",
    re.IGNORECASE,
)


def trova_segnaposto(testo: str | None) -> str | None:
    """Restituisce la formula segnaposto rilevata nel testo, oppure None se il testo è reale."""
    pulito = " ".join((testo or "").split()).strip()
    if not pulito:
        return None
    if m := _PLACEHOLDER_INLINE_RE.search(pulito):
        return m.group(0)
    if m := _PLACEHOLDER_FULL_RE.match(pulito):
        return m.group(0)
    return None


def errori_qualita_bozza_blocco(draft: Any) -> list[str]:
    """Verifica che il blocco generato (titolo, obiettivi, slide, domande) non contenga segnaposto o vuoti."""
    errori: list[str] = []
    if hit := trova_segnaposto(getattr(draft, "title", "")):
        errori.append(f"titolo modulo segnaposto («{hit}»)")
    for idx, obj in enumerate(getattr(draft, "objectives", []) or [], 1):
        if not str(obj).strip():
            errori.append(f"obiettivo {idx} vuoto")
        elif hit := trova_segnaposto(str(obj)):
            errori.append(f"obiettivo {idx} segnaposto («{hit}»)")
    slides = list(getattr(draft, "slides", []) or [])
    if len(slides) < 3:
        errori.append(f"slide insufficienti ({len(slides)}, minimo 3)")
    for idx, slide in enumerate(slides, 1):
        heading = str(getattr(slide, "heading", "") or "").strip()
        body = str(getattr(slide, "body", "") or "").strip()
        highlight = str(getattr(slide, "highlight", "") or "").strip()
        if heading and (hit := trova_segnaposto(heading)):
            errori.append(f"slide {idx} titolo segnaposto («{hit}»)")
        if body and (hit := trova_segnaposto(body)):
            errori.append(f"slide {idx} testo segnaposto («{hit}»)")
        if highlight and (hit := trova_segnaposto(highlight)):
            errori.append(f"slide {idx} evidenziazione segnaposto («{hit}»)")
    for idx, q in enumerate(getattr(draft, "questions", []) or [], 1):
        if hit := trova_segnaposto(getattr(q, "prompt", "")):
            errori.append(f"domanda {idx} segnaposto («{hit}»)")
        if hit := trova_segnaposto(getattr(q, "explanation", "")):
            errori.append(f"spiegazione domanda {idx} segnaposto («{hit}»)")
        for opt in getattr(q, "options", []) or []:
            if hit := trova_segnaposto(str(opt)):
                errori.append(f"opzione domanda {idx} segnaposto («{hit}»)")
                break
    return errori


def errori_qualita_corso(course: dict[str, Any]) -> list[str]:
    """Verifica che un corso assemblato/persistito non contenga slide, titoli o domande segnaposto."""
    errori: list[str] = []
    if hit := trova_segnaposto(course.get("title")):
        errori.append(f"titolo corso segnaposto («{hit}»)")
    for mod in course.get("modules") or []:
        if hit := trova_segnaposto(mod.get("title")):
            errori.append(f"modulo {mod.get('id')} titolo segnaposto («{hit}»)")
        for les in mod.get("lessons") or []:
            if hit := trova_segnaposto(les.get("title")):
                errori.append(f"lezione {les.get('id')} titolo segnaposto («{hit}»)")
            for sl in les.get("slides") or []:
                for campo in ("heading", "body", "highlight"):
                    val = sl.get(campo)
                    if val and (hit := trova_segnaposto(str(val))):
                        errori.append(f"slide {sl.get('id')} ({campo}) contiene segnaposto («{hit}»)")
    for q in course.get("questions") or []:
        for campo in ("prompt", "explanation"):
            val = q.get(campo)
            if val and (hit := trova_segnaposto(str(val))):
                errori.append(f"domanda {q.get('id')} ({campo}) contiene segnaposto («{hit}»)")
        for opt in q.get("options") or []:
            if hit := trova_segnaposto(opt.get("text") if isinstance(opt, dict) else str(opt)):
                errori.append(f"domanda {q.get('id')} opzione segnaposto («{hit}»)")
                break
    return errori


def e_errore_schema_400(error: BaseException) -> bool:
    """Riconosce SOLO un 400 del provider dovuto a structured output non conforme allo schema JSON."""
    if not isinstance(error, GenerationError) or error.code != "provider_error":
        return False
    causa = error.causa if isinstance(error.causa, dict) else {}
    if causa.get("statoHttp") != 400:
        return False
    testo = f"{causa.get('codice') or ''} {causa.get('messaggio') or ''} {error}".lower()
    indicatori = ("json_validate_failed", "does not match the expected schema", "jsonschema:", "failed_generation")
    return any(ind in testo for ind in indicatori)


def chunk_correttivo_schema(chunk: Chunk) -> Chunk:
    """Aggiunge una nota correttiva esplicita per schema JSON senza alterare le fonti originali."""
    nota = SourcePiece(
        chunk.pieces[0].source_id,
        0,
        0,
        "\n\n[CORREZIONE SCHEMA: ogni elemento di questions deve avere prompt non vuoto (prompt.strip() non vuoto, "
        "mai stringa vuota o soli spazi), explanation non vuota e sourceRefs non vuoti. Non inventare fonti.]\n",
    )
    return Chunk(chunk.id, chunk.pieces + (nota,))


def chunk_correttivo_qualita(chunk: Chunk, *, motivo: str, min_domande: int) -> Chunk:
    """Costruisce un chunk con istruzione correttiva per rigenerare senza segnaposto e con quiz completi."""
    nota = SourcePiece(
        chunk.pieces[0].source_id,
        0,
        0,
        f"\n\n[CORREZIONE QUALITÀ OBBLIGATORIA: la risposta precedente è stata scartata ({motivo}). "
        "Scrivi esclusivamente contenuti didattici reali tratti dal materiale fornito. "
        "VIETATI titoli o testi segnaposto (come 'Titolo slide 1.1.1', 'Testo slide 1.1.1', 'Modulo 1', 'TODO'). "
        f"Genera almeno {min_domande} domande valide, distinte e complete con opzioni e spiegazione tratte dal testo.]\n",
    )
    return Chunk(chunk.id, chunk.pieces + (nota,))
