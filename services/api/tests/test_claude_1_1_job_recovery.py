"""Prove TDD per il punto 1.1 (Rapporto Claude 29/12/2026):
job bloccati in queued/waiting_retry dopo riavvio, annullamento su DB,
esecutore vivo in pausa lunga, isolamento corso vs mappa concettuale.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
import time
import uuid

from fastapi.testclient import TestClient
import jwt

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.generation.chunks import Chunk
from formazione_api.generation.concept import (
    ConceptBranchDraft,
    ConceptMergeBranch,
    ConceptMergePlan,
    ConceptNodeDraft,
    ConceptTreeDraft,
)
from formazione_api.generation.coordinatore import acquisisci_lease_generazione
from formazione_api.generation.errors import GenerationError
from formazione_api.generation.jobs import crea_o_riusa_job, imposta_waiting_retry_job, ottieni_job
from formazione_api.main import create_app
from test_generation import FakeProvider

SUPABASE_URL = "https://medulla-1-1.supabase.co"
JWT_SECRET = "segreto_jwt_claude_1_1_recovery_2026!!"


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


def _estrazione(n_blocchi: int = 2) -> dict:
    testo = ("Contenuto tecnico del documento per verifica ripresa asincrona. " * 180)[:6500]
    return {
        "id": uuid.uuid4().hex,
        "documentId": f"doc-{uuid.uuid4().hex[:8]}",
        "status": "ready",
        "warnings": [],
        "pageCount": n_blocchi,
        "documentPageCount": n_blocchi,
        "blocks": [
            {"id": f"p{i}-b1", "page": i, "label": f"Sezione {i}", "text": testo}
            for i in range(1, n_blocchi + 1)
        ],
    }


def _setup_ultra_user(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")

    app = create_app(str(tmp_path))
    client = TestClient(app)
    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, f'u.{uid[:6]}@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()
    return app, client, uid, headers


def _poll_until_terminal(client: TestClient, job_id: str, headers: dict, timeout_s: float = 10.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"Timeout polling job {job_id}")


class _OkCourseProvider:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"

    def module(self, chunk: Chunk) -> dict:
        return FakeProvider().module(chunk)


class _OkMapProvider:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"
    last_usage = {"inputTokens": 120, "outputTokens": 80, "cachedInputTokens": None, "retriesTaken": 0}

    def concept_tree(self, chunk: Chunk):
        return ConceptTreeDraft(
            rootTitle="Mappa Ripresa",
            branches=[
                ConceptBranchDraft(
                    title=f"Ramo {chunk.id}",
                    nodes=[
                        ConceptNodeDraft(
                            title="Concetto",
                            summary="Sintesi verificata",
                            sourceRefs=[chunk.pieces[0].source_id],
                        )
                    ],
                )
            ],
        )

    def concept_merge(self, payload: str):
        return ConceptMergePlan(
            branches=[ConceptMergeBranch(title="Ramo Unico", memberBranchIds=["chunk-1-b1", "chunk-2-b1"])]
        )


def _insert_stale_job(tmp_path, *, uid: str, ext_id: str, stato: str, job_kind: str = "course") -> str:
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    job, _ = crea_o_riusa_job(
        tmp_path, user_id=uid, extraction_id=ext_id, blocchi_totali=2, saved_chunks=1, job_kind=job_kind
    )
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        if stato == "waiting_retry":
            conn.execute(
                """
                UPDATE draft_jobs
                SET stato = 'waiting_retry', retry_after_seconds = 30, resume_at = ?,
                    creato_il = ?, aggiornato_il = ?
                WHERE job_id = ?
                """,
                (yesterday, yesterday, yesterday, job["job_id"]),
            )
        else:
            conn.execute(
                "UPDATE draft_jobs SET stato = ?, creato_il = ?, aggiornato_il = ? WHERE job_id = ?",
                (stato, yesterday, yesterday, job["job_id"]),
            )
    conn.close()
    return job["job_id"]


def test_1_1_corso_waiting_retry_e_queued_di_ieri_nuova_istanza_riparte_e_completa(tmp_path, monkeypatch):
    for stato_morto in ("waiting_retry", "queued"):
        _, _, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)
        ext = _estrazione(1)
        # Nuova istanza app dopo ipotetico riavvio server
        app2 = create_app(str(tmp_path))
        app2.state.generation_provider = _OkCourseProvider()
        app2.state.store.per_utente(uid).save(ext["id"], "extraction.json", ext)
        old_id = _insert_stale_job(tmp_path, uid=uid, ext_id=ext["id"], stato=stato_morto, job_kind="course")

        client2 = TestClient(app2)
        r = client2.post(
            f"/extractions/{ext['id']}/generate-jobs",
            json={"title": f"Corso da {stato_morto}"},
            headers=headers,
        )
        assert r.status_code == 202
        new_id = r.json()["jobId"]
        assert new_id != old_id, f"Riusato job morto in stato {stato_morto} invece di crearne uno nuovo"

        old_rec = ottieni_job(tmp_path, old_id, user_id=uid, verifica_lease_attivo=False)
        assert old_rec is not None and old_rec["stato"] == "failed"
        assert old_rec["errore_code"] == "interrupted_after_restart"

        done = _poll_until_terminal(client2, new_id, headers)
        assert done["status"] == "completed"
        assert done["draftId"] is not None


def test_1_1_mappa_waiting_retry_e_queued_di_ieri_nuova_istanza_riparte_e_completa(tmp_path, monkeypatch):
    for stato_morto in ("waiting_retry", "queued"):
        _, _, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)
        ext = _estrazione(1)
        app2 = create_app(str(tmp_path))
        app2.state.concept_provider = _OkMapProvider()
        app2.state.store.per_utente(uid).save(ext["id"], "extraction.json", ext)
        old_id = _insert_stale_job(tmp_path, uid=uid, ext_id=ext["id"], stato=stato_morto, job_kind="concept_tree")

        client2 = TestClient(app2)
        r = client2.post(
            f"/extractions/{ext['id']}/concept-tree-jobs",
            json={"excludePages": []},
            headers=headers,
        )
        assert r.status_code == 202
        new_id = r.json()["jobId"]
        assert new_id != old_id, f"Riusato job mappa morto in stato {stato_morto}"

        done = _poll_until_terminal(client2, new_id, headers)
        assert done["status"] == "completed"
        assert done.get("conceptTree") is not None


def test_1_1_annulla_job_morto_corso_e_mappa_marca_cancelled_su_db_e_permette_riavvio(tmp_path, monkeypatch):
    app, client, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)
    app.state.generation_provider = _OkCourseProvider()
    app.state.concept_provider = _OkMapProvider()

    # 1) Corso senza esecutore (appena inserito in DB come waiting_retry, nessun thread vivo)
    ext_c = _estrazione(1)
    app.state.store.per_utente(uid).save(ext_c["id"], "extraction.json", ext_c)
    dead_c, _ = crea_o_riusa_job(tmp_path, user_id=uid, extraction_id=ext_c["id"], blocchi_totali=1, job_kind="course")
    imposta_waiting_retry_job(
        tmp_path,
        dead_c["job_id"],
        retry_after_seconds=60,
        resume_at=(datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
    )

    rc = client.post(f"/generation/jobs/{dead_c['job_id']}/cancel", headers=headers)
    assert rc.status_code == 200
    st_c = ottieni_job(tmp_path, dead_c["job_id"], user_id=uid, verifica_lease_attivo=False)
    assert st_c is not None and st_c["stato"] == "cancelled"

    r_new_c = client.post(f"/extractions/{ext_c['id']}/generate-jobs", json={"title": "Dopo Annulla"}, headers=headers)
    assert r_new_c.status_code == 202
    assert r_new_c.json()["jobId"] != dead_c["job_id"]
    assert _poll_until_terminal(client, r_new_c.json()["jobId"], headers)["status"] == "completed"

    # 2) Mappa concettuale senza esecutore
    ext_m = _estrazione(1)
    app.state.store.per_utente(uid).save(ext_m["id"], "extraction.json", ext_m)
    dead_m, _ = crea_o_riusa_job(
        tmp_path, user_id=uid, extraction_id=ext_m["id"], blocchi_totali=1, job_kind="concept_tree"
    )
    imposta_waiting_retry_job(
        tmp_path,
        dead_m["job_id"],
        retry_after_seconds=60,
        resume_at=(datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
    )

    rm = client.post(f"/generation/jobs/{dead_m['job_id']}/cancel", headers=headers)
    assert rm.status_code == 200
    st_m = ottieni_job(tmp_path, dead_m["job_id"], user_id=uid, verifica_lease_attivo=False)
    assert st_m is not None and st_m["stato"] == "cancelled"

    r_new_m = client.post(f"/extractions/{ext_m['id']}/concept-tree-jobs", json={"excludePages": []}, headers=headers)
    assert r_new_m.status_code == 202
    assert r_new_m.json()["jobId"] != dead_m["job_id"]
    assert _poll_until_terminal(client, r_new_m.json()["jobId"], headers)["status"] == "completed"


def test_1_1_esecutore_vivo_in_waiting_retry_lungo_non_dichiarato_morto_corso_e_mappa(tmp_path, monkeypatch):
    # Heartbeat rapido (0.2s) e soglia stale breve (0.9s), pausa simulata 2.0s (> stale!):
    # l'esecutore vivo rinnova il battito e NON viene mai dichiarato interrotto.
    monkeypatch.setenv("GENERATION_JOB_HEARTBEAT_SECONDS", "0.2")
    monkeypatch.setenv("GENERATION_JOB_STALE_SECONDS", "0.9")

    app, client, uid, headers = _setup_ultra_user(tmp_path, monkeypatch)

    # --- 1) Corso con pausa 429 di 2.0s ---
    ext_c = _estrazione(1)
    app.state.store.per_utente(uid).save(ext_c["id"], "extraction.json", ext_c)
    pause_started_c = threading.Event()
    calls_c = [0]

    class SlowRetryCourseProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            calls_c[0] += 1
            if calls_c[0] == 1:
                pause_started_c.set()
                raise GenerationError("provider_error", "429", causa={"statoHttp": 429}, retry_after_seconds=2)
            return FakeProvider().module(chunk)

    app.state.generation_provider = SlowRetryCourseProvider()
    rc = client.post(f"/extractions/{ext_c['id']}/generate-jobs", json={"title": "Corso Pausa Viva"}, headers=headers)
    assert rc.status_code == 202
    jid_c = rc.json()["jobId"]
    assert pause_started_c.wait(timeout=5.0)
    time.sleep(1.3)  # supera stale=0.9s mentre è in waiting_retry vivo
    poll_mid = client.get(f"/generation/jobs/{jid_c}", headers=headers).json()
    assert poll_mid["status"] in ("waiting_retry", "running", "completed")
    assert poll_mid["status"] != "failed"
    done_c = _poll_until_terminal(client, jid_c, headers, timeout_s=12.0)
    assert done_c["status"] == "completed"

    # --- 2) Mappa concettuale con pausa 429 di 2.0s ---
    ext_m = _estrazione(1)
    app.state.store.per_utente(uid).save(ext_m["id"], "extraction.json", ext_m)
    pause_started_m = threading.Event()
    calls_m = [0]

    class SlowRetryMapProvider(_OkMapProvider):
        def concept_tree(self, chunk: Chunk):
            calls_m[0] += 1
            if calls_m[0] == 1:
                pause_started_m.set()
                raise GenerationError("provider_error", "429", causa={"statoHttp": 429}, retry_after_seconds=2)
            return super().concept_tree(chunk)

    app.state.concept_provider = SlowRetryMapProvider()
    rm = client.post(f"/extractions/{ext_m['id']}/concept-tree-jobs", json={"excludePages": []}, headers=headers)
    assert rm.status_code == 202
    jid_m = rm.json()["jobId"]
    assert pause_started_m.wait(timeout=5.0)
    time.sleep(1.3)  # supera stale=0.9s mentre è in waiting_retry vivo
    poll_mid_m = client.get(f"/generation/jobs/{jid_m}", headers=headers).json()
    assert poll_mid_m["status"] in ("waiting_retry", "running", "completed")
    assert poll_mid_m["status"] != "failed"
    done_m = _poll_until_terminal(client, jid_m, headers, timeout_s=12.0)
    assert done_m["status"] == "completed"


def test_1_1_lease_estrazione_condiviso_non_maschera_job_corso_morto(tmp_path, monkeypatch):
    """Una mappa/lease sull'estrazione non deve far sembrare vivo un job corso morto dello stesso documento."""
    _, _, uid, _ = _setup_ultra_user(tmp_path, monkeypatch)
    ext_id = uuid.uuid4().hex
    dead_course_id = _insert_stale_job(tmp_path, uid=uid, ext_id=ext_id, stato="running", job_kind="course")

    with acquisisci_lease_generazione(tmp_path, user_id=uid, extraction_id=ext_id):
        rec = ottieni_job(tmp_path, dead_course_id, user_id=uid)
        assert rec is not None
        assert rec["stato"] == "failed"
        assert rec["errore_code"] == "interrupted_after_restart"
