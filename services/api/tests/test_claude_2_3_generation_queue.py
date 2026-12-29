"""Prove TDD per il punto 2.3 (Rapporto Claude 29/12/2026):
con 1 solo posto di generazione, il secondo utente resta queued (In coda) e parte
automaticamente in ordine FIFO quando si libera il posto; Annulla funziona anche in coda;
rispetta il lock GENERAZIONE_IN_CORSO condiviso con la ripetizione a voce.
"""
from __future__ import annotations

import threading
import time
import uuid

from fastapi.testclient import TestClient

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.generation.chunks import Chunk
from formazione_api.main import create_app
from formazione_api.spesa_generazione import GENERAZIONE_IN_CORSO
from test_claude_1_1_job_recovery import (
    JWT_SECRET,
    SUPABASE_URL,
    _OkMapProvider,
    _estrazione,
    _jwt,
)
from test_generation import FakeProvider


def _create_ultra_user(tmp_path, client: TestClient, label: str) -> tuple[str, dict[str, str]]:
    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, f'{label}.{uid[:6]}@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()
    return uid, headers


def _setup_app(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("GENERATION_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    app = create_app(str(tmp_path))
    return app, TestClient(app)


def _poll_track(client: TestClient, job_id: str, headers: dict, timeout_s: float = 15.0) -> tuple[dict, list[str]]:
    seen: list[str] = []
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert r.status_code == 200
        body = r.json()
        seen.append(body["status"])
        if body["status"] in ("completed", "failed", "cancelled"):
            return body, seen
        time.sleep(0.05)
    raise AssertionError(f"Timeout polling {job_id}, seen={seen}")


def test_2_3_due_utenti_contemporanei_entrambi_completed_in_ordine_fifo_senza_failed(tmp_path, monkeypatch):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid_a, h_a = _create_ultra_user(tmp_path, client, "usera")
    uid_b, h_b = _create_ultra_user(tmp_path, client, "userb")
    ext_a, ext_b = _estrazione(1), _estrazione(1)
    app.state.store.per_utente(uid_a).save(ext_a["id"], "extraction.json", ext_a)
    app.state.store.per_utente(uid_b).save(ext_b["id"], "extraction.json", ext_b)

    started_a = threading.Event()
    release_a = threading.Event()
    order: list[str] = []

    class ControlledProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            if not started_a.is_set():
                order.append("A_start")
                started_a.set()
                release_a.wait(timeout=5.0)
                order.append("A_end")
            else:
                order.append("B_start")
            return FakeProvider().module(chunk)

    app.state.generation_provider = ControlledProvider()

    try:
        r_a = client.post(f"/extractions/{ext_a['id']}/generate-jobs", json={"title": "Corso A"}, headers=h_a)
        assert r_a.status_code == 202
        job_a = r_a.json()["jobId"]
        assert started_a.wait(timeout=5.0)

        # Utente B avvia mentre A è in esecuzione: deve restare 'queued', MAI 'failed'!
        r_b = client.post(f"/extractions/{ext_b['id']}/generate-jobs", json={"title": "Corso B"}, headers=h_b)
        assert r_b.status_code == 202
        job_b = r_b.json()["jobId"]

        time.sleep(0.25)
        mid_b = client.get(f"/generation/jobs/{job_b}", headers=h_b).json()
        assert mid_b["status"] == "queued", f"Atteso queued per il secondo utente, ricevuto: {mid_b}"
    finally:
        release_a.set()
    done_a, seen_a = _poll_track(client, job_a, h_a)
    done_b, seen_b = _poll_track(client, job_b, h_b)

    assert "failed" not in seen_a and done_a["status"] == "completed"
    assert "failed" not in seen_b and done_b["status"] == "completed"
    assert order == ["A_start", "A_end", "B_start"]


def test_2_3_annulla_in_coda_funziona_e_sblocca_il_successivo(tmp_path, monkeypatch):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid_a, h_a = _create_ultra_user(tmp_path, client, "qa")
    uid_b, h_b = _create_ultra_user(tmp_path, client, "qb")
    uid_c, h_c = _create_ultra_user(tmp_path, client, "qc")
    ext_a, ext_b, ext_c = _estrazione(1), _estrazione(1), _estrazione(1)
    app.state.store.per_utente(uid_a).save(ext_a["id"], "extraction.json", ext_a)
    app.state.store.per_utente(uid_b).save(ext_b["id"], "extraction.json", ext_b)
    app.state.store.per_utente(uid_c).save(ext_c["id"], "extraction.json", ext_c)

    started_a = threading.Event()
    release_a = threading.Event()
    call_count = [0]

    class SlowFirstProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            call_count[0] += 1
            if call_count[0] == 1:
                started_a.set()
                release_a.wait(timeout=5.0)
            return FakeProvider().module(chunk)

    app.state.generation_provider = SlowFirstProvider()

    try:
        job_a = client.post(f"/extractions/{ext_a['id']}/generate-jobs", json={"title": "A"}, headers=h_a).json()["jobId"]
        assert started_a.wait(timeout=5.0)
        job_b = client.post(f"/extractions/{ext_b['id']}/generate-jobs", json={"title": "B"}, headers=h_b).json()["jobId"]
        job_c = client.post(f"/extractions/{ext_c['id']}/generate-jobs", json={"title": "C"}, headers=h_c).json()["jobId"]

        time.sleep(0.15)
        assert client.post(f"/generation/jobs/{job_b}/cancel", headers=h_b).status_code == 200
        assert client.get(f"/generation/jobs/{job_b}", headers=h_b).json()["status"] == "cancelled"
    finally:
        release_a.set()
    done_a, _ = _poll_track(client, job_a, h_a)
    done_c, seen_c = _poll_track(client, job_c, h_c)
    assert done_a["status"] == "completed"
    assert "failed" not in seen_c and done_c["status"] == "completed"
    assert call_count[0] == 2  # solo A e C eseguiti; B annullato in coda!


def test_2_3_coda_attende_rilascio_lock_condiviso_voice_recall_senza_fallire(tmp_path, monkeypatch):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid, headers = _create_ultra_user(tmp_path, client, "voicewait")
    ext = _estrazione(1)
    app.state.store.per_utente(uid).save(ext["id"], "extraction.json", ext)

    class OkProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            return FakeProvider().module(chunk)

    app.state.generation_provider = OkProvider()

    # Simula ripetizione a voce che tiene GENERAZIONE_IN_CORSO per 0.4s
    assert GENERAZIONE_IN_CORSO.acquire(blocking=False)
    try:
        r = client.post(f"/extractions/{ext['id']}/generate-jobs", json={"title": "Dopo Voce"}, headers=headers)
        assert r.status_code == 202
        job_id = r.json()["jobId"]
        time.sleep(0.25)
        st = client.get(f"/generation/jobs/{job_id}", headers=headers).json()
        assert st["status"] == "queued"
    finally:
        GENERAZIONE_IN_CORSO.release()

    done, seen = _poll_track(client, job_id, headers)
    assert "failed" not in seen and done["status"] == "completed"


def test_2_3_due_utenti_mappa_concettuale_contemporanei_entrambi_completed(tmp_path, monkeypatch):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid_a, h_a = _create_ultra_user(tmp_path, client, "mapa")
    uid_b, h_b = _create_ultra_user(tmp_path, client, "mapb")
    ext_a, ext_b = _estrazione(1), _estrazione(1)
    app.state.store.per_utente(uid_a).save(ext_a["id"], "extraction.json", ext_a)
    app.state.store.per_utente(uid_b).save(ext_b["id"], "extraction.json", ext_b)

    started_a = threading.Event()
    release_a = threading.Event()

    class SlowMapProvider(_OkMapProvider):
        def concept_tree(self, chunk: Chunk):
            if not started_a.is_set():
                started_a.set()
                release_a.wait(timeout=5.0)
            return super().concept_tree(chunk)

    app.state.concept_provider = SlowMapProvider()

    try:
        job_a = client.post(f"/extractions/{ext_a['id']}/concept-tree-jobs", json={"excludePages": []}, headers=h_a).json()["jobId"]
        assert started_a.wait(timeout=5.0)
        job_b = client.post(f"/extractions/{ext_b['id']}/concept-tree-jobs", json={"excludePages": []}, headers=h_b).json()["jobId"]
        time.sleep(0.2)
        assert client.get(f"/generation/jobs/{job_b}", headers=h_b).json()["status"] == "queued"
    finally:
        release_a.set()
    done_a, seen_a = _poll_track(client, job_a, h_a)
    done_b, seen_b = _poll_track(client, job_b, h_b)
    assert "failed" not in seen_a and done_a["status"] == "completed"
    assert "failed" not in seen_b and done_b["status"] == "completed"
