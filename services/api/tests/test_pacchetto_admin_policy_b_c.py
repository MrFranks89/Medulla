"""Test Parte B (Annotazioni 1 e 2) e Parte C (Base/Pro/Ultra, regola pagine, rinnovo mensile)."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from io import BytesIO

import jwt
import pypdf
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import open_db
from formazione_api.account.policy import calcola_pagine_ammesse, periodo_mensile_rome
from formazione_api.account.quote_mensili import consuma_quota_mensile, ottieni_quota_mensile
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.main import create_app

SEGRETO = "segreto_jwt_policy_admin_molto_lungo_32!"
SUPABASE_URL = "https://medulla-policy.supabase.co"
UID_BASE = "10000000-0000-4000-8000-000000000001"
UID_PRO = "10000000-0000-4000-8000-000000000002"
UID_ULTRA = "10000000-0000-4000-8000-000000000003"
UID_ADMIN = "10000000-0000-4000-8000-000000000099"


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
        },
        SEGRETO,
        algorithm="HS256",
    )


def _crea_pdf_pagine(n: int) -> bytes:
    writer = pypdf.PdfWriter()
    for _ in range(n):
        writer.add_blank_page(width=595, height=842)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.fixture
def env_policy(monkeypatch, tmp_path):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("GENERATION_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_fake_key_never_leaked")
    monkeypatch.setenv("BASE_QUIZ_LIMIT", "2")

    app = create_app(str(dati))
    client = TestClient(app)

    # Provisioning utenti con i 4 gradi
    headers = {
        "base": {"Authorization": f"Bearer {_jwt(UID_BASE, 'base@medulla.test')}"},
        "pro": {"Authorization": f"Bearer {_jwt(UID_PRO, 'pro@medulla.test')}"},
        "ultra": {"Authorization": f"Bearer {_jwt(UID_ULTRA, 'ultra@medulla.test')}"},
        "admin": {"Authorization": f"Bearer {_jwt(UID_ADMIN, 'admin@medulla.test')}"},
    }
    for h in headers.values():
        assert client.get("/me", headers=h).status_code == 200

    conn = open_db(dati / "accounts.sqlite3")
    conn.execute("UPDATE utenti SET piano = 'base' WHERE user_id = ?", (UID_BASE,))
    conn.execute("UPDATE utenti SET piano = 'pro' WHERE user_id = ?", (UID_PRO,))
    conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (UID_ULTRA,))
    conn.execute("UPDATE utenti SET piano = 'base' WHERE user_id = ?", (UID_ADMIN,))
    conn.commit()
    conn.close()
    return client, app, dati, headers


# ---------------- C2: REGOLA PAGINE BASE ----------------


@pytest.mark.parametrize("bad_pages", [0, -1, -30, False, True])
def test_regola_pagine_base_rifiuta_valori_non_validi(bad_pages):
    with pytest.raises(ValueError):
        calcola_pagine_ammesse("base", bad_pages)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "totale,atteso_base",
    [(1, 1), (29, 29), (30, 15), (31, 15), (40, 20), (41, 20)],
)
def test_regola_pagine_base_esatti_confini(totale, atteso_base):
    assert calcola_pagine_ammesse("base", totale) == atteso_base
    assert calcola_pagine_ammesse("pro", totale) == totale
    assert calcola_pagine_ammesse("ultra", totale) == totale
    assert calcola_pagine_ammesse("base", totale, is_admin=True) == totale


def test_regola_pagine_base_bloccata_server_side_contro_bypass_api(env_policy):
    client, _, _, headers = env_policy
    pdf31 = _crea_pdf_pagine(31)

    r_up = client.post("/documents", files={"file": ("manuale31.pdf", pdf31, "application/pdf")}, headers=headers["base"])
    assert r_up.status_code == 201
    doc = r_up.json()
    assert doc["pageCount"] == 31
    assert doc["maxAllowedPages"] == 15
    assert doc["pageLimitApplied"] is True

    # Tentativo di bypass con mode=all (31 pagine) -> 403 PLAN_PAGE_LIMIT_EXCEEDED
    r_all = client.post(f"/documents/{doc['id']}/extract", json={"selection": {"mode": "all"}}, headers=headers["base"])
    assert r_all.status_code == 403
    assert r_all.json()["detail"]["code"] == "PLAN_PAGE_LIMIT_EXCEEDED"
    assert r_all.json()["detail"]["maxAllowedPages"] == 15

    # Tentativo con 16 pagine -> 403
    r_16 = client.post(
        f"/documents/{doc['id']}/extract",
        json={"selection": {"mode": "range", "fromPage": 1, "toPage": 16}},
        headers=headers["base"],
    )
    assert r_16.status_code == 403

    # Selezione entro il limite (15 pagine) -> 201
    r_15 = client.post(
        f"/documents/{doc['id']}/extract",
        json={"selection": {"mode": "range", "fromPage": 1, "toPage": 15}},
        headers=headers["base"],
    )
    assert r_15.status_code == 201

    # Utente Pro con PDF 40 pagine -> nessuna riduzione 50%
    r_pro = client.post("/documents", files={"file": ("manuale40.pdf", _crea_pdf_pagine(40), "application/pdf")}, headers=headers["pro"])
    assert r_pro.status_code == 201
    assert r_pro.json()["maxAllowedPages"] == 40
    assert r_pro.json()["pageLimitApplied"] is False


# ---------------- PARTE B: ANNOTAZIONI 1 E 2 (ADMIN ONLY) ----------------


def test_annotazione_2_config_ai_e_generation_config_solo_admin(env_policy):
    client, _, _, headers = env_policy

    for role in ("base", "pro", "ultra"):
        r_ai = client.get("/config/ai", headers=headers[role])
        assert r_ai.status_code == 403
        assert r_ai.json()["detail"]["code"] == "ADMIN_REQUIRED"

        r_gen = client.get("/generation/config", headers=headers[role])
        assert r_gen.status_code == 200
        body = r_gen.json()
        assert body["configured"] is True
        assert "provider" not in body
        assert "model" not in body
        assert "spending" not in body
        assert "gsk_test" not in str(body)

    # Admin vede correttamente /config/ai e /generation/config completi (senza mai chiavi)
    r_admin_ai = client.get("/config/ai", headers=headers["admin"])
    assert r_admin_ai.status_code == 200
    assert r_admin_ai.json()["provider"] == "groq"
    assert r_admin_ai.json()["model"] == "openai/gpt-oss-120b"
    assert "gsk_test" not in str(r_admin_ai.json())

    r_admin_gen = client.get("/generation/config", headers=headers["admin"])
    assert r_admin_gen.status_code == 200
    assert r_admin_gen.json()["provider"] == "groq"
    assert "spending" in r_admin_gen.json()


def test_annotazione_1_token_e_costi_nascosti_a_tutti_i_non_admin(env_policy):
    client, _, _, headers = env_policy

    for role in ("base", "pro", "ultra", "admin"):
        r_up = client.post("/documents", files={"file": (f"{role}.txt", b"Contenuto di studio.")}, headers=headers[role])
        assert r_up.status_code == 201
        r_ext = client.post(f"/documents/{r_up.json()['id']}/extract", json={"selection": {"mode": "all"}}, headers=headers[role])
        assert r_ext.status_code == 201
        ext_id = r_ext.json()["id"]

        r_est = client.get(f"/extractions/{ext_id}/generation-estimate", headers=headers[role])
        assert r_est.status_code == 200
        data = r_est.json()
        if role == "admin":
            assert "tokens" in data
            assert "modelCosts" in data
            assert data["provider"] == "groq"
        else:
            assert "tokens" not in data
            assert "modelCosts" not in data
            assert "provider" not in data
            assert "model" not in data
            assert "maxCostUsd" not in data
            assert "upperBoundUsd" not in data


# ---------------- C1 & C4: MATRICE PERMESSI E BYPASS API ----------------


def test_matrice_permessi_base_pro_ultra_server_side(env_policy):
    client, _, _, headers = env_policy

    # Carica e estrai un documento per ciascun utente
    ext_ids: dict[str, str] = {}
    for role in ("base", "pro", "ultra"):
        r_up = client.post("/documents", files={"file": (f"f_{role}.txt", b"Contenuto per test matrice.")}, headers=headers[role])
        assert r_up.status_code == 201
        r_ext = client.post(f"/documents/{r_up.json()['id']}/extract", json={"selection": {"mode": "all"}}, headers=headers[role])
        assert r_ext.status_code == 201
        ext_ids[role] = r_ext.json()["id"]

    # Base: bloccato su mappa, gamification, voice, quiz oltre limite
    assert client.post(f"/extractions/{ext_ids['base']}/concept-tree", json={}, headers=headers["base"]).status_code == 403
    assert client.get(f"/extractions/{ext_ids['base']}/gamification", headers=headers["base"]).status_code == 403
    assert client.post(f"/extractions/{ext_ids['base']}/voice-recall/preview", json={"branchId": "b1", "inputTipo": "testo"}, headers=headers["base"]).status_code == 403

    # Quiz Base limitati a BASE_QUIZ_LIMIT=2
    assert client.post("/account/quiz-usage", json={"quantita": 1}, headers=headers["base"]).status_code == 200
    assert client.post("/account/quiz-usage", json={"quantita": 1}, headers=headers["base"]).status_code == 200
    r_q3 = client.post("/account/quiz-usage", json={"quantita": 1}, headers=headers["base"])
    assert r_q3.status_code == 403
    assert r_q3.json()["detail"]["code"] == "QUIZ_LIMIT_REACHED"

    # Pro: mappa permessa (non 403), quiz illimitati, ma gamification e voice bloccate (403)
    assert client.get(f"/extractions/{ext_ids['pro']}/concept-tree", headers=headers["pro"]).status_code == 404  # non 403!
    assert client.get(f"/extractions/{ext_ids['pro']}/gamification", headers=headers["pro"]).status_code == 403
    assert client.post(f"/extractions/{ext_ids['pro']}/voice-recall/preview", json={"branchId": "b1", "inputTipo": "testo"}, headers=headers["pro"]).status_code == 403
    for _ in range(4):
        assert client.post("/account/quiz-usage", json={"quantita": 1}, headers=headers["pro"]).json()["illimitati"] is True

    # Ultra: full range (mappa, gamification, voice, quiz tutti permessi!)
    assert client.get(f"/extractions/{ext_ids['ultra']}/gamification", headers=headers["ultra"]).status_code == 200
    assert client.post(f"/extractions/{ext_ids['ultra']}/voice-recall/preview", json={"branchId": "b1", "inputTipo": "testo"}, headers=headers["ultra"]).status_code == 409  # TREE_NOT_READY, non 403!


# ---------------- C5: QUOTE PRO (2/MESE) E RINNOVO MENSILE EUROPE/ROME ----------------


def test_rinnovo_mensile_europe_rome_e_quote_pro(env_policy):
    client, _, dati, headers = env_policy
    db_path = dati / "accounts.sqlite3"

    # Controllo cambio mese solare Europe/Rome (CET = UTC+1)
    fine_dic = datetime(2026, 12, 31, 22, 59, 59, tzinfo=timezone.utc)  # 23:59:59 Europe/Rome
    inizio_gen = datetime(2026, 12, 31, 23, 0, 1, tzinfo=timezone.utc)  # 00:00:01 Europe/Rome
    p1, _, rinn1 = periodo_mensile_rome(fine_dic)
    p2, _, _ = periodo_mensile_rome(inizio_gen)
    assert p1 == "2026-12"
    assert p2 == "2027-01"
    assert rinn1 == datetime(2026, 12, 31, 23, 0, 0, tzinfo=timezone.utc)

    # Utente Base consuma a dicembre -> a gennaio la quota si rinnova automaticamente
    u_base = get_or_create_utente(db_path, UID_BASE, "base@medulla.test")
    consuma_quota_mensile(db_path, u_base, resource_id="doc_dic_1", tipo_evento="upload_base", now_utc=fine_dic)
    assert ottieni_quota_mensile(db_path, u_base, now_utc=fine_dic).corsi_residui_mese == 0
    assert ottieni_quota_mensile(db_path, u_base, now_utc=inizio_gen).corsi_residui_mese == 1

    # Utente Pro ha 2 corsi al mese: il 3° nello stesso mese è bloccato con 403
    for i in range(2):
        up = client.post("/documents", files={"file": (f"pro_{i}.txt", b"Testo Pro.")}, headers=headers["pro"])
        assert up.status_code == 201
        ext = client.post(f"/documents/{up.json()['id']}/extract", json={"selection": {"mode": "all"}}, headers=headers["pro"])
        assert ext.status_code == 201

    up3 = client.post("/documents", files={"file": ("pro_3.txt", b"Terzo documento Pro.")}, headers=headers["pro"])
    assert up3.status_code == 201
    ext3 = client.post(f"/documents/{up3.json()['id']}/extract", json={"selection": {"mode": "all"}}, headers=headers["pro"])
    assert ext3.status_code == 403
    assert ext3.json()["detail"]["code"] == "COURSE_LIMIT_REACHED"
    assert ext3.json()["detail"]["limite_base"] == 2
