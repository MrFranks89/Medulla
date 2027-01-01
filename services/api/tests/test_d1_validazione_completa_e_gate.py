"""Test TDD D1 (1 gennaio 2027): validazione completa contenuti, checkpoint, gate pubblicazione e /health.

Riproduce fedelmente il payload del collaudo reale (corso 8a0a582b... sul ciclo dell'acqua)
senza alcuna chiamata AI reale.
"""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from formazione_api.generation import GenerationError, generate
from formazione_api.generation.chunks import plan_chunks
from formazione_api.generation.models import ModuleDraft
from formazione_api.generation.qualita_contenuto import (
    errori_qualita_bozza_blocco,
    errori_qualita_corso,
    trova_segnaposto,
)
from formazione_api.main import create_app
from formazione_api.ripresa_generazione import Ripresa, impronta_comune
from bozze_di_prova import bozza
from test_generation import FakeProvider, extraction


def _slide_ciclo_acqua(refs: list[str]) -> list[dict]:
    return [
        dict(
            heading="Evaporazione e traspirazione",
            body="Il calore solare trasforma l'acqua liquida di mari e fiumi in vapore acqueo che sale nell'atmosfera.",
            highlight="Energia solare come motore del ciclo",
            sourceRefs=refs,
        ),
        dict(
            heading="Condensazione e formazione delle nubi",
            body="Salendo in quota il vapore si raffredda e condensa attorno ai nuclei di condensazione formando le nuvole.",
            highlight="Raffreddamento adiabatico",
            sourceRefs=refs,
        ),
        dict(
            heading="Precipitazioni e infiltrazione",
            body="Quando le gocce diventano troppo pesanti cadono al suolo come pioggia o neve e alimentano le falde acquifere.",
            highlight="",
            sourceRefs=refs,
        ),
    ]


def _domande_ciclo_acqua_valide(refs: list[str]) -> list[dict]:
    """Contenuti realistici che contengono parole come 'Spiegazione', 'risposta', 'affermazione', 'motivazione'."""
    return [
        bozza(
            kind="single",
            prompt="Quale risposta descrive correttamente il ruolo del sole nel ciclo dell'acqua?",
            options=["Fornisce l'energia che attiva l'evaporazione", "Congela permanentemente gli oceani"],
            rationales=["Esatto: la radiazione solare riscalda le superfici idriche.", ""],
            correctIndex=0,
            explanation="Spiegazione del ciclo dell'acqua: la radiazione solare riscalda le acque superficiali favorendo l'evaporazione.",
            sourceRefs=refs,
            difficulty="base",
        ),
        bozza(
            kind="truefalse",
            prompt="Questa affermazione descrive la condensazione: il vapore raffreddandosi forma goccioline liquide.",
            correct=True,
            explanation="Motivazione scientifica: al diminuire della temperatura il vapore acqueo raggiunge il punto di rugiada.",
            sourceRefs=refs,
            difficulty="base",
        ),
        bozza(
            kind="scenario",
            situation="Durante un pomeriggio estivo molto caldo un lago montano perde parte del proprio volume superficiale.",
            prompt="Quale fase del ciclo dell'acqua prevale in questa situazione?",
            options=["Evaporazione", "Infiltrazione profonda"],
            rationales=["", ""],
            correctIndex=0,
            explanation="Spiegazione del fenomeno: le alte temperature accelerano il passaggio dallo stato liquido a quello aeriforme.",
            sourceRefs=refs,
            difficulty="medio",
        ),
        bozza(
            kind="correctStatement",
            prompt="Individua e sostituisci la parte inesatta nella frase sulla condensazione.",
            sentence="Durante la condensazione il vapore acqueo si trasforma in ghiaccio solido a livello del mare.",
            wrong="ghiaccio solido",
            options=["goccioline liquide", "gas nobile"],
            rationales=["", ""],
            correctIndex=0,
            explanation="Spiegazione: la condensazione trasforma il vapore in micro-goccioline d'acqua liquida.",
            sourceRefs=refs,
            difficulty="medio",
        ),
        bozza(
            kind="matching",
            prompt="Abbina ciascuna fase del ciclo dell'acqua al processo fisico corrispondente.",
            pairTerms=["Evaporazione", "Condensazione", "Precipitazione"],
            options=["Passaggio da liquido a vapore", "Formazione di nuvole", "Caduta di acqua al suolo"],
            rationales=["", "", ""],
            explanation="Spiegazione: ogni fase rappresenta una transizione di stato o un trasferimento gravitazionale.",
            sourceRefs=refs,
            difficulty="base",
        ),
    ]


