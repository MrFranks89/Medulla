"""Test di rettifica P0/P1 (Validazione Kimi 2026-12-24):
- P0: Heartbeat lease DB oltre TTL, owner isolation, perdita lease controllata, 429+2/22 con heartbeat
- P0: STORAGE_BACKEND=supabase accettato dalla factory, s3 rifiutato
- P1: Rimborso/chargeback disattiva piano pagante (proteggendo acquisti validi successivi) + audit_cambi_piano
- P1: Estrazione Pro fallita compensa solo la nuova quota mensile (mai quota preesistente o Base)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.pagamenti import elabora_evento_webhook, storico_audit_cambi_piano
from formazione_api.account.quote_mensili import ottieni_quota_mensile
from formazione_api.generation.causa import errore_fornitore
from formazione_api.generation.chunks import Chunk, plan_chunks
from formazione_api.generation.coordinatore import (
    GenerationLeaseConflict,
    acquisisci_lease_generazione,
    rilascia_lease_generazione,
    rinnova_lease_generazione,
)
from formazione_api.generation.errors import GenerationError
from formazione_api.generation.pipeline import generate
from formazione_api.main import create_app
from formazione_api.ripresa_generazione import Ripresa, SUFFISSO
from formazione_api.storage import Store
from formazione_api.storage_backend import (
    InMemoryStorageBackend,
    StorageBackendError,
    SupabaseStorageBackend,
    create_storage_backend,
)
from test_generation import FakeProvider

SUPABASE_URL = "https://medulla-rect.supabase.co"
JWT_SECRET = "segreto_jwt_rettifica_beta_p0_p1_2026!!"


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


def _estrazione_multiblocco(n_blocchi: int) -> dict:
    testo = ("Contenuto tecnico dettagliato del capitolo. " * 200)[:8000]
    return {
        "id": uuid.uuid4().hex,
        "documentId": "doc-rect",
        "status": "ready",
        "warnings": [],
        "pageCount": n_blocchi,
        "documentPageCount": n_blocchi,
        "blocks": [{"id": f"p{i}-b1", "page": i, "label": f"Sezione {i}", "text": testo} for i in range(1, n_blocchi + 1)],
    }


# ---------------------------------------------------------------------------
# P0: LEASE HEARTBEAT (7 casi obbligatori §2)
# ---------------------------------------------------------------------------


def test_p0_1_2_3_heartbeat_mantiene_lease_oltre_ttl_stessa_estrazione_e_altro_utente(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATION_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("GENERATION_LEASE_TTL_SECONDS", "1")

    with acquisisci_lease_generazione(
        tmp_path,
        user_id="u1",
        extraction_id="e1",
        heartbeat_interval=0.2,
    ) as lease:
        # Simula chiamata provider bloccata oltre il TTL (1.4s > 1s): heartbeat rinnova!
        time.sleep(1.4)
        assert lease.renew_count >= 2
        assert not lease.is_lost()

        # 1. Stessa estrazione oltre TTL -> SEMPRE rifiutata
        with pytest.raises(GenerationLeaseConflict) as err_same:
            with acquisisci_lease_generazione(tmp_path, user_id="u1", extraction_id="e1"):
                pass
        assert err_same.value.code == "generation_in_progress"

        # 2. Altro utente oltre TTL -> slot provider ancora occupato
        with pytest.raises(GenerationLeaseConflict) as err_other:
            with acquisisci_lease_generazione(tmp_path, user_id="u2", extraction_id="e2"):
                pass
        assert err_other.value.code == "generation_queued_busy"


def test_p0_4_crash_reale_senza_heartbeat_recovery_dopo_scadenza(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATION_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("GENERATION_LEASE_TTL_SECONDS", "2")
    now = datetime.now(timezone.utc)
    scaduto = (now - timedelta(seconds=5)).isoformat()
    conn = open_db(resolve_db_path(tmp_path))
    applica_migrazioni(conn)
    with db_transaction(conn):
        for k in ("extraction:u1:e1", "provider_slot:0"):
            conn.execute(
                """
                INSERT INTO generazione_lease (lease_key, owner_token, user_id, extraction_id, stato, creato_il, scade_il)
                VALUES (?, 'crashed-owner', 'u1', 'e1', 'running', ?, ?)
                """,
                (k, scaduto, scaduto),
            )
    conn.close()

    with acquisisci_lease_generazione(tmp_path, user_id="u1", extraction_id="e1") as lease:
        assert lease.owner_token != "crashed-owner"


def test_p0_5_owner_vecchio_non_puo_rinnovare_ne_rilasciare_lease_nuovo(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATION_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("GENERATION_LEASE_TTL_SECONDS", "60")

    with acquisisci_lease_generazione(tmp_path, user_id="u1", extraction_id="e1", heartbeat_interval=10.0) as new_lease:
        old_token = "old-dead-owner-token"
        # Rinnovo da vecchio owner fallisce
        assert rinnova_lease_generazione(tmp_path, old_token) is False
        # Rilascio da vecchio owner cancella 0 righe
        assert rilascia_lease_generazione(tmp_path, old_token) == 0
        # Il nuovo lease è ancora vivo e blocca altri chiamanti
        with pytest.raises(GenerationLeaseConflict):
            with acquisisci_lease_generazione(tmp_path, user_id="u1", extraction_id="e1"):
                pass
        assert new_lease.renew() is True


def test_p0_6_perdita_lease_durante_corsa_arresta_senza_ulteriori_chiamate(tmp_path):
    ext = _estrazione_multiblocco(4)
    chiamate: list[str] = []

    with acquisisci_lease_generazione(tmp_path, user_id="u1", extraction_id=ext["id"], heartbeat_interval=0.1) as lease:
        class ProviderChePerdeLease:
            provider_name = "groq"
            model = "openai/gpt-oss-20b"

            def module(self, chunk: Chunk) -> dict:
                chiamate.append(chunk.id)
                if len(chiamate) == 1:
                    # Simula perdita del lease (es. rimosso dal DB da altro coordinatore)
                    rilascia_lease_generazione(tmp_path, lease.owner_token)
                    assert lease.renew() is False
                return FakeProvider().module(chunk)

        with pytest.raises(GenerationError) as exc:
            generate(ext, ProviderChePerdeLease(), title="Corso", verifica_lease=lease.is_lost)
        assert exc.value.code == "generation_lease_lost"
        # Nessuna ulteriore chiamata provider dopo la perdita del lease!
        assert len(chiamate) == 1


def test_p0_7_ripresa_429_2_di_22_con_heartbeat_attivo(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    monkeypatch.setenv("GENERATION_LEASE_TTL_SECONDS", "2")
    ext = _estrazione_multiblocco(22)
    chunks = plan_chunks(ext["blocks"])
    remote_backend = InMemoryStorageBackend()
    store = Store(tmp_path, backend=remote_backend)
    store.save(ext["id"], "extraction.json", ext)

    calls_run1: list[str] = []

    class Provider429:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            calls_run1.append(chunk.id)
            if len(calls_run1) == 3:
                req = httpx.Request("POST", "https://api.example.test/v1/chat/completions")
                resp = httpx.Response(429, request=req, headers={"Retry-After": "30"}, json={"error": {"message": "RL"}})
                err = Exception("429")
                err.status_code = 429
                err.response = resp
                raise errore_fornitore(self.provider_name, err)
            return FakeProvider().module(chunk)

    app = create_app(tmp_path)
    app.state.store = store
    app.state.generation_provider = Provider429()
    client = TestClient(app)

    r1 = client.post(f"/extractions/{ext['id']}/generate", json={"title": "Test 22"})
    assert r1.status_code == 502
    assert r1.json()["detail"]["savedChunks"] == 2

    # Ripresa con heartbeat attivo dopo scadenza cooldown
    monkeypatch.setattr(Ripresa, "attesa_residua", lambda self, now_utc=None: None)
    calls_run2: list[str] = []

    class ProviderOk:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict:
            calls_run2.append(chunk.id)
            return FakeProvider().module(chunk)

    app.state.generation_provider = ProviderOk()
    r2 = client.post(f"/extractions/{ext['id']}/generate", json={"title": "Test 22"})
    assert r2.status_code == 201
    assert len(calls_run2) == 20
    assert chunks[0].id not in calls_run2 and chunks[1].id not in calls_run2


# ---------------------------------------------------------------------------
# P0: STORAGE_BACKEND=supabase accettato dalla factory, s3 rifiutato (§3)
# ---------------------------------------------------------------------------


def test_p0_storage_backend_factory_accetta_supabase_e_rifiuta_s3(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key-not-real")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "medulla-private")
    backend = create_storage_backend(tmp_path)
    assert isinstance(backend, SupabaseStorageBackend)
    assert backend.is_remote is True

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    with pytest.raises(StorageBackendError):
        create_storage_backend(tmp_path)


# ---------------------------------------------------------------------------
# P1: RIMBORSO/CHARGEBACK DISATTIVA PIANO PAGANTE + AUDIT CAMBI PIANO (§4)
# ---------------------------------------------------------------------------


def test_p1_rimborso_e_chargeback_downgrade_piano_e_protezione_acquisto_valido(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("PRO_PRICE_EUR_CENTS", "1000")
    monkeypatch.setenv("ULTRA_PRICE_EUR_CENTS", "2000")

    app = create_app(str(tmp_path))
    client = TestClient(app)

    uid_pro = str(uuid.uuid4())
    uid_ultra = str(uuid.uuid4())
    h_pro = {"Authorization": f"Bearer {_jwt(uid_pro, 'pro.ref@medulla.test')}"}
    h_ultra = {"Authorization": f"Bearer {_jwt(uid_ultra, 'ultra.ref@medulla.test')}"}
    assert client.get("/me", headers=h_pro).status_code == 200
    assert client.get("/me", headers=h_ultra).status_code == 200

    # 1. Pro -> payment.completed -> payment.refunded -> torna a base + audit
    elabora_evento_webhook(tmp_path, payload={"event_id": "e_p1", "event_type": "payment.completed", "transaction_id": "t_p1", "user_id": uid_pro, "piano": "pro"})
    assert client.get("/me", headers=h_pro).json()["piano_effettivo"] == "pro"
    res_rf = elabora_evento_webhook(tmp_path, payload={"event_id": "e_p1_rf", "event_type": "payment.refunded", "transaction_id": "t_p1", "user_id": uid_pro, "piano": "pro"})
    assert res_rf["piano_aggiornato"] == "base"
    assert client.get("/me", headers=h_pro).json()["piano_effettivo"] == "base"

    # Evento rimborso duplicato -> idempotente, nessuna doppia riga audit
    res_dup = elabora_evento_webhook(tmp_path, payload={"event_id": "e_p1_rf_dup", "event_type": "payment.refunded", "transaction_id": "t_p1", "user_id": uid_pro, "piano": "pro"})
    assert res_dup["idempotent"] is True
    audit_pro = storico_audit_cambi_piano(tmp_path, uid_pro)
    assert [a["motivo"] for a in audit_pro] == ["payment_completed", "payment_refunded"]
    assert audit_pro[-1]["piano_precedente"] == "pro" and audit_pro[-1]["piano_nuovo"] == "base"

    # 2. Ultra -> chargeback -> torna a base + audit
    elabora_evento_webhook(tmp_path, payload={"event_id": "e_u1", "event_type": "payment.completed", "transaction_id": "t_u1", "user_id": uid_ultra, "piano": "ultra"})
    assert client.get("/me", headers=h_ultra).json()["piano_effettivo"] == "ultra"
    elabora_evento_webhook(tmp_path, payload={"event_id": "e_u1_cb", "event_type": "payment.chargeback", "transaction_id": "t_u1", "user_id": uid_ultra, "piano": "ultra"})
    assert client.get("/me", headers=h_ultra).json()["piano_effettivo"] == "base"

    # 3. Protezione acquisto successivo valido: Pro1 + Ultra2 validi -> rimborso Pro1 NON abbassa Ultra2!
    elabora_evento_webhook(tmp_path, payload={"event_id": "e_u2_p", "event_type": "payment.completed", "transaction_id": "t_u2_p", "user_id": uid_ultra, "piano": "pro"})
    elabora_evento_webhook(tmp_path, payload={"event_id": "e_u2_u", "event_type": "payment.completed", "transaction_id": "t_u2_u", "user_id": uid_ultra, "piano": "ultra"})
    assert client.get("/me", headers=h_ultra).json()["piano_effettivo"] == "ultra"
    res_prot = elabora_evento_webhook(tmp_path, payload={"event_id": "e_u2_p_rf", "event_type": "payment.refunded", "transaction_id": "t_u2_p", "user_id": uid_ultra, "piano": "pro"})
    assert res_prot["piano_aggiornato"] == "ultra"
    assert client.get("/me", headers=h_ultra).json()["piano_effettivo"] == "ultra"


# ---------------------------------------------------------------------------
# P1: ESTRAZIONE PRO FALLITA COMPENSA SOLO LA NUOVA QUOTA MENSILE (§5)
# ---------------------------------------------------------------------------


def test_p1_estrazione_pro_fallita_compensa_nuova_quota_ma_preserva_preesistente(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)

    app = create_app(str(tmp_path))
    client = TestClient(app)

    uid_pro = str(uuid.uuid4())
    h_pro = {"Authorization": f"Bearer {_jwt(uid_pro, 'pro.quota@medulla.test')}"}
    assert client.get("/me", headers=h_pro).status_code == 200
    elabora_evento_webhook(tmp_path, payload={"event_id": "ev_qp", "event_type": "payment.completed", "transaction_id": "tx_qp", "user_id": uid_pro, "piano": "pro"})

    # Carica un documento TXT valido (su Pro l'upload non consuma la quota)
    r_up = client.post("/documents", files={"file": ("appunti.txt", io.BytesIO(b"Testo di prova per estrazione Pro."), "text/plain")}, headers=h_pro)
    assert r_up.status_code == 201
    doc_id = r_up.json()["id"]
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 0

    # 1. Fallimento durante estrazione (native_extract solleva errore) -> quota compensata a 0!
    monkeypatch.setattr("formazione_api.routes.native_extract", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("OCR down")))
    r_fail1 = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro)
    assert r_fail1.status_code == 503
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 0

    # 2. Fallimento durante store.save -> quota compensata a 0!
    monkeypatch.setattr("formazione_api.routes.native_extract", lambda *a, **k: ([{"id": "b1", "page": 1, "label": "P1", "text": "ok"}], [], "ready"))
    orig_save = Store.save

    def _save_boom(self, identifier, suffix, *args, **kwargs):
        if suffix == "extraction.json":
            raise OSError("disk full")
        return orig_save(self, identifier, suffix, *args, **kwargs)

    monkeypatch.setattr(Store, "save", _save_boom)
    r_fail2 = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro)
    assert r_fail2.status_code == 422
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 0

    # 3. Estrazione riuscita -> quota consumata (1) e NON compensata
    monkeypatch.setattr(Store, "save", orig_save)
    r_ok = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro)
    assert r_ok.status_code == 201
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 1

    # 4. Secondo tentativo fallito sullo STESSO documento con quota già preesistente -> NON cancella la quota legittima!
    monkeypatch.setattr("formazione_api.routes.native_extract", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("transient")))
    r_fail_after = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro)
    assert r_fail_after.status_code == 503
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 1
