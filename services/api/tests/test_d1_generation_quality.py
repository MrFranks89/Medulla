"""Test TDD per D1 (collaudo Pro/Ultra 31/12/2026):
- rifiuto di slide/titoli/domande segnaposto ('Titolo slide 1.1.1', 'Testo slide 1.1.1', ecc.);
- rifiuto esplicito quando le domande valide generate sono inferiori a questions_per_check;
- gestione risposte vuote, troncate o non parsabili;
- ripresa dal solo blocco valido senza duplicazioni né consumo indebito di quota;
- blocco pubblicazione di bozze con segnaposto e nessuna regressione sui corsi validi.
"""
from __future__ import annotations

from types import SimpleNamespace
import time
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from formazione_api.generation import GenerationError, generate
from formazione_api.generation.models import ModuleDraft
from formazione_api.generation.openai_compat_provider import OpenAICompatProvider
from formazione_api.main import create_app
from formazione_api.ripresa_generazione import Ripresa, impronta_comune
from bozze_di_prova import bozza
from test_generation import FakeProvider, domande_di_prova, extraction

SUPABASE_URL = "https://medulla-d1-gen.supabase.co"
JWT_SECRET = "segreto_jwt_d1_qualita_gen_2026!!"


def _jwt(uid: str, email: str) -> str:
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            "is_anonymous": False,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def _slide_valide(refs):
    return [
        dict(heading="Principi di sicurezza", body="La prevenzione riduce i rischi operativi sul luogo di lavoro.", highlight="Prevenzione attiva", sourceRefs=refs),
        dict(heading="Ruoli e responsabilità", body="Ogni operatore segnala tempestivamente anomalie o pericoli.", highlight="Segnalazione tempestiva", sourceRefs=refs),
        dict(heading="Procedure di emergenza", body="Le vie di fuga devono restare libere e chiaramente segnalate.", highlight="Vie di fuga libere", sourceRefs=refs),
    ]


class _PlaceholderProvider:
    """Riproduce esattamente il difetto del collaudo Pro: Titolo slide 1.1.1 / Testo slide 1.1.1."""

    def __init__(self, recover_on_retry: bool = False):
        self.calls = 0
        self.recover_on_retry = recover_on_retry

    def module(self, chunk):
        self.calls += 1
        refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
        if self.recover_on_retry and self.calls >= 2:
            return ModuleDraft(
                title="Sicurezza sul lavoro",
                objectives=["Applicare le norme di sicurezza"],
                slides=_slide_valide(refs),
                questions=domande_di_prova(refs)[:3],
            )
        return ModuleDraft(
            title="Modulo 1",
            objectives=["Obiettivo 1"],
            slides=[
                dict(heading="Titolo slide 1.1.1", body="Testo slide 1.1.1", highlight="", sourceRefs=refs),
                dict(heading="Titolo slide 1.1.2", body="Testo slide 1.1.2", highlight="", sourceRefs=refs),
                dict(heading="Titolo slide 1.1.3", body="Testo slide 1.1.3", highlight="", sourceRefs=refs),
            ],
            questions=domande_di_prova(refs)[:2],
        )


class _SingleQuestionProvider:
    """Restituisce 1 sola domanda valida quando ne sono richieste 2."""

    def __init__(self):
        self.calls = 0

    def module(self, chunk):
        self.calls += 1
        refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
        return ModuleDraft(
            title="Sicurezza operativa",
            objectives=["Conoscere la procedura base"],
            slides=_slide_valide(refs),
            questions=[
                bozza(
                    kind="single",
                    prompt="Quale comportamento riduce il rischio operativo?",
                    options=["Prevenzione attiva", "Ignorare le norme"],
                    correctIndex=0,
                    rationales=["", ""],
                    explanation="La prevenzione attiva riduce i rischi operativi.",
                    sourceRefs=refs,
                    difficulty="base",
                )
            ],
        )