def test_1_placeholder_separati_e_combinati_con_newline():
    for testo in (
        "Titolo slide 1.1.1",
        "Testo slide 1.1.5",
        "Titolo\nslide 1.1.1",
        "Titolo slide 1.1.1\nTesto slide 1.1.1",
        "Domanda 1\nRisposta 1.1",
        "Affermazione…",
        "Affermazione...",
        "Frase con lo spazio…",
        "Frase con lo spazio ___ 3",
        "Consegna…",
        "Consegna 4",
        "Risposta 1.2",
        "Risposta 10.4",
        "Motivazione…",
        "Motivazione 2.1 (facoltativa)",
        "Spiegazione…",
        "Spiegazione 7",
        "Situazione 3",
        "Parte sbagliata 4",
        "Termine abbinato 5.2",
    ):
        assert trova_segnaposto(testo) is not None, f"Segnaposto non rilevato: {testo!r}"


def test_2_e_3_dieci_domande_segnaposto_e_tutti_i_tipi_con_campi_fittizi():
    refs = ["b1"]
    draft = ModuleDraft(
        title="Il ciclo dell’acqua: Evaporazione, traspirazione e condensazione",
        objectives=["Comprendere il ciclo dell'acqua"],
        slides=[
            dict(heading="Evaporazione reale", body="Testo reale sull'evaporazione marina.", highlight="", sourceRefs=refs),
            dict(heading="Condensazione reale", body="Testo reale sulla condensazione in quota.", highlight="", sourceRefs=refs),
            dict(heading="Precipitazione reale", body="Testo reale sulle precipitazioni.", highlight="", sourceRefs=refs),
        ],
        questions=[
            bozza(kind="single", prompt="Domanda 1", options=["Risposta 1.1", "Risposta 1.2"], rationales=["Motivazione 1.1", ""], correctIndex=0, explanation="Spiegazione 1", sourceRefs=refs, difficulty="base"),
            bozza(kind="truefalse", prompt="Affermazione…", correct=True, explanation="Spiegazione…", sourceRefs=refs, difficulty="base"),
            bozza(kind="fillblank", prompt="Frase con lo spazio…", options=["Risposta 3.1", "Risposta 3.2"], rationales=["", ""], correctIndex=0, explanation="Spiegazione 3", sourceRefs=refs, difficulty="base"),
            bozza(kind="scenario", situation="Situazione 4", prompt="Consegna…", options=["Risposta 4.1", "Risposta 4.2"], rationales=["Motivazione…", ""], correctIndex=0, explanation="Spiegazione 4", sourceRefs=refs, difficulty="base"),
            bozza(kind="correctStatement", prompt="Consegna 5", sentence="Frase con l'errore 5", wrong="Parte sbagliata 5", options=["Risposta 5.1", "Risposta 5.2"], rationales=["", ""], correctIndex=0, explanation="Spiegazione 5", sourceRefs=refs, difficulty="base"),
            bozza(kind="matching", prompt="Consegna 6", pairTerms=["Termine abbinato 6.1", "Termine abbinato 6.2"], options=["Risposta 6.1", "Risposta 6.2"], rationales=["", ""], explanation="Spiegazione 6", sourceRefs=refs, difficulty="base"),
        ],
    )
    errori = errori_qualita_bozza_blocco(draft)
    testo_err = " | ".join(errori).lower()
    assert len(errori) >= 6, errori
    for parola in ("domanda", "affermazione", "frase", "situazione", "spiegazione", "risposta", "motivazione", "termine"):
        assert parola in testo_err, f"Manca rilevazione per {parola} in: {errori}"


