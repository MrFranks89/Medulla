"""Test automatici per M10 (job asincroni persistenti, polling, riuso su retry, crash recovery, isolamento utente)."""
from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
import httpx
import jwt

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.generation.causa import errore_fornitore
from formazione_api.generation.chunks import Chunk
from formazione_api.generation.jobs import crea_o_riusa_job, ottieni_job
from formazione_api.main import create_app
from test_generation import FakeProvider

SUPABASE_URL = "https://medulla-m10.supabase.co"
JWT_SECRET = "segreto_jwt_m10_draft_jobs_2026!!"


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
        JWT_SECRET,
        algorithm="HS256",
    )


def _estrazione(n_blocchi: int) -> dict:
    testo = ("Contenuto normativo dettagliato del modulo asincrono. " * 200)[:8000]
    return {
        "id": uuid.uuid4().hex,
        "documentId": "doc-m10",
        "status": "ready",
        "warnings": [],
        "pageCount": n_blocchi,
        "documentPageCount": n_blocchi,
        "blocks": [{"id": f"p{i}-b1", "page": i, "label": f"Sezione {i}", "text": testo} for i in range(1, n_blocchi + 1)],
    }


def _poll_fino_a_fine(client: TestClient, job_id: str, headers: dict, timeout_s: float = 10.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.05)
    raise AssertionError("Timeout polling job asincrono")


def test_m10_job_asincrono_polling_isolamento_fallimento_blocco3_e_crash_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")

    app = create_app(str(tmp_path))
    client = TestClient(app)

    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    h_a = {"Authorization": f"Bearer {_jwt(uid_a, 'a.m10@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(uid_b, 'b.m10@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200

    # Eleva utente A a Pro/Ultra per testare 4 blocchi senza limiti Base
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid_a,))
    conn.close()

    ext = _estrazione(4)
    app.state.store.per_utente(uid_a).save(ext["id"], "extraction.json", ext)

    # 1. Fallimento al blocco 3 con 2 salvati + polling + isolamento utente B (404)
    calls = []

    class ProviderFailBlock3:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            calls.append(chunk.id)
            if len(calls) == 3:
                req = httpx.Request("POST", "https://api.example.test/v1/chat/completions")
                resp = httpx.Response(429, request=req, headers={"Retry-After": "15"}, json={"error": {"message": "RL"}})
                err = Exception("429")
                err.status_code = 429
                err.response = resp
                raise errore_fornitore(self.provider_name, err)
            return FakeProvider().module(chunk)

    app.state.generation_provider = ProviderFailBlock3()
    r_start = client.post(f"/extractions/{ext['id']}/generate-jobs", json={"title": "Corso Async"}, headers=h_a)
    assert r_start.status_code == 202
    job_id = r_start.json()["jobId"]

    # Utente B non autorizzato a leggere il job di A -> 404
    assert client.get(f"/generation/jobs/{job_id}", headers=h_b).status_code == 404

    esito_fail = _poll_fino_a_fine(client, job_id, h_a)
    assert esito_fail["status"] == "failed"
    assert esito_fail["savedChunks"] == 2
    assert esito_fail["retryAfterSeconds"] is not None

    # 2. Ripresa asincrona fino a completed (solo blocchi 3 e 4)
    from formazione_api.ripresa_generazione import Ripresa
    monkeypatch.setattr(Ripresa, "attesa_residua", lambda self, now_utc=None: None)
    calls_ok = []

    class ProviderOk:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            calls_ok.append(chunk.id)
            return FakeProvider().module(chunk)

    app.state.generation_provider = ProviderOk()
    r_res = client.post(f"/extractions/{ext['id']}/generate-jobs", json={"title": "Corso Async"}, headers=h_a)
    assert r_res.status_code == 202
    esito_ok = _poll_fino_a_fine(client, r_res.json()["jobId"], h_a)
    assert esito_ok["status"] == "completed"
    assert esito_ok["draftId"] is not None
    assert esito_ok["progress"] == {"completed": 4, "total": 4}
    assert len(calls_ok) == 2

    # 3. Crash/restart recovery: job 'running' rimasto nel DB senza lease attivo -> ottieni_job lo marca 'failed' recuperabile
    job_orphan, reused = crea_o_riusa_job(tmp_path, user_id=uid_a, extraction_id="ext_crash", blocchi_totali=10, saved_chunks=3)
    assert reused is False
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute(
            "UPDATE draft_jobs SET stato = 'running', aggiornato_il = '2020-01-01T00:00:00+00:00' WHERE job_id = ?",
            (job_orphan["job_id"],),
        )
    conn.close()
    recovered = ottieni_job(tmp_path, job_orphan["job_id"], user_id=uid_a)
    assert recovered is not None
    assert recovered["stato"] == "failed"
    assert recovered["errore_code"] == "interrupted_after_restart"
    assert recovered["saved_chunks"] == 3
