"""Validazione qualitativa dei contenuti generati (D1): rilevazione segnaposto e completezza quiz."""
from __future__ import annotations

import re
from typing import Any

from .chunks import Chunk, SourcePiece
from .errors import GenerationError

QUALITY_RULES_VERSION = 2

# Pattern mirati per testi segnaposto/fittizi prodotti da compilazione meccanica dello schema JSON
# (es. "Titolo slide 1.1.1", "Testo slide 1.1.1", "Frase con lo spazio...", "Lorem ipsum", "TODO").
_PLACEHOLDER_INLINE_RE = re.compile(
    r"\b(?:"
    r"titolo\s+slide(?:\s+\d+(?:\.\d+)*)?|"
    r"testo\s+slide(?:\s+\d+(?:\.\d+)*)?|"
    r"contenuto\s+slide\s+\d+(?:\.\d+)*|"
    r"titolo\s+modulo\s+\d+(?:\.\d+)*|"
    r"titolo\s+lezione\s+\d+(?:\.\d+)*|"
    r"frase\s+con\s+lo\s+spazio(?:\s+_+)?(?:\s+\d+(?:\.\d+)*)?|"
    r"frase\s+con\s+l['’]errore(?:\s+\d+(?:\.\d+)*)?|"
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

# Pattern segnaposto su intero campo o singola riga (include numerazioni x.y e sospensioni '...'/…).
# Non cattura contenuti reali come "Spiegazione del ciclo dell'acqua" o "Quale risposta descrive...".
_PLACEHOLDER_FULL_RE = re.compile(
    r"^(?:"
    r"(?:slide|testo|contenuto|domanda|opzione|risposta|motivazione|spiegazione|affermazione|"
    r"consegna|situazione|parte\s+sbagliata|termine\s+abbinato|domanda\s+sulla\s+situazione)"
    r"\s+\d+(?:\.\d+)*(?:\s*\(facoltativa\))?(?:\s*(?:\.{3,}|…))?"
    r"|(?:domanda|affermazione|consegna|frase\s+con\s+lo\s+spazio|frase\s+con\s+l['’]errore|"
    r"risposta|motivazione|spiegazione|situazione|parte\s+sbagliata|termine\s+abbinato|"
    r"titolo\s+slide|testo\s+slide)\s*(?:\.{3,}|…)"
    r"|titolo\s+\d+\.\d+(?:\.\d+)*"
    r"|n/?a|tbd|todo|\.{3,}|…|-{3,}"
    r")$",
    re.IGNORECASE,
)


def trova_segnaposto(testo: str | None) -> str | None:
    """Restituisce la formula segnaposto rilevata nel testo (anche multilinea), oppure None se reale."""
    raw = str(testo or "")
    pulito = " ".join(raw.split()).strip()
    if not pulito:
        return None
    if m := _PLACEHOLDER_INLINE_RE.search(pulito):
        return m.group(0)
    if m := _PLACEHOLDER_FULL_RE.match(pulito):
        return m.group(0)
    if "\n" in raw or "\r" in raw:
        for riga in raw.splitlines():
            riga_pulita = " ".join(riga.split()).strip()
            if not riga_pulita:
                continue
            if m := _PLACEHOLDER_INLINE_RE.search(riga_pulita):
                return m.group(0)
            if m := _PLACEHOLDER_FULL_RE.match(riga_pulita):
                return m.group(0)
    return None


def _controlla_domanda_comune(
    errori: list[str],
    *,
    etichetta: str,
    kind: str,
    prompt: str,
    explanation: str,
    situation: str,
    sentence: str,
    wrong: str,
    opzioni: list[str],
    motivazioni: list[str],
    termini_coppia: list[str],
    in_bozza: bool,
) -> None:
    if not prompt.strip():
        if not in_bozza:
            errori.append(f"{etichetta} testo domanda vuoto")
    elif hit := trova_segnaposto(prompt):
        errori.append(f"{etichetta} segnaposto («{hit}»)")

    if not explanation.strip():
        if not in_bozza:
            errori.append(f"{etichetta} spiegazione vuota")
    elif hit := trova_segnaposto(explanation):
        errori.append(f"{etichetta} spiegazione segnaposto («{hit}»)")

    if kind == "scenario":
        if not situation.strip():
            if not in_bozza:
                errori.append(f"{etichetta} situazione obbligatoria vuota")
        elif hit := trova_segnaposto(situation):
            errori.append(f"{etichetta} situazione segnaposto («{hit}»)")
    elif situation.strip() and (hit := trova_segnaposto(situation)):
        errori.append(f"{etichetta} situazione segnaposto («{hit}»)")

    if kind == "correctStatement":
        if not sentence.strip():
            if not in_bozza:
                errori.append(f"{etichetta} frase con errore obbligatoria vuota")
        elif hit := trova_segnaposto(sentence):
            errori.append(f"{etichetta} frase segnaposto («{hit}»)")
        if not wrong.strip():
            if not in_bozza:
                errori.append(f"{etichetta} parte sbagliata obbligatoria vuota")
        elif hit := trova_segnaposto(wrong):
            errori.append(f"{etichetta} parte sbagliata segnaposto («{hit}»)")
    else:
        if sentence.strip() and (hit := trova_segnaposto(sentence)):
            errori.append(f"{etichetta} frase segnaposto («{hit}»)")
        if wrong.strip() and (hit := trova_segnaposto(wrong)):
            errori.append(f"{etichetta} parte sbagliata segnaposto («{hit}»)")

    if kind == "matching":
        validi = [t for t in termini_coppia if t.strip()]
        if not in_bozza and len(validi) < 2:
            errori.append(f"{etichetta} termini di abbinamento obbligatori mancanti o vuoti")
        for term in termini_coppia:
            if term.strip() and (hit := trova_segnaposto(term)):
                errori.append(f"{etichetta} termine abbinato segnaposto («{hit}»)")
                break
    else:
        for term in termini_coppia:
            if term.strip() and (hit := trova_segnaposto(term)):
                errori.append(f"{etichetta} termine abbinato segnaposto («{hit}»)")
                break

    # In QuestionDraft gli errori di forma (opzioni vuote/<2) sono scartati per-domanda in _valuta_domande;
    # nel corso assemblato/persistito nessuna domanda con opzioni insufficienti può passare.
    if not in_bozza and len([o for o in opzioni if o.strip()]) < 2:
        errori.append(f"{etichetta} opzioni insufficienti o vuote")
    for opt in opzioni:
        if opt.strip() and (hit := trova_segnaposto(opt)):
            errori.append(f"{etichetta} opzione segnaposto («{hit}»)")
            break
    for rat in motivazioni:
        if rat.strip() and (hit := trova_segnaposto(rat)):
            errori.append(f"{etichetta} motivazione segnaposto («{hit}»)")
            break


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
        _controlla_domanda_comune(
            errori,
            etichetta=f"domanda {idx}",
            kind=str(getattr(q, "kind", "") or ""),
            prompt=str(getattr(q, "prompt", "") or ""),
            explanation=str(getattr(q, "explanation", "") or ""),
            situation=str(getattr(q, "situation", "") or ""),
            sentence=str(getattr(q, "sentence", "") or ""),
            wrong=str(getattr(q, "wrong", "") or ""),
            opzioni=[str(o or "") for o in (getattr(q, "options", []) or [])],
            motivazioni=[str(r or "") for r in (getattr(q, "rationales", []) or [])],
            termini_coppia=[str(t or "") for t in (getattr(q, "pairTerms", []) or [])],
            in_bozza=True,
        )
    return errori


def errori_qualita_corso(course: dict[str, Any]) -> list[str]:
    """Verifica che un corso assemblato/persistito non contenga slide, titoli o domande segnaposto/vuoti."""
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
                sid = sl.get("id")
                heading = str(sl.get("heading") or "")
                body = str(sl.get("body") or "")
                highlight = str(sl.get("highlight") or "")
                if not heading.strip():
                    errori.append(f"slide {sid} titolo vuoto")
                elif hit := trova_segnaposto(heading):
                    errori.append(f"slide {sid} (heading) contiene segnaposto («{hit}»)")
                if not body.strip():
                    errori.append(f"slide {sid} testo vuoto")
                elif hit := trova_segnaposto(body):
                    errori.append(f"slide {sid} (body) contiene segnaposto («{hit}»)")
                if highlight.strip() and (hit := trova_segnaposto(highlight)):
                    errori.append(f"slide {sid} (highlight) contiene segnaposto («{hit}»)")
    for q in course.get("questions") or []:
        opzioni_raw = q.get("options") or []
        opzioni = [str(o.get("text") if isinstance(o, dict) else o or "") for o in opzioni_raw]
        motivazioni = [str(o.get("rationale") or "") for o in opzioni_raw if isinstance(o, dict)]
        pairs = [str(p.get("left") or "") for p in (q.get("pairs") or []) if isinstance(p, dict)]
        _controlla_domanda_comune(
            errori,
            etichetta=f"domanda {q.get('id')}",
            kind=str(q.get("kind") or ""),
            prompt=str(q.get("prompt") or ""),
            explanation=str(q.get("explanation") or ""),
            situation=str(q.get("situation") or ""),
            sentence=str(q.get("sentence") or ""),
            wrong=str(q.get("wrong") or ""),
            opzioni=opzioni,
            motivazioni=motivazioni,
            termini_coppia=pairs,
            in_bozza=False,
        )
    return errori


def errori_qualita_voce_blocco(voce: dict[str, Any], *, min_domande: int = 1) -> list[str]:
    """Rivalida una voce di checkpoint ripresa da disco/storage prima di riutilizzarla."""
    modulo = voce.get("modulo") if isinstance(voce, dict) else None
    domande = voce.get("domande") if isinstance(voce, dict) else None
    if not isinstance(modulo, dict) or not isinstance(domande, list):
        return ["checkpoint blocco incompleto o malformato"]
    errori = errori_qualita_corso({"title": "", "modules": [modulo], "questions": domande})
    for idx, obj in enumerate(voce.get("obiettivi") or [], 1):
        if hit := trova_segnaposto(str(obj)):
            errori.append(f"obiettivo {idx} segnaposto («{hit}»)")
    if len(domande) < max(1, min_domande):
        errori.append(f"checkpoint con {len(domande)} domande valide su {min_domande} richieste")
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
        "VIETATI titoli, domande, opzioni o spiegazioni segnaposto (come 'Titolo slide 1.1.1', 'Testo slide 1.1.1', "
        "'Domanda 1', 'Risposta 1.1', 'Spiegazione...', 'Affermazione...', 'Consegna...'). "
        f"Genera almeno {min_domande} domande valide, distinte e complete con opzioni e spiegazione tratte dal testo.]\n",
    )
    return Chunk(chunk.id, chunk.pieces + (nota,))