def test_4_e_5_campi_obbligatori_vuoti_vs_neutri_e_contenuto_realistico_senza_falsi_positivi():
    refs = ["b1"]
    # Contenuto realistico con parole 'Spiegazione', 'risposta', 'affermazione', 'Motivazione' e campi neutri vuoti -> 0 errori!
    draft_valido = ModuleDraft(
        title="Il ciclo dell'acqua",
        objectives=["Comprendere evaporazione, condensazione e precipitazioni"],
        slides=_slide_ciclo_acqua(refs),
        questions=_domande_ciclo_acqua_valide(refs),
    )
    assert errori_qualita_bozza_blocco(draft_valido) == []

    # Campi obbligatori mancanti/vuoti nel corso assemblato -> segnalati chiaramente
    corso_vuoti = {
        "title": "Ciclo dell'acqua",
        "modules": [{
            "id": "module-1",
            "title": "Modulo reale",
            "lessons": [{
                "id": "lesson-1",
                "title": "Lezione reale",
                "slides": [{"id": "s1", "heading": "   ", "body": "", "highlight": ""}],
            }],
        }],
        "questions": [
            {"id": "q1", "kind": "scenario", "situation": "   ", "prompt": "Domanda reale?", "options": [{"id": "o1", "text": "A"}, {"id": "o2", "text": "B"}], "explanation": "Spiegazione reale."},
            {"id": "q2", "kind": "correctStatement", "sentence": "", "wrong": "", "prompt": "Correggi la frase.", "options": [{"id": "o1", "text": "A"}, {"id": "o2", "text": "B"}], "explanation": "Spiegazione reale."},
            {"id": "q3", "kind": "matching", "pairs": [], "prompt": "Abbina i termini.", "options": [{"id": "o1", "text": "A"}, {"id": "o2", "text": "B"}], "explanation": "Spiegazione reale."},
        ],
    }
    err_vuoti = errori_qualita_corso(corso_vuoti)
    assert len(err_vuoti) >= 4, err_vuoti


