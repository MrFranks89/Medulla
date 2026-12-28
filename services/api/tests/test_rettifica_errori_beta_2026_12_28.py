"""Test di rettifica Kimi 2026-12-28: Bloccanti A, B, C1, C2, D e migrazione v16."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from formazione_api.account import corsi as corsi_mod
from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider, NoopEmailProvider, _inserisci_outbox_idempotente
from formazione_api.account.email_outbox_worker import process_outbox_worker_tick
from formazione_api.account.inviti_repo import InviteError, crea_e_invia_invito_email
from formazione_api.generation.chunks import Chunk
from formazione_api.generation.concept import (
    ConceptBranchDraft,
    ConceptMergeBranch,
    ConceptMergePlan,
    ConceptNodeDraft,
    ConceptTreeDraft,
)
from formazione_api.generation.errors import GenerationError
from formazione_api.generation.jobs import crea_o_riusa_job, imposta_waiting_retry_job
from formazione_api.main import create_app
from formazione_api.storage_gc import esegui_gc_storage
from test_generation import FakeProvider

SUPABASE_URL = "https://rettifica-2026-12-28.medulla.test"
JWT_SECRET = "segreto-jwt-rettifica-beta-2026-12-28!!"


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


def _setup_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    app = create_app(tmp_path)
    return app, TestClient(app)


# =====================================================================
# BLOCCANTE A — Protezione strutturale coda storica nel worker
# =====================================================================


def test_bloccante_a_worker_non_invia_storici_pending_e_retry_wait_ma_invia_nuovi_e_concorrenti(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid = str(uuid.uuid4())
    uid_admin = str(uuid.uuid4())
    h_u = {"Authorization": f"Bearer {_jwt(uid, 'user@medulla.test')}"}
    h_a = {"Authorization": f"Bearer {_jwt(uid_admin, 'admin@medulla.test')}"}
    assert client.get("/me", headers=h_u).status_code == 200
    assert client.get("/me", headers=h_a).status_code == 200

    past_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        # 1. Riga storica pending e riga storica retry_wait scaduta (auto_dispatch=0)
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="hist-pending-1",
            transaction_id="inv-hist-1",
            tipo_destinatario="invitee",
            destinatario_email="storico.pending@example.com",
            oggetto="Vecchio invito",
            corpo_testo="Testo storico",
            now_iso=past_iso,
            auto_dispatch=0,
        )
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="hist-retry-1",
            transaction_id="inv-hist-2",
            tipo_destinatario="invitee",
            destinatario_email="storico.retry@example.com",
            oggetto="Vecchio retry",
            corpo_testo="Testo retry",
            now_iso=past_iso,
            auto_dispatch=0,
        )
        conn.execute(
            "UPDATE email_outbox SET stato = 'retry_wait', prossimo_tentativo_il = ? WHERE dedup_key = 'hist-retry-1'",
            (past_iso,),
        )
    conn.close()

    # 2. Riga creata durante periodo noop -> annotata con auto_dispatch = 0
    with pytest.raises(InviteError) as err_noop:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="user@medulla.test",
            nome_visualizzato="Utente",
            email_destinatario="creato.in.noop@example.com",
            email_provider=NoopEmailProvider(),
        )
    assert err_noop.value.status_code == 503

    # 3. Tick completo del worker con provider reale finto -> ZERO chiamate al provider!
    prov_real = MockEmailProvider()
    rep = process_outbox_worker_tick(tmp_path, provider=prov_real)
    assert rep["claimed"] == 0
    assert rep["sent"] == 0
    assert prov_real.sent == []

    # Verifica stati storici mai marcati 'sent'
    conn = open_db(resolve_db_path(tmp_path))
    rows = {
        r["dedup_key"]: (r["stato"], r["auto_dispatch"])
        for r in conn.execute("SELECT dedup_key, stato, auto_dispatch FROM email_outbox").fetchall()
    }
    conn.close()
    assert rows["hist-pending-1"] == ("pending", 0)
    assert rows["hist-retry-1"] == ("retry_wait", 0)
    assert all(st != "sent" for st, _ in rows.values())

    # 4. Nuovo invito autorizzato con errore temporaneo + successivo retry automatico via worker
    prov_flaky = MockEmailProvider(fail_times=1)
    with pytest.raises(InviteError) as err_tmp:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="user@medulla.test",
            nome_visualizzato="Utente",
            email_destinatario="nuovo.retry@example.com",
            email_provider=prov_flaky,
        )
    assert err_tmp.value.code == "EMAIL_DELIVERY_TEMPORARY_ERROR"

    # Due worker concorrenti dopo scadenza backoff -> inviato ESATTAMENTE 1 volta, storici sempre 0!
    future_dt = datetime.now(timezone.utc) + timedelta(minutes=5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(process_outbox_worker_tick, tmp_path, worker_id="w1", provider=prov_flaky, now_utc=future_dt)
        f2 = pool.submit(process_outbox_worker_tick, tmp_path, worker_id="w2", provider=prov_flaky, now_utc=future_dt)
        r1, r2 = f1.result(), f2.result()
    assert r1["sent"] + r2["sent"] == 1
    assert [m["to"] for m in prov_flaky.sent] == ["nuovo.retry@example.com"]

    # 5. Admin email status distingue config_complete da connectivity_verified e conta storici bloccati
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_only_local")
    monkeypatch.setenv("EMAIL_FROM", "Medulla <no-reply@example.com>")
    st = client.get("/admin/email-status", headers=h_a).json()
    assert st["config_complete"] is True
    assert st["connectivity_verified"] is False
    assert st["historical_blocked_count"] >= 3
    assert st["historical_queue_auto_resend"] is False

    # 6. Verifica statica migrazione PostgreSQL 013 e rollback fail-safe
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    sql_up = (mig_dir / "013_email_outbox_auto_dispatch.sql").read_text(encoding="utf-8")
    sql_rb = (mig_dir / "013_rollback.sql").read_text(encoding="utf-8")
    assert "auto_dispatch" in sql_up
    assert "SET auto_dispatch = 0" in sql_up
    assert "VALUES (16, '016_email_outbox_auto_dispatch'" in sql_up
    assert "RAISE EXCEPTION" in sql_rb


# =====================================================================
# BLOCCANTE B — Backend job mappa: avanzamento reale, riuso cache, owner
# =====================================================================


def test_bloccante_b_concept_tree_job_avanzamento_cache_fusione_e_isolamento(tmp_path: Path, monkeypatch):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    h_a = {"Authorization": f"Bearer {_jwt(uid_a, 'map.a@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(uid_b, 'map.b@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200

    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid_a,))
    conn.close()

    ext_id = uuid.uuid4().hex
    testo_8k = ("Contenuto tecnico della mappa asincrona. " * 250)[:8000]
    ext = {
        "id": ext_id,
        "documentId": "doc-map-async",
        "status": "ready",
        "blocks": [
            {"id": "p1-b1", "page": 1, "label": "P1", "text": testo_8k},
            {"id": "p2-b1", "page": 2, "label": "P2", "text": testo_8k},
        ],
    }
    app.state.store.per_utente(uid_a).save(ext_id, "extraction.json", ext)

    map_calls: list[str] = []
    fail_merge = [True]

    class MapAsyncProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"
        last_usage = {"inputTokens": 200, "outputTokens": 100, "cachedInputTokens": None, "retriesTaken": 0}

        def concept_tree(self, chunk: Chunk):
            map_calls.append(chunk.id)
            return ConceptTreeDraft(
                rootTitle="Mappa Async",
                branches=[
                    ConceptBranchDraft(
                        title=f"Ramo {chunk.id}",
                        nodes=[ConceptNodeDraft(title="Nodo", summary="Sintesi", sourceRefs=[chunk.pieces[0].source_id])],
                    )
                ],
            )

        def concept_merge(self, payload: str):
            if fail_merge[0]:
                raise GenerationError("provider_error", "429 merge limit", causa={"statoHttp": 429}, retry_after_seconds=30)
            return ConceptMergePlan(
                branches=[ConceptMergeBranch(title="Ramo Unico", memberBranchIds=["chunk-1-b1", "chunk-2-b1"])]
            )

    app.state.concept_provider = MapAsyncProvider()

    # 1. Primo avvio: genera 2 blocchi parziali (salvati in cache!), fallisce su fusione con savedChunks=2
    r1 = client.post(f"/extractions/{ext_id}/concept-tree-jobs", json={"excludePages": []}, headers=h_a)
    assert r1.status_code == 202
    jid1 = r1.json()["jobId"]

    # Isolamento proprietario: B non può leggere né cancellare il job di A
    assert client.get(f"/generation/jobs/{jid1}", headers=h_b).status_code == 404
    assert client.post(f"/generation/jobs/{jid1}/cancel", headers=h_b).status_code == 404
    assert client.get(f"/extractions/{ext_id}/active-job?jobKind=concept_tree", headers=h_b).json()["active"] is False

    deadline = time.time() + 10.0
    final1 = None
    while time.time() < deadline:
        st = client.get(f"/generation/jobs/{jid1}", headers=h_a).json()
        if st["status"] in ("completed", "failed", "cancelled"):
            final1 = st
            break
        time.sleep(0.05)
    assert final1 is not None and final1["status"] == "failed"
    assert final1["savedChunks"] == 2
    assert len(map_calls) == 2

    # 2. Secondo avvio: riusa cache parziale (0 nuove chiamate concept_tree!) e completa con conceptTree
    fail_merge[0] = False
    r2 = client.post(f"/extractions/{ext_id}/concept-tree-jobs", json={"excludePages": []}, headers=h_a)
    assert r2.status_code == 202
    jid2 = r2.json()["jobId"]

    deadline = time.time() + 10.0
    final2 = None
    while time.time() < deadline:
        st = client.get(f"/generation/jobs/{jid2}", headers=h_a).json()
        if st["status"] in ("completed", "failed", "cancelled"):
            final2 = st
            break
        time.sleep(0.05)
    assert final2 is not None and final2["status"] == "completed"
    assert final2["conceptTree"]["rootTitle"] == "Mappa Async"
    assert len(map_calls) == 2  # nessuna rigenerazione dei blocchi già in cache!


# =====================================================================
# BLOCCANTE C1 — Controllo pagine Base allineato tra sync e async
# =====================================================================


def test_bloccante_c1_base_pagine_senza_documentPageCount_rifiutato_uguale_sync_e_async(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid = str(uuid.uuid4())
    h = {"Authorization": f"Bearer {_jwt(uid, 'base.pages@medulla.test')}"}
    assert client.get("/me", headers=h).status_code == 200

    doc_id = uuid.uuid4().hex
    ext_id = uuid.uuid4().hex
    user_store = app.state.store.per_utente(uid)
    # Documento da 40 pagine (>30), extraction priva di documentPageCount con 25 pagine selezionate (>50% di 40)
    user_store.save(doc_id, "document.json", {"id": doc_id, "name": "manuale.pdf", "pageCount": 40})
    user_store.save(
        ext_id,
        "extraction.json",
        {
            "id": ext_id,
            "documentId": doc_id,
            "status": "ready",
            "warnings": [],
            "pageCount": 25,
            "blocks": [{"id": f"p{i}-b1", "page": i, "label": f"P.{i}", "text": f"Testo pagina {i}."} for i in range(1, 26)],
        },
    )

    r_sync = client.post(f"/extractions/{ext_id}/generate", json={"title": "Sync"}, headers=h)
    r_async = client.post(f"/extractions/{ext_id}/generate-jobs", json={"title": "Async"}, headers=h)
    assert r_sync.status_code == 403
    assert r_async.status_code == 403
    assert r_sync.json()["detail"]["code"] == r_async.json()["detail"]["code"]


# =====================================================================
# BLOCCANTE C2 — GC protegge risorse durante waiting_retry
# =====================================================================


def test_bloccante_c2_gc_protegge_risorse_durante_waiting_retry(tmp_path: Path):
    conn = open_db(resolve_db_path(tmp_path))
    applica_migrazioni(conn)
    conn.close()

    ext_id = "d" * 32
    job, _ = crea_o_riusa_job(tmp_path, user_id="u-gc", extraction_id=ext_id, blocchi_totali=6, saved_chunks=2)
    imposta_waiting_retry_job(
        tmp_path,
        job["job_id"],
        retry_after_seconds=30,
        resume_at=(datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(),
        saved_chunks=2,
    )

    u_dir = tmp_path / "utenti" / "u-gc"
    u_dir.mkdir(parents=True, exist_ok=True)
    f_ext = u_dir / f"{ext_id}.extraction.json"
    f_cache = u_dir / f"{ext_id}.concept-cache.json"
    f_ripresa = u_dir / f"{ext_id}.ripresa-generazione.json"
    f_tmp = u_dir / f"{ext_id}.work.tmp"
    for f in (f_ext, f_cache, f_ripresa, f_tmp):
        f.write_text("{}", encoding="utf-8")

    rep = esegui_gc_storage(tmp_path, min_age_seconds=0, dry_run=False, now_epoch=time.time() + 7200)
    assert rep["deleted_count"] == 0
    for f in (f_ext, f_cache, f_ripresa, f_tmp):
        assert f.exists()


# =====================================================================
# BLOCCANTE D — Recupero idempotente indicizzazione (1ª e 2ª scrittura)
# =====================================================================


def test_bloccante_d_recupero_idempotente_indice_sync_e_async_senza_rigenerare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app, client = _setup_app(tmp_path, monkeypatch)
    uid = str(uuid.uuid4())
    h = {"Authorization": f"Bearer {_jwt(uid, 'idx.recover@medulla.test')}"}
    assert client.get("/me", headers=h).status_code == 200

    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()

    ext_sync = uuid.uuid4().hex
    ext_async = uuid.uuid4().hex
    user_store = app.state.store.per_utente(uid)
    for eid in (ext_sync, ext_async):
        user_store.save(
            eid,
            "extraction.json",
            {
                "id": eid,
                "documentId": "doc-idx",
                "status": "ready",
                "warnings": [],
                "pageCount": 1,
                "documentPageCount": 1,
                "blocks": [{"id": "p1-b1", "page": 1, "label": "P.1", "text": "Contenuto di verifica indicizzazione."}],
            },
        )

    ai_calls: list[str] = []

    class CountingProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk):
            ai_calls.append(chunk.id)
            return FakeProvider().module(chunk)

    app.state.generation_provider = CountingProvider()
    real_salva = corsi_mod.salva_corso_utente
    fail_on_tipo: list[str | None] = ["corso"]

    def _flaky_salva(base_dir, user_id, extraction_id, piano, tipo="corso", **kwargs):
        if fail_on_tipo[0] == tipo:
            raise corsi_mod.CoursesStorageError("DB temporaneamente bloccato")
        return real_salva(base_dir, user_id, extraction_id, piano, tipo=tipo, **kwargs)

    from formazione_api.generation import index_recovery as idx_mod
    monkeypatch.setattr(idx_mod, "salva_corso_utente", _flaky_salva)

    # 1. Sync: fallisce alla 1ª scrittura ('corso') -> 503 con draftId
    r_fail1 = client.post(f"/extractions/{ext_sync}/generate", json={"title": "Corso Sync"}, headers=h)
    assert r_fail1.status_code == 503
    det1 = r_fail1.json()["detail"]
    assert det1["code"] == "COURSES_INDEX_WRITE_ERROR"
    draft_id_sync = det1["draftId"]
    assert len(ai_calls) == 1

    # 2. Sync retry: ora fallisce alla 2ª scrittura ('estrazione') -> ancora 503, 0 nuove chiamate AI!
    fail_on_tipo[0] = "estrazione"
    r_fail2 = client.post(f"/extractions/{ext_sync}/generate", json={"title": "Corso Sync"}, headers=h)
    assert r_fail2.status_code == 503
    assert r_fail2.json()["detail"]["draftId"] == draft_id_sync
    assert len(ai_calls) == 1

    # 3. Sync retry: DB ripristinato -> 201 con STESSO draftId, 0 nuove chiamate AI, 0 duplicati!
    fail_on_tipo[0] = None
    r_ok = client.post(f"/extractions/{ext_sync}/generate", json={"title": "Corso Sync"}, headers=h)
    assert r_ok.status_code == 201
    assert r_ok.json()["id"] == draft_id_sync
    assert len(ai_calls) == 1

    # 4. Async: fallisce alla 2ª scrittura ('estrazione') -> job failed con draftId; retry -> completed stesso draftId, 0 nuove chiamate AI!
    fail_on_tipo[0] = "estrazione"
    r_job1 = client.post(f"/extractions/{ext_async}/generate-jobs", json={"title": "Corso Async"}, headers=h)
    assert r_job1.status_code == 202
    jid = r_job1.json()["jobId"]
    deadline = time.time() + 10.0
    job_fail = None
    while time.time() < deadline:
        st = client.get(f"/generation/jobs/{jid}", headers=h).json()
        if st["status"] in ("completed", "failed", "cancelled"):
            job_fail = st
            break
        time.sleep(0.05)
    assert job_fail is not None and job_fail["status"] == "failed"
    assert job_fail["error"]["code"] == "COURSES_INDEX_WRITE_ERROR"
    draft_id_async = job_fail["draftId"]
    assert draft_id_async is not None
    assert len(ai_calls) == 2

    fail_on_tipo[0] = None
    r_job2 = client.post(f"/extractions/{ext_async}/generate-jobs", json={"title": "Corso Async"}, headers=h)
    assert r_job2.status_code == 202
    body2 = r_job2.json()
    assert body2["status"] == "completed"
    assert body2["draftId"] == draft_id_async
    assert len(ai_calls) == 2

    # Verifica nessun duplicato in /account/courses (esattamente 2 corsi: sync + async)
    corsi = client.get("/account/courses", headers=h).json()["courses"]
    ids = [c["extractionId"] for c in corsi]
    assert sorted(ids) == sorted([draft_id_sync, draft_id_async])
