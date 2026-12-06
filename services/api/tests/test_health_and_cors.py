from fastapi.testclient import TestClient
from formazione_api.main import create_app, get_api_host_port, get_cors_origins


def test_cors_options_allows_x_device_id(tmp_path):
    app = create_app(str(tmp_path))
    client = TestClient(app)

    headers = {
        "Origin": "http://localhost:8081",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-device-id, authorization, content-type",
    }
    response = client.options("/me", headers=headers)
    assert response.status_code == 200

    allowed_headers = response.headers.get("access-control-allow-headers", "").lower()
    assert "x-device-id" in allowed_headers


def test_cors_origins_personalizzato_e_x_device_id(tmp_path, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://89.46.107.24, https://medulla.esempio.it")
    app = create_app(str(tmp_path))
    client = TestClient(app)

    assert get_cors_origins() == ["https://89.46.107.24", "https://medulla.esempio.it"]

    ok_res = client.options(
        "/health",
        headers={
            "Origin": "https://89.46.107.24",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-device-id, content-type",
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.headers.get("access-control-allow-origin") == "https://89.46.107.24"
    assert "x-device-id" in ok_res.headers.get("access-control-allow-headers", "").lower()

    denied_res = client.options(
        "/health",
        headers={
            "Origin": "https://sito-non-ammesso.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert denied_res.headers.get("access-control-allow-origin") is None


def test_api_host_port_default_e_override(monkeypatch):
    monkeypatch.delenv("API_HOST", raising=False)
    monkeypatch.delenv("API_PORT", raising=False)
    assert get_api_host_port() == ("127.0.0.1", 8000)

    monkeypatch.setenv("API_HOST", "0.0.0.0")
    monkeypatch.setenv("API_PORT", "8080")
    assert get_api_host_port() == ("0.0.0.0", 8080)