def test_d1_risposta_valida_accettata():
    res = generate(extraction(), FakeProvider(), questions_per_check=2)
    assert res["status"] == "draft"
    assert len(res["course"]["modules"][0]["exam"]["questionIds"]) >= 2


def test_d1_risposta_con_placeholder_non_viene_marcata_pronta():
    prov = _PlaceholderProvider(recover_on_retry=False)
    with pytest.raises(GenerationError) as err:
        generate(extraction(), prov, questions_per_check=2)
    assert err.value.code == "invalid_generated_content"
    assert "segnaposto" in str(err.value).lower()
    # 1 tentativo iniziale + 1 retry correttivo mirato
    assert prov.calls == 2


def test_d1_placeholder_recuperabile_con_retry_correttivo_produce_corso_valido():
    prov = _PlaceholderProvider(recover_on_retry=True)
    res = generate(extraction(), prov, questions_per_check=2)
    assert prov.calls == 2
    assert res["status"] == "draft"
    headings = [s["heading"] for s in res["course"]["modules"][0]["lessons"][0]["slides"]]
    assert "Titolo slide 1.1.1" not in headings


def test_d1_due_domande_richieste_ma_una_restituita_fallisce_esplicitamente():
    prov = _SingleQuestionProvider()
    with pytest.raises(GenerationError) as err:
        generate(extraction(), prov, questions_per_check=2)
    assert err.value.code == "incomplete_quiz_generation"
    assert "2" in str(err.value) and "1" in str(err.value)


def test_d1_risposta_vuota_troncata_o_non_parsabile_gestita():
    # 1) finish_reason='length' (troncata)
    class _FakeCompletions:
        def __init__(self, choice):
            self._choice = choice

        def create(self, **_kwargs):
            return SimpleNamespace(choices=[self._choice], usage=None, model="test-model")

    trunc_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=_FakeCompletions(
                SimpleNamespace(finish_reason="length", message=SimpleNamespace(content='{"title":', refusal=None))
            )
        )
    )
    prov_trunc = OpenAICompatProvider("groq", client=trunc_client, model="test-model")
    with pytest.raises(GenerationError) as err_t:
        generate(extraction(), prov_trunc, questions_per_check=2)
    assert err_t.value.code == "provider_incomplete"

    # 2) risposta vuota
    empty_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=_FakeCompletions(
                SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="   ", refusal=None))
            )
        )
    )
    prov_empty = OpenAICompatProvider("groq", client=empty_client, model="test-model")
    with pytest.raises(GenerationError) as err_e:
        generate(extraction(), prov_empty, questions_per_check=2)
    assert err_e.value.code == "provider_empty"

    # 3) JSON non parsabile
    bad_json_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=_FakeCompletions(
                SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="{non valido", refusal=None))
            )
        )
    )
    prov_bad = OpenAICompatProvider("groq", client=bad_json_client, model="test-model")
    with pytest.raises(GenerationError) as err_j:
        generate(extraction(), prov_bad, questions_per_check=2)
    assert err_j.value.code == "invalid_generated_content"


