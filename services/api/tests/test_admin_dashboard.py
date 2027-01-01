"""Console amministrativa: autorizzazioni, statistiche, storico e consultazione documenti."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.main import create_app

JWT_SECRET = "segreto-admin-dashboard-medulla-32-caratteri"
SUPABASE_URL = "https://admin-dashboard.medulla.test"
ADMIN = "40000000-0000-4000-8000-000000000001"
PRO = "40000000-0000-4000-8000-000000000002"
OTHER = "40000000-0000-4000-8000-000000000003"
DOC = "a" * 32
COURSE = "b" * 32
GAME = "c" * 32


def _headers(uid: str, email: str) -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    app = create_app(tmp_path)
    client = TestClient(app)
    h_admin = _headers(ADMIN, "admin@medulla.test")
    h_pro = _headers(PRO, "pro@medulla.test")
    h_other = _headers(OTHER, "other@medulla.test")
    for headers in (h_admin, h_pro, h_other):
        assert client.get("/me", headers=headers).status_code == 200

    store = app.state.store.per_utente(PRO)
    store.save_bytes(DOC, "source", b"contenuto documento amministratore", kind="text", nome_file="studio.txt")
    store.save(DOC, "document.json", {"id": DOC, "name": "studio.txt", "kind": "text", "pageCount": 1})
    store.save(COURSE, "course.json", {"id": COURSE, "extractionId": DOC, "status": "published", "course": {"title": "Corso generato"}})
    store.save(GAME, "gamification.json", {"xp": 80, "livello": 2})

    now = datetime.now(timezone.utc).isoformat()
    conn = open_db(resolve_db_path(tmp_path))
    try:
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'pro' WHERE user_id = ?", (PRO,))
            conn.execute(
                """
                INSERT INTO inviti (
                    invito_id, invitante_user_id, email_invitata_norm, codice_referral, token_hash,
                    canale, stato, invitato_user_id, email_stato, email_dedup_key,
                    creato_il, scade_il, registrato_il
                ) VALUES ('inv_adm_1', ?, 'other@medulla.test', 'REF-ADM', 'hash_adm_1',
                          'email', 'registered', ?, 'sent', 'invite:inv_adm_1', ?, ?, ?)
                """,
                (PRO, OTHER, now, now, now),
            )
            conn.execute(
                "INSERT INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il) VALUES (?, ?, 'REF-ADM', ?)",
                (OTHER, PRO, now),
            )
            conn.execute(
                """
                INSERT INTO audit_cambi_piano (
                    user_id, piano_precedente, piano_nuovo, motivo, dettagli_json, creato_il
                ) VALUES (?, 'base', 'pro', 'payment_completed', '{}', ?)
                """,
                (PRO, now),
            )
    finally:
        conn.close()
    return client, h_admin, h_pro, h_other


def test_console_admin_negata_ad_anonimi_e_utenti_non_admin(admin_env):
    client, _, h_pro, _ = admin_env
    assert client.get("/admin/dashboard").status_code == 401
    for path in (
        "/admin/dashboard",
        f"/admin/users/{PRO}",
        f"/admin/users/{PRO}/documents/{DOC}/source",
    ):
        response = client.get(path, headers=h_pro)
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "ADMIN_REQUIRED"


def test_console_admin_statistiche_storico_e_documento_reale(admin_env):
    client, h_admin, _, _ = admin_env
    response = client.get("/admin/dashboard", headers=h_admin)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["stats"]["users_total"] == 3
    assert data["stats"]["active_users_30d"] == 3
    assert data["stats"]["courses_generated"] == 1
    assert data["stats"]["gaming_developed"] == 1
    assert data["stats"]["documents_uploaded"] == 1
    pro = next(u for u in data["users"] if u["user_id"] == PRO)
    assert pro["documents_count"] == 1 and pro["courses_count"] == 1

    filtro = client.get("/admin/dashboard?q=pro@medulla.test", headers=h_admin).json()
    assert filtro["total"] == 1 and filtro["users"][0]["user_id"] == PRO

    history_response = client.get(f"/admin/users/{PRO}", headers=h_admin)
    assert history_response.status_code == 200, history_response.text
    history = history_response.json()
    assert history["user"]["piano"] == "pro"
    assert history["registrations"][0]["tipo"] == "registrazione"
    assert history["plan_history"][0]["piano_nuovo"] == "pro"
    assert history["invites_sent"][0]["invitato_email"] == "other@medulla.test"
    assert history["invites_sent"][0]["referral_accreditato"] is True
    assert "token_hash" not in history["invites_sent"][0]
    assert history["referral_credits_sent"][0]["invitato_email"] == "other@medulla.test"
    assert history["invites_received"] == []
    assert history["gamification"][0]["xp"] == 80
    assert history["documents"][0]["name"] == "studio.txt"
    assert history["documents"][0]["canViewSource"] is True

    source = client.get(history["documents"][0]["sourceUrl"], headers=h_admin)
    assert source.status_code == 200
    assert source.content == b"contenuto documento amministratore"
    assert "studio.txt" in source.headers["content-disposition"]
    assert source.headers["cache-control"] == "private, no-store"


def test_console_admin_utente_o_documento_inesistente_404(admin_env):
    client, h_admin, _, _ = admin_env
    assert client.get("/admin/users/utente-assente", headers=h_admin).status_code == 404
    assert client.get(f"/admin/users/{PRO}/documents/{'d' * 32}/source", headers=h_admin).status_code == 404


def test_console_admin_isolamento_cross_utente_id_manipolati_e_header_sicurezza(admin_env):
    client, h_admin, _, _ = admin_env
    # 1. Cross-utente: documento di PRO richiesto sotto OTHER -> 404
    assert client.get(f"/admin/users/{OTHER}/documents/{DOC}/source", headers=h_admin).status_code == 404

    # 2. ID manipolati (non-UUID / traversal): deve restituire 404, mai 500
    assert client.get(f"/admin/users/utente-manipolato/documents/{DOC}/source", headers=h_admin).status_code == 404
    assert client.get(f"/admin/users/{PRO}/documents/..%2Fsource/source", headers=h_admin).status_code == 404

    # 3. Header sicurezza su sorgente esistente (nosniff, no-store, content-type corretto)
    src = client.get(f"/admin/users/{PRO}/documents/{DOC}/source", headers=h_admin)
    assert src.status_code == 200
    assert src.headers["x-content-type-options"] == "nosniff"
    assert src.headers["cache-control"] == "private, no-store"
    assert src.headers["content-type"].startswith("text/plain")

    # 4. Content-Type PNG corretto (non forzato a image/jpeg)
    app_store = client.app.state.store.per_utente(PRO)
    png_id = "d" * 32
    app_store.save_bytes(png_id, "source", b"\x89PNG\r\n\x1a\n", kind="image", nome_file="schema.png")
    app_store.save(png_id, "document.json", {"id": png_id, "name": "schema.png", "kind": "image", "pageCount": 1})
    src_png = client.get(f"/admin/users/{PRO}/documents/{png_id}/source", headers=h_admin)
    assert src_png.status_code == 200
    assert src_png.headers["content-type"] == "image/png"
    assert src_png.headers["x-content-type-options"] == "nosniff"
    assert src_png.headers["cache-control"] == "private, no-store"
