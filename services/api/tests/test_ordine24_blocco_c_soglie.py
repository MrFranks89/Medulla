"""Test Ordine 24 Blocco C: soglie valide (minimo 60%, massimo questionsPerCheck) senza clamp silenzioso."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from formazione_api.generation.errors import GenerationError
from formazione_api.generation.pipeline import generate
from formazione_api.generation.soglia import soglia_minima
from formazione_api.generation_routes import GenerationRequest
from test_generation import FakeProvider, extraction


@pytest.mark.parametrize('n,atteso', [(1, 1), (2, 2), (3, 2)])
def test_c_minimi_condivisi(n, atteso):
    assert soglia_minima(n) == atteso


@pytest.mark.parametrize('kwargs', [
    dict(questionsPerCheck=2, passingScoreCheck=1),
    dict(questionsPerCheck=3, passingScoreCheck=1),
    dict(questionsPerCheck=2, passingScoreCheck=3),
    dict(questionsPerCheck=1, passingScoreCheck=2),
    dict(questionsPerCheck=2, passingScoreGate=1),
    dict(questionsPerCheck=3, passingScoreGate=1),
    dict(questionsPerCheck=2, passingScoreGate=3),
    dict(questionsPerCheck=1, passingScoreGate=2),
    dict(questionsPerCheck=3, passingScoreGate=4),
])
def test_c_api_rifiuta_soglie_fuori_intervallo(kwargs):
    with pytest.raises(ValidationError):
        GenerationRequest(title='Corso test', **kwargs)


@pytest.mark.parametrize('kwargs', [
    dict(questionsPerCheck=1, passingScoreCheck=1, passingScoreGate=1),
    dict(questionsPerCheck=2, passingScoreCheck=2, passingScoreGate=2),
    dict(questionsPerCheck=3, passingScoreCheck=2, passingScoreGate=3),
    dict(questionsPerCheck=3, passingScoreCheck=3, passingScoreGate=2),
    dict(questionsPerCheck=2, passingScoreCheck=None, passingScoreGate=None),
])
def test_c_api_accetta_soglie_valide_e_default(kwargs):
    req = GenerationRequest(title='Corso test', **kwargs)
    assert req.questionsPerCheck == kwargs['questionsPerCheck']


def test_c_pipeline_non_fa_clamp_silenzioso_su_soglie_esplicite_invalide():
    ext = extraction()
    # Soglia sotto il minimo (1 su 2 -> minimo 2)
    with pytest.raises(GenerationError) as err_low_check:
        generate(ext, FakeProvider(), questions_per_check=2, passing_score_check=1, exam_mode='practice')
    assert err_low_check.value.code == 'invalid_exam_rules'

    with pytest.raises(GenerationError) as err_low_gate:
        generate(ext, FakeProvider(), questions_per_check=2, passing_score_gate=1, exam_mode='gate')
    assert err_low_gate.value.code == 'invalid_exam_rules'

    # Soglia superiore alle domande somministrate (3 su 2)
    with pytest.raises(GenerationError) as err_high_check:
        generate(ext, FakeProvider(), questions_per_check=2, passing_score_check=3, exam_mode='practice')
    assert err_high_check.value.code == 'invalid_exam_rules'

    with pytest.raises(GenerationError) as err_high_gate:
        generate(ext, FakeProvider(), questions_per_check=2, passing_score_gate=3, exam_mode='gate')
    assert err_high_gate.value.code == 'invalid_exam_rules'


def test_c_default_automatici_invariati_senza_override():
    res = generate(extraction(), FakeProvider(), questions_per_check=2)
    exam = res['course']['modules'][0]['exam']
    assert exam['mode'] == 'gate'
    assert exam['questionsPerAttempt'] == 2
    assert exam['passingScore'] == 2
    assert len(exam['questionIds']) == 8
