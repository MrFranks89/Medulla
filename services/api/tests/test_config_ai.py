"""Test M-07: GET /config/ai in sola lettura senza mai esporre chiavi API."""
from fastapi.testclient import TestClient

from formazione_api.main import create_app


def test_get_config_ai_configurato_non_espone_mai_la_chiave(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("GENERATION_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_SEGRETO_TEST_9876543210")

    client = TestClient(create_app(tmp_path))
    res = client.get("/config/ai")
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "provider": "groq",
        "model": "openai/gpt-oss-120b",
        "configured": True,
    }
    raw = res.text
    assert "gsk_" not in raw
    assert "SEGRETO" not in raw
    assert "3210" not in raw


def test_get_config_ai_non_configurato(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("GENERATION_PROVIDER", "groq")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    client = TestClient(create_app(tmp_path))
    res = client.get("/config/ai")
    assert res.status_code == 200
    assert res.json() == {
        "provider": "groq",
        "model": None,
        "configured": False,
    }