def test_6_checkpoint_precedente_o_corrotto_non_riutilizzato_e_blocco_valido_conservato(tmp_path: Path):
    # Due blocchi: blocco 1 valido, blocco 2 con segnaposto -> conserva solo blocco 1 e riprende senza duplicazioni
    ext = extraction(2, text="Il ciclo dell'acqua include evaporazione marina e condensazione.")
    chunks = plan_chunks(ext["blocks"], max_chars=70)
    assert len(chunks) == 2

    # A) Simula un checkpoint precedente corrotto (con segnaposto) avente la STESSA impronta del chunk 1:
    # deve essere rivalidato e scartato, NON riutilizzato come pronto!
    comune = impronta_comune("anthropic", "claude-haiku-5-5", None, [])
    rip = Ripresa(tmp_path, ext["id"], comune, chunks)
    voce_corrotta = {
        "chunkId": chunks[0].id,
        "modulo": {
            "id": "module-1",
            "title": "Modulo 1",
            "lessons": [{"id": "lesson-1", "title": "Lezione", "slides": [{"id": "s1", "heading": "Titolo slide 1.1.1", "body": "Testo slide 1.1.1", "sourceRefs": [chunks[0].pieces[0].source_id]}], "questionIds": ["question-1-1", "question-1-2"]}],
            "exam": {"id": "exam-1", "questionIds": ["question-1-1", "question-1-2"], "mode": "practice", "passingScore": 2, "maxAttempts": None},
        },
        "domande": [
            {"id": "question-1-1", "moduleId": "module-1", "lessonId": "lesson-1", "kind": "single", "prompt": "Domanda 1", "options": [{"id": "option-0", "text": "Risposta 1.1"}, {"id": "option-1", "text": "Risposta 1.2"}], "correctOptionId": "option-0", "explanation": "Spiegazione 1", "sourceRefs": [chunks[0].pieces[0].source_id]},
            {"id": "question-1-2", "moduleId": "module-1", "lessonId": "lesson-1", "kind": "single", "prompt": "Domanda 2", "options": [{"id": "option-0", "text": "Risposta 2.1"}, {"id": "option-1", "text": "Risposta 2.2"}], "correctOptionId": "option-0", "explanation": "Spiegazione 2", "sourceRefs": [chunks[0].pieces[0].source_id]},
        ],
        "obiettivi": ["Comprendere il ciclo"],
        "copertura": {"chunkId": chunks[0].id, "moduleId": "module-1", "pieces": []},
        "scarti": [],
        "usage": [],
    }
    rip.conserva(1, chunks[0], voce_corrotta)

    # Provider valido rigenera chunk 1 (perche il checkpoint corrotto e' stato rifiutato) e chunk 2
    class _ValidCicloProvider:
        def __init__(self):
            self.calls: list[str] = []

        def module(self, chunk):
            self.calls.append(chunk.id)
            refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
            return ModuleDraft(
                title=f"Ciclo dell'acqua ({chunk.id})",
                objectives=["Comprendere le fasi del ciclo"],
                slides=_slide_ciclo_acqua(refs),
                questions=_domande_ciclo_acqua_valide(refs)[:2],
            )

    prov_ok = _ValidCicloProvider()
    res = generate(ext, prov_ok, max_chars=70, ripresa=rip, questions_per_check=2)
    assert prov_ok.calls == ["chunk-1", "chunk-2"], f"Checkpoint corrotto riutilizzato! Chiamate: {prov_ok.calls}"
    assert len(res["course"]["modules"]) == 2
    assert errori_qualita_corso(res["course"]) == []


def test_7_retry_correttivo_fallisce_se_resta_segnaposto_e_accetta_se_diventa_valido():
    ext = extraction(1, text="Evaporazione, condensazione e precipitazioni regolano il bilancio idrico terrestre.")

    class _AlwaysPlaceholderQuiz:
        def __init__(self):
            self.calls = 0

        def module(self, chunk):
            self.calls += 1
            refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
            return ModuleDraft(
                title="Ciclo dell'acqua",
                objectives=["Capire le fasi"],
                slides=_slide_ciclo_acqua(refs),
                questions=[
                    bozza(kind="single", prompt="Domanda 1", options=["Risposta 1.1", "Risposta 1.2"], rationales=["Motivazione…", ""], correctIndex=0, explanation="Spiegazione…", sourceRefs=refs, difficulty="base"),
                    bozza(kind="truefalse", prompt="Affermazione…", correct=True, explanation="Spiegazione 2", sourceRefs=refs, difficulty="base"),
                ],
            )

    p_bad = _AlwaysPlaceholderQuiz()
    with pytest.raises(GenerationError) as exc:
        generate(ext, p_bad, questions_per_check=2)
    assert exc.value.code == "invalid_generated_content"
    assert p_bad.calls == 2  # 1 tentativo + 1 retry correttivo

    class _RecoverOnRetry(_AlwaysPlaceholderQuiz):
        def module(self, chunk):
            if self.calls >= 1:
                self.calls += 1
                refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
                return ModuleDraft(
                    title="Ciclo dell'acqua",
                    objectives=["Capire le fasi"],
                    slides=_slide_ciclo_acqua(refs),
                    questions=_domande_ciclo_acqua_valide(refs)[:2],
                )
            return super().module(chunk)

    p_rec = _RecoverOnRetry()
    res = generate(ext, p_rec, questions_per_check=2)
    assert p_rec.calls == 2
    assert res["status"] == "draft"
    assert errori_qualita_corso(res["course"]) == []


