"""Prove TDD per il punto 1.2 (Rapporto Claude 29/12/2026):
salvataggio/indicizzazione rallentati di 4 secondi con polling continuo.
Con soglia stale < 2s (1.5s) e heartbeat rapido (0.3s), il job deve restare vivo
fino al salvataggio e completamento inclusi, senza mai passare per failed.
"""
from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient

from formazione_api.account.db import open_db, resolve_db_path
from formazione_api.generation import jobs_routes
from test_claude_1_1_job_recovery import _OkCourseProvider, _OkMapProvider, _estrazione, _setup_ultra_user


def test_1_2_salvataggio_corso_rallentato_4s_con_polling_continuo_completa_senza_failed(tmp_path, monkeypatch):
    # Soglia stale 1.5s (< 2s e molto minore di 4s): solo un heartbeat attivo fino al salvataggio può farlo passare!
    monkeypatch.setenv("GENERATION_JOB_HEARTBEAT_SECONDS", "0.3")
    monkeypatch.setenv("GENERATION_JOB_STALE_SECONDS", "1.5")

    app, client, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)
    app.state.generation_provider = _OkCourseProvider()
    ext = _estrazione(1)
    app.state.store.per_utente(uid).save(ext["id"], "extraction.json", ext)

    orig_salva = jobs_routes.salva_bozza_e_indicizza

    def slow_salva(*args, **kwargs):
        time.sleep(4.0)
        return orig_salva(*args, **kwargs)

    monkeypatch.setattr(jobs_routes, "salva_bozza_e_indicizza", slow_salva)

    r_start = client.post(
        f"/extractions/{ext['id']}/generate-jobs",
        json={"title": "Corso Salvataggio Lento 4s"},
        headers=headers,
    )
    assert r_start.status_code == 202
    job_id = r_start.json()["jobId"]

    seen_statuses: list[str] = []
    final_body: dict | None = None
    deadline = time.time() + 15.0
    while time.time() < deadline:
        r = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert r.status_code == 200
        body = r.json()
        seen_statuses.append(body["status"])
        if body["status"] in ("completed", "failed", "cancelled"):
            final_body = body
            break
        time.sleep(0.15)

    assert "failed" not in seen_statuses, f"Stato failed intermedio rilevato durante il salvataggio: {seen_statuses}"
    assert final_body is not None and final_body["status"] == "completed"
    assert final_body["draftId"] is not None
    assert final_body.get("draft") is not None

    # Una sola bozza salvata e indicizzata per l'estrazione (verificata in DB, storage e via API account/courses)
    conn = open_db(resolve_db_path(tmp_path))
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM corsi_utente WHERE user_id = ? AND extraction_id = ?",
            (uid, ext["id"]),
        ).fetchall()
    ]
    conn.close()
    assert len(rows) == 1
    assert rows[0]["extraction_id"] == ext["id"]

    user_store = app.state.store.per_utente(uid)
    assert user_store.load(final_body["draftId"], "draft.json") is not None
    draft_files = list(user_store.root.rglob("*draft.json"))
    assert len(draft_files) == 1

    r_courses = client.get("/account/courses", headers=headers)
    assert r_courses.status_code == 200
    items = r_courses.json().get("courses") or []
    assert len(items) == 1
    assert items[0]["extractionId"] == final_body["draftId"]


def test_1_2_finalizzazione_mappa_rallentata_4s_con_polling_continuo_completa_senza_failed(tmp_path, monkeypatch):
    """Controlla la stessa finestra tra fine generazione mappa e completa_job in _run_map_job."""
    monkeypatch.setenv("GENERATION_JOB_HEARTBEAT_SECONDS", "0.3")
    monkeypatch.setenv("GENERATION_JOB_STALE_SECONDS", "1.5")

    app, client, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)
    app.state.concept_provider = _OkMapProvider()
    ext = _estrazione(1)
    app.state.store.per_utente(uid).save(ext["id"], "extraction.json", ext)

    orig_completa = jobs_routes.completa_job

    def slow_completa(*args, **kwargs):
        time.sleep(4.0)
        return orig_completa(*args, **kwargs)

    monkeypatch.setattr(jobs_routes, "completa_job", slow_completa)

    r_start = client.post(
        f"/extractions/{ext['id']}/concept-tree-jobs",
        json={"excludePages": []},
        headers=headers,
    )
    assert r_start.status_code == 202
    job_id = r_start.json()["jobId"]

    seen_statuses: list[str] = []
    final_body: dict | None = None
    deadline = time.time() + 15.0
    while time.time() < deadline:
        r = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert r.status_code == 200
        body = r.json()
        seen_statuses.append(body["status"])
        if body["status"] in ("completed", "failed", "cancelled"):
            final_body = body
            break
        time.sleep(0.15)

    assert "failed" not in seen_statuses, f"Stato failed intermedio rilevato su mappa: {seen_statuses}"
    assert final_body is not None and final_body["status"] == "completed"
    assert final_body.get("conceptTree") is not None
