"""Test Blocco D1: regole esame pre-generazione (auto, practice, gate, maxAttempts, validazione)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from formazione_api.generation.pipeline import generate
from formazione_api.generation_routes import GenerationRequest
from test_generation import FakeProvider, extraction


def test_d1_default_invariati_auto_e_tentativi_illimitati():
    req = GenerationRequest(title='Corso base')
    assert req.examMode == 'auto'
    assert req.maxAttempts is None
    assert req.questionsPerCheck == 2

    res = generate(extraction(), FakeProvider())
    exam = res['course']['modules'][0]['exam']
    assert exam['mode'] == 'gate'
    assert exam['maxAttempts'] is None


def test_d1_override_practice_e_gate_con_max_attempts():
    blocks = [
        {'id': 'b1', 'page': 1, 'label': 'P.1', 'text': 'X' * 40, 'section': 'Cap 1'},
        {'id': 'b2', 'page': 2, 'label': 'P.2', 'text': 'X' * 40, 'section': 'Cap 2'},
    ]
    ext = {'id': 'ext-d1', 'documentId': 'doc-d1', 'status': 'ready', 'warnings': [], 'blocks': blocks}

    res_practice = generate(
        ext,
        FakeProvider(),
        max_chars=40,
        exam_mode='practice',
        max_attempts=3,
        questions_per_check=2,
        passing_score_check=2,
    )
    assert [m['exam']['mode'] for m in res_practice['course']['modules']] == ['practice', 'practice']
    assert [m['exam']['maxAttempts'] for m in res_practice['course']['modules']] == [3, 3]
    assert [m['exam']['passingScore'] for m in res_practice['course']['modules']] == [2, 2]

    res_gate = generate(
        ext,
        FakeProvider(),
        max_chars=40,
        exam_mode='gate',
        max_attempts=2,
        questions_per_check=3,
        passing_score_gate=3,
    )
    assert [m['exam']['mode'] for m in res_gate['course']['modules']] == ['gate', 'gate']
    assert [m['exam']['maxAttempts'] for m in res_gate['course']['modules']] == [2, 2]
    assert [m['exam']['passingScore'] for m in res_gate['course']['modules']] == [3, 3]


def test_d1_validazione_richiesta_soglie_e_tentativi_non_validi():
    # Tentativi non validi
    for bad in (0, -1, 21):
        with pytest.raises(ValidationError):
            GenerationRequest(title='Test', maxAttempts=bad)

    # Modalità non valida
    with pytest.raises(ValidationError):
        GenerationRequest(title='Test', examMode='invalid')

    # Soglia controllo superiore alle domande somministrate
    with pytest.raises(ValidationError):
        GenerationRequest(title='Test', questionsPerCheck=2, passingScoreCheck=3)

    # Valido: null e numero positivo
    assert GenerationRequest(title='Test', maxAttempts=None).maxAttempts is None
    assert GenerationRequest(title='Test', maxAttempts=4, examMode='gate').maxAttempts == 4