def test_8_e_9_get_put_publish_http_bozza_corrotta_422_senza_course_json_e_bozza_valida_200(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(tmp_path)
    client = TestClient(app)
    store = app.state.store.per_utente("local")
    draft_id = "d" * 32

    # Bozza corrotta con i segnaposto del collaudo reale
    valid_res = generate(extraction(1, text="Ciclo dell'acqua: evaporazione e condensazione."), FakeProvider())
    corrupted = copy.deepcopy(valid_res["course"])
    corrupted["modules"][0]["lessons"][0]["slides"][0]["heading"] = "Titolo slide 1.1.1"
    corrupted["modules"][0]["lessons"][0]["slides"][0]["body"] = "Testo slide 1.1.1"
    corrupted["questions"][0]["prompt"] = "Domanda 1"
    corrupted["questions"][0]["options"][0]["text"] = "Risposta 1.1"
    corrupted["questions"][0]["options"][1]["text"] = "Risposta 1.2"
    corrupted["questions"][0]["explanation"] = "Spiegazione…"
    store.save(draft_id, "draft.json", {"id": draft_id, "status": "draft", "revision": 1, "course": corrupted})

    # GET /drafts/{id} espone publishable=False e qualityIssues non vuoti
    r_get = client.get(f"/drafts/{draft_id}")
    assert r_get.status_code == 200
    body_get = r_get.json()
    assert body_get["publishable"] is False
    assert len(body_get["qualityIssues"]) >= 3

    # POST /publish -> 422 e NESSUN course.json scritto!
    r_pub_bad = client.post(f"/drafts/{draft_id}/publish", json={"expectedRevision": 1, "confirmReviewed": True})
    assert r_pub_bad.status_code == 422
    assert not store.exists(draft_id, "course.json")

    # PUT /drafts/{id} consente il salvataggio manuale durante la correzione parziale (ancora publishable=False)
    partial = copy.deepcopy(corrupted)
    partial["modules"][0]["lessons"][0]["slides"][0]["heading"] = "Evaporazione marina"
    partial["modules"][0]["lessons"][0]["slides"][0]["body"] = "Il sole scalda la superficie degli oceani."
    r_put_partial = client.put(f"/drafts/{draft_id}", json={"expectedRevision": 1, "course": partial})
    assert r_put_partial.status_code == 200, r_put_partial.text
    assert r_put_partial.json()["publishable"] is False
    assert len(r_put_partial.json()["qualityIssues"]) >= 1

    # Correzione completa -> PUT restituisce publishable=True, qualityIssues=[] e publish risponde 200 creando course.json
    fixed = copy.deepcopy(valid_res["course"])
    r_put_ok = client.put(f"/drafts/{draft_id}", json={"expectedRevision": 2, "course": fixed})
    assert r_put_ok.status_code == 200, r_put_ok.text
    assert r_put_ok.json()["publishable"] is True
    assert r_put_ok.json()["qualityIssues"] == []

    r_pub_ok = client.post(f"/drafts/{draft_id}/publish", json={"expectedRevision": 3, "confirmReviewed": True})
    assert r_pub_ok.status_code == 200, r_pub_ok.text
    assert store.exists(draft_id, "course.json")


def test_10_health_espone_git_commit_non_sensibile_e_quality_rules_version(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "5f2fb43abcdef01234567890")
    client = TestClient(create_app(tmp_path))
    r = client.get("/health")
    assert r.status_code == 200
    payload = r.json()
    assert payload["gitCommit"] == "5f2fb43abcde"
    assert isinstance(payload["qualityRulesVersion"], int) and payload["qualityRulesVersion"] >= 2
