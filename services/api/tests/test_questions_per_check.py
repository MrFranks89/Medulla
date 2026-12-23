"""Verifica del selettore domande di controllo (Ordine 15, Blocco C.1)."""
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from formazione_api.generation.pipeline import generate
from formazione_api.generation_routes import GenerationRequest
from test_generation import FakeProvider, extraction


def test_questions_per_check_pipeline():
    ext = extraction()
    for count in (1, 2, 3):
        res = generate(ext, FakeProvider(), questions_per_check=count)
        mod = res['course']['modules'][0]
        # Blocco E: conserva l'intero pool valido di domande e imposta questionsPerAttempt
        pool_len = len(mod['exam']['questionIds'])
        assert pool_len >= 4
        assert len(mod['lessons'][0]['questionIds']) == pool_len
        assert len(res['course']['questions']) == pool_len
        if count < pool_len:
            assert mod['exam']['questionsPerAttempt'] == count
        else:
            assert 'questionsPerAttempt' not in mod['exam']
        assert mod['exam']['passingScore'] <= count


def test_generation_request_validation():
    # Validi: 1, 2, 3
    for v in (1, 2, 3):
        req = GenerationRequest(title="Test", questionsPerCheck=v)
        assert req.questionsPerCheck == v

    # Non validi: 0, 4, -1
    for v in (0, 4, -1):
        with pytest.raises(ValidationError):
            GenerationRequest(title="Test", questionsPerCheck=v)
