"""Test di regressione 2026-12-29: lease job mappa concettuale, stati terminali e lifecycle EmailOutboxWorker."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from formazione_api.account.db import db_transaction, inizializza_db, open_db, resolve_db_path
from formazione_api.account.db_postgres import translate_sql_for_postgres
from formazione_api.account.email_adapters import PermanentEmailError
from formazione_api.account.email_outbox import MockEmailProvider, _inserisci_outbox_idempotente
from formazione_api.account.email_outbox_worker import process_outbox_worker_tick
from formazione_api.account.postgres_migrations import POSTGRES_MIGRAZIONI
from formazione_api.generation.chunks import Chunk
from formazione_api.generation.concept import ConceptBranchDraft, ConceptNodeDraft, ConceptTreeDraft
from formazione_api.generation.jobs import completa_job, crea_o_riusa_job, fallisci_job, ottieni_job
from formazione_api.main import create_app

SUPABASE_URL = "https://collaudo-2026-12-29.medulla.test"
JWT_SECRET = "segreto-jwt-collaudo-2026-12-29-medulla!!"


def _jwt(uid: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


# =====================================================================
# DIFETTO 1 — Mappa asincrona: lease attivo > 2s, stati terminali, recovery
# =====================================================================


def test_mappa_job_running_oltre_2s_con_polling_ripetuti_completa_senza_falso_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    monkeypatch.setenv("EMAIL_OUTBOX_WORKER_ENABLED", "false")

    app = create_app(tmp_path)
    client = TestClient(app)

    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'mappa.live@medulla.test')}"}
    assert client.get("/me", headers=headers).status_code == 200
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()

    ext_id = uuid.uuid4().hex
    app.state.store.per_utente(uid).save(
        ext_id,
        "extraction.json",
        {
            "id": ext_id,
            "documentId": "doc-slow-map",
            "status": "ready",
            "blocks": [{"id": "p1-b1", "page": 1, "label": "P1", "text": "Contenuto di test per mappa lenta."}],
        },
    )

    class SlowConceptProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"
        last_usage = {"inputTokens": 150, "outputTokens": 80, "cachedInputTokens": None, "retriesTaken": 0}

        def concept_tree(self, chunk: Chunk):
            # Supera deliberatamente la soglia di 2.0s usata da ottieni_job() per rilevare job orfani.
            time.sleep(2.4)
            return ConceptTreeDraft(
                rootTitle="Medulla Collaudo Storage",
                branches=[
                    ConceptBranchDraft(
                        title="Ramo 1",
                        nodes=[ConceptNodeDraft(title="Nodo 1", summary="Sintesi 1", sourceRefs=["p1-b1"])],
                    )
                ],
            )

    app.state.concept_provider = SlowConceptProvider()

    r_start = client.post(f"/extractions/{ext_id}/concept-tree-jobs", json={"excludePages": []}, headers=headers)
    assert r_start.status_code == 202
    job_id = r_start.json()["jobId"]

    seen_statuses: list[str] = []
    final_body = None
    deadline = time.time() + 10.0
    while time.time() < deadline:
        st = client.get(f"/generation/jobs/{job_id}", headers=headers)
        assert st.status_code == 200
        body = st.json()
        seen_statuses.append(body["status"])
        # Non deve MAI passare per 'failed' mentre il worker sta elaborando con lease attivo!
        assert body["status"] != "failed", f"Falso failed osservato durante polling: {body}"
        if body["status"] == "completed":
            final_body = body
            break
        time.sleep(0.35)

    assert final_body is not None
    assert final_body["status"] == "completed"
    assert final_body["conceptTree"]["rootTitle"] == "Medulla Collaudo Storage"
    assert final_body["conceptTree"]["complete"] is True
    assert "running" in seen_statuses


def test_transizioni_terminali_vietate_e_vero_recovery_dopo_riavvio(tmp_path: Path):
    inizializza_db(resolve_db_path(tmp_path))

    # 1. failed -> completed vietata
    job_f, _ = crea_o_riusa_job(tmp_path, user_id="u1", extraction_id="ext-f", blocchi_totali=3, job_kind="concept_tree")
    assert fallisci_job(tmp_path, job_f["job_id"], stato="failed", code="interrupted_after_restart", message="Crash") is True
    assert completa_job(tmp_path, job_f["job_id"], draft_id="ext-f", blocchi_totali=3) is False
    after_f = ottieni_job(tmp_path, job_f["job_id"], user_id="u1", verifica_lease_attivo=False)
    assert after_f is not None and after_f["stato"] == "failed"

    # 2. cancelled -> completed vietata
    job_c, _ = crea_o_riusa_job(tmp_path, user_id="u1", extraction_id="ext-c", blocchi_totali=3, job_kind="concept_tree")
    assert fallisci_job(tmp_path, job_c["job_id"], stato="cancelled", code="cancelled", message="Interrotto") is True
    assert completa_job(tmp_path, job_c["job_id"], draft_id="ext-c", blocchi_totali=3) is False
    after_c = ottieni_job(tmp_path, job_c["job_id"], user_id="u1", verifica_lease_attivo=False)
    assert after_c is not None and after_c["stato"] == "cancelled"

    # 3. completed -> failed vietata
    job_ok, _ = crea_o_riusa_job(tmp_path, user_id="u1", extraction_id="ext-ok", blocchi_totali=2, job_kind="concept_tree")
    assert completa_job(tmp_path, job_ok["job_id"], draft_id="ext-ok", blocchi_totali=2) is True
    assert fallisci_job(tmp_path, job_ok["job_id"], stato="failed", code="late_err", message="Tardivo") is False
    after_ok = ottieni_job(tmp_path, job_ok["job_id"], user_id="u1", verifica_lease_attivo=False)
    assert after_ok is not None and after_ok["stato"] == "completed"

    # 4. Vero recovery dopo riavvio: job mappa rimasto 'running' senza lease attivo -> failed recuperabile
    job_orph, _ = crea_o_riusa_job(tmp_path, user_id="u1", extraction_id="ext-orph", blocchi_totali=4, saved_chunks=1, job_kind="concept_tree")
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute(
            "UPDATE draft_jobs SET stato = 'running', aggiornato_il = '2020-01-01T00:00:00+00:00' WHERE job_id = ?",
            (job_orph["job_id"],),
        )
    conn.close()
    rec = ottieni_job(tmp_path, job_orph["job_id"], user_id="u1")
    assert rec is not None
    assert rec["stato"] == "failed"
    assert rec["errore_code"] == "interrupted_after_restart"
    assert rec["saved_chunks"] == 1


# =====================================================================
# DIFETTO 2 — Lifecycle FastAPI EmailOutboxWorker, retry automatici e PG SQL
# =====================================================================


def test_fastapi_lifespan_avvia_arresta_worker_e_processa_retry_scaduti_senza_toccare_storici(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("EMAIL_OUTBOX_WORKER_ENABLED", "true")
    monkeypatch.setenv("EMAIL_OUTBOX_POLL_INTERVAL_SECONDS", "0.05")

    inizializza_db(resolve_db_path(tmp_path))
    now_dt = datetime.now(timezone.utc)
    past_iso = (now_dt - timedelta(minutes=2)).isoformat()
    future_iso = (now_dt + timedelta(hours=1)).isoformat()

    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        # 1. Record retry_wait scaduto con auto_dispatch=1 -> deve essere inviato automaticamente dal worker
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="retry-due-1",
            transaction_id="inv-due",
            tipo_destinatario="invitee",
            destinatario_email="due@example.com",
            oggetto="Retry Scaduto",
            corpo_testo="Testo",
            now_iso=past_iso,
            auto_dispatch=1,
        )
        conn.execute(
            "UPDATE email_outbox SET stato = 'retry_wait', tentativi = 1, prossimo_tentativo_il = ? WHERE dedup_key = 'retry-due-1'",
            (past_iso,),
        )
        # 2. Record retry_wait futuro -> NON deve essere inviato prima di prossimo_tentativo_il
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="retry-future-1",
            transaction_id="inv-future",
            tipo_destinatario="invitee",
            destinatario_email="future@example.com",
            oggetto="Retry Futuro",
            corpo_testo="Testo",
            now_iso=past_iso,
            auto_dispatch=1,
        )
        conn.execute(
            "UPDATE email_outbox SET stato = 'retry_wait', tentativi = 1, prossimo_tentativo_il = ? WHERE dedup_key = 'retry-future-1'",
            (future_iso,),
        )
        # 3. Record storico auto_dispatch=0 -> NON deve MAI essere toccato dal worker
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="hist-locked-1",
            transaction_id="inv-hist",
            tipo_destinatario="invitee",
            destinatario_email="hist@example.com",
            oggetto="Storico",
            corpo_testo="Testo",
            now_iso=past_iso,
            auto_dispatch=0,
        )
    conn.close()

    prov = MockEmailProvider()
    app = create_app(tmp_path)
    app.state.email_provider = prov

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        worker = app.state.email_outbox_worker
        assert worker is not None and worker.is_running is True

        deadline = time.time() + 3.0
        while time.time() < deadline and not prov.sent:
            time.sleep(0.05)

    # Dopo chiusura TestClient, il worker deve risultare arrestato correttamente
    assert worker.is_running is False
    assert worker._thread is not None and not worker._thread.is_alive()

    assert [m["to"] for m in prov.sent] == ["due@example.com"]
    conn = open_db(resolve_db_path(tmp_path))
    stati = {
        r["dedup_key"]: (r["stato"], int(r["tentativi"]), int(r["auto_dispatch"]))
        for r in conn.execute("SELECT dedup_key, stato, tentativi, auto_dispatch FROM email_outbox").fetchall()
    }
    conn.close()
    assert stati["retry-due-1"] == ("sent", 2, 1)
    assert stati["retry-future-1"] == ("retry_wait", 1, 1)
    assert stati["hist-locked-1"] == ("pending", 0, 0)


def test_worker_concorrente_errori_perm_temp_e_traduzione_sql_postgres(tmp_path: Path):
    inizializza_db(resolve_db_path(tmp_path))
    now_dt = datetime.now(timezone.utc)
    past_iso = (now_dt - timedelta(minutes=1)).isoformat()

    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        for k, mail in (("conc-1", "c1@example.com"), ("perm-1", "p1@example.com"), ("temp-1", "t1@example.com")):
            _inserisci_outbox_idempotente(
                conn,
                dedup_key=k,
                transaction_id=f"tx-{k}",
                tipo_destinatario="invitee",
                destinatario_email=mail,
                oggetto="Oggetto",
                corpo_testo="Testo",
                now_iso=past_iso,
                auto_dispatch=1,
            )
    conn.close()

    # 1. Due worker concorrenti sulla stessa coda -> 1 solo invio per 'conc-1'
    prov_conc = MockEmailProvider()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(process_outbox_worker_tick, tmp_path, worker_id="wA", provider=prov_conc, only_dedup_key="conc-1", now_utc=now_dt)
        f2 = pool.submit(process_outbox_worker_tick, tmp_path, worker_id="wB", provider=prov_conc, only_dedup_key="conc-1", now_utc=now_dt)
        assert f1.result()["sent"] + f2.result()["sent"] == 1
    assert len(prov_conc.sent) == 1

    # 2. Errore permanente -> failed; errore temporaneo -> retry_wait con backoff futuro
    class PermProv:
        def send(self, *, to_email: str, subject: str, body_text: str) -> None:
            raise PermanentEmailError("550 Invalid recipient")

    r_perm = process_outbox_worker_tick(tmp_path, provider=PermProv(), only_dedup_key="perm-1", now_utc=now_dt)
    assert r_perm["failed"] == 1

    r_temp = process_outbox_worker_tick(tmp_path, provider=MockEmailProvider(fail_always=True), only_dedup_key="temp-1", now_utc=now_dt)
    assert r_temp["retry_wait"] == 1

    conn = open_db(resolve_db_path(tmp_path))
    stati = {
        r["dedup_key"]: (r["stato"], r["prossimo_tentativo_il"])
        for r in conn.execute("SELECT dedup_key, stato, prossimo_tentativo_il FROM email_outbox").fetchall()
    }
    conn.close()
    assert stati["perm-1"][0] == "failed"
    assert stati["temp-1"][0] == "retry_wait" and stati["temp-1"][1] is not None and stati["temp-1"][1] > now_dt.isoformat()

    # 3. Verifica traduzione SQL PostgreSQL per lease, stati terminali job e claim atomico outbox + migrazioni 15/16
    assert [v for v, _, _ in POSTGRES_MIGRAZIONI] == list(range(1, 17))
    pg_job = translate_sql_for_postgres(
        "UPDATE draft_jobs SET stato = 'completed' WHERE job_id = ? AND stato IN ('queued', 'running', 'waiting_retry')"
    )
    assert "medulla_draft_jobs" in pg_job and "%s" in pg_job and "?" not in pg_job
    pg_claim = translate_sql_for_postgres(
        "UPDATE email_outbox SET locked_by = ?, locked_until = ? WHERE id = ? AND auto_dispatch = 1 AND stato IN ('pending', 'retry_wait')"
    )
    assert "medulla_email_outbox" in pg_claim and pg_claim.count("%s") == 3
    pg_lease = translate_sql_for_postgres(
        "SELECT 1 FROM generazione_lease WHERE lease_key = ? AND scade_il > ?"
    )
    assert "medulla_generazione_lease" in pg_lease and pg_lease.count("%s") == 2