def test_d1_ripresa_conserva_solo_blocco_valido_senza_duplicare_ne_consumare_quota(tmp_path, monkeypatch):
    blocks = [
        {"id": "p1", "page": 1, "label": "Pagina 1", "text": "Contenuto reale primo capitolo sicurezza. " * 4, "section": "Cap 1"},
        {"id": "p2", "page": 2, "label": "Pagina 2", "text": "Contenuto reale secondo capitolo procedure. " * 4, "section": "Cap 2"},
    ]
    ext = {"id": "a" * 32, "documentId": "doc-1", "status": "ready", "warnings": [], "blocks": blocks}

    class _Blocco2RottoPoiOk:
        def __init__(self):
            self.calls_per_chunk: dict[str, int] = {}
            self.fix_blocco2 = False

        def module(self, chunk):
            self.calls_per_chunk[chunk.id] = self.calls_per_chunk.get(chunk.id, 0) + 1
            refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
            if chunk.id == "chunk-2" and not self.fix_blocco2:
                return ModuleDraft(
                    title="Modulo 2",
                    objectives=["Obiettivo 2"],
                    slides=[
                        dict(heading="Titolo slide 2.1.1", body="Testo slide 2.1.1", highlight="", sourceRefs=refs),
                        dict(heading="Titolo slide 2.1.2", body="Testo slide 2.1.2", highlight="", sourceRefs=refs),
                        dict(heading="Titolo slide 2.1.3", body="Testo slide 2.1.3", highlight="", sourceRefs=refs),
                    ],
                    questions=domande_di_prova(refs)[:2],
                )
            return ModuleDraft(
                title=f"Capitolo reale {chunk.id}",
                objectives=[f"Obiettivo reale {chunk.id}"],
                slides=_slide_valide(refs),
                questions=domande_di_prova(refs)[:3],
            )

    prov = _Blocco2RottoPoiOk()
    from formazione_api.generation.chunks import plan_chunks

    chunks = plan_chunks(blocks, max_chars=200)
    assert len(chunks) == 2
    rip1 = Ripresa(tmp_path, ext["id"], "comune-d1", chunks)
    with pytest.raises(GenerationError) as err:
        generate(ext, prov, max_chars=200, ripresa=rip1, questions_per_check=2)
    assert err.value.code == "invalid_generated_content"
    # Solo blocco 1 valido è stato salvato; blocco 2 NON valido non è stato conservato!
    assert err.value.ripresa == {"savedChunks": 1, "totalChunks": 2}
    assert prov.calls_per_chunk["chunk-1"] == 1

    # Ripresa con blocco 2 riparato: blocco 1 NON viene rigenerato, nessuna duplicazione moduli!
    prov.fix_blocco2 = True
    rip2 = Ripresa(tmp_path, ext["id"], "comune-d1", chunks)
    res = generate(ext, prov, max_chars=200, ripresa=rip2, questions_per_check=2)
    assert prov.calls_per_chunk["chunk-1"] == 1
    assert len(res["course"]["modules"]) == 2
    assert [m["id"] for m in res["course"]["modules"]] == ["module-1", "module-2"]


def test_d1_publish_rifiuta_bozza_con_placeholder_e_accetta_corso_valido(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    app = create_app(str(tmp_path))
    client = TestClient(app)

    # Salva una bozza valida e una bozza corrotta con placeholder per verificare il blocco su publish
    valid_res = generate(extraction(), FakeProvider(), questions_per_check=2)
    draft_ok_id = "d" * 32
    app.state.store.save(draft_ok_id, "draft.json", {"id": draft_ok_id, "revision": 1, **valid_res})
    r_ok = client.post(f"/drafts/{draft_ok_id}/publish", json={"expectedRevision": 1, "confirmReviewed": True})
    assert r_ok.status_code == 200, r_ok.text

    bad_course = {**valid_res["course"]}
    bad_course["modules"] = [
        {
            **valid_res["course"]["modules"][0],
            "lessons": [
                {
                    **valid_res["course"]["modules"][0]["lessons"][0],
                    "slides": [
                        {
                            "id": "slide-1-1",
                            "heading": "Titolo slide 1.1.1",
                            "body": "Testo slide 1.1.1",
                            "highlight": "",
                            "sourceRefs": ["page-201"],
                        }
                    ],
                }
            ],
        }
    ]
    draft_bad_id = "e" * 32
    app.state.store.save(
        draft_bad_id,
        "draft.json",
        {"id": draft_bad_id, "revision": 1, "status": "draft", "course": bad_course},
    )
    r_bad = client.post(f"/drafts/{draft_bad_id}/publish", json={"expectedRevision": 1, "confirmReviewed": True})
    assert r_bad.status_code == 422, r_bad.text
    assert "segnaposto" in r_bad.text.lower()
