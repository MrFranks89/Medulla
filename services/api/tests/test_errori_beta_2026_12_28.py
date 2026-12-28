"""Suite verifica Ordine Errori Beta 2026-12-28 (Parti A, B, C) — zero chiamate reali di rete."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

from formazione_api.account import corsi as corsi_mod
from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.email_adapters import PermanentEmailError
from formazione_api.account.email_outbox import MockEmailProvider, NoopEmailProvider
from formazione_api.account.inviti_repo import InviteError, crea_e_invia_invito_email
from formazione_api.generation.causa import errore_fornitore
from formazione_api.generation.chunks import Chunk, SourcePiece
from formazione_api.generation.concept import (
    ConceptBranchDraft,
    ConceptMergeBranch,
    ConceptMergePlan,
    ConceptNodeDraft,
    ConceptTreeDraft,
)
from formazione_api.generation.concept_multiblock import SUFFISSO_CACHE, albero_multiblocco, leggi_cache
from formazione_api.generation.errors import GenerationError
from formazione_api.generation.jobs import crea_o_riusa_job, imposta_waiting_retry_job, ottieni_job_attivo
from formazione_api.generation.pipeline import _chiama_provider_con_dimezzamento
from formazione_api.generation.rate_limit_coord import (
    USER_FRIENDLY_429_MESSAGE,
    esegui_con_coordinamento_rate_limit,
)
from formazione_api.main import create_app
from formazione_api.spesa_mappa import genera_mappa_con_tetto
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend
from test_generation import FakeProvider

SUPABASE_URL = "https://beta-2026-12-28.medulla.test"
JWT_SECRET = "segreto-jwt-errori-beta-2026-12-28!!"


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


def _setup_auth_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, admin_email: str = "admin@medulla.test"):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", admin_email)
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    app = create_app(tmp_path)
    return app, TestClient(app)


# =====================================================================
# PARTE A — Inviti email: fail-closed, stato admin, isolamento pending
# =====================================================================


def test_parte_a_inviti_fail_closed_temporaneo_permanente_e_isolamento_vecchi_pending(tmp_path: Path, monkeypatch):
    app, client = _setup_auth_app(tmp_path, monkeypatch)
    uid_u = str(uuid.uuid4())
    uid_admin = str(uuid.uuid4())
    h_u = {"Authorization": f"Bearer {_jwt(uid_u, 'utente@medulla.test')}"}
    h_a = {"Authorization": f"Bearer {_jwt(uid_admin, 'admin@medulla.test')}"}
    assert client.get("/me", headers=h_u).status_code == 200
    assert client.get("/me", headers=h_a).status_code == 200

    # 1. Provider noop -> 503 EMAIL_PROVIDER_NOT_CONFIGURED, lascia riga storica 'pending'
    with pytest.raises(InviteError) as err_noop:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid_u,
            invitante_email="utente@medulla.test",
            nome_visualizzato="Utente",
            email_destinatario="vecchio.pending@example.com",
            email_provider=NoopEmailProvider(),
        )
    assert err_noop.value.status_code == 503
    assert err_noop.value.code == "EMAIL_PROVIDER_NOT_CONFIGURED"

    # 2. Errore temporaneo provider -> retry_wait + 502 EMAIL_DELIVERY_TEMPORARY_ERROR
    class TempFailProvider:
        def send(self, to_email: str, subject: str, body_text: str) -> None:
            raise TimeoutError("SMTP temporary timeout")

    with pytest.raises(InviteError) as err_tmp:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid_u,
            invitante_email="utente@medulla.test",
            nome_visualizzato="Utente",
            email_destinatario="temp.fail@example.com",
            email_provider=TempFailProvider(),
        )
    assert err_tmp.value.status_code == 502
    assert err_tmp.value.code == "EMAIL_DELIVERY_TEMPORARY_ERROR"
    assert "smtp" not in str(err_tmp.value).lower()

    # 3. Errore permanente provider -> failed + 502 EMAIL_DELIVERY_FAILED
    class PermFailProvider:
        def send(self, to_email: str, subject: str, body_text: str) -> None:
            raise PermanentEmailError("550 User unknown")

    with pytest.raises(InviteError) as err_perm:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid_u,
            invitante_email="utente@medulla.test",
            nome_visualizzato="Utente",
            email_destinatario="perm.fail@example.com",
            email_provider=PermFailProvider(),
        )
    assert err_perm.value.status_code == 502
    assert err_perm.value.code == "EMAIL_DELIVERY_FAILED"

    # 4. Nuovo invito con provider mock configurato -> invia SOLO il nuovo invito, NON reinvia il vecchio pending!
    mock_ok = MockEmailProvider()
    esito = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id=uid_u,
        invitante_email="utente@medulla.test",
        nome_visualizzato="Utente",
        email_destinatario="nuovo.ok@example.com",
        email_provider=mock_ok,
    )
    assert esito["email_stato"] == "sent"
    destinatari_inviati = [m["to"] for m in mock_ok.sent]
    assert destinatari_inviati == ["nuovo.ok@example.com"]
    assert "vecchio.pending@example.com" not in destinatari_inviati

    # 5. Endpoint admin /admin/email-status: 403 non-admin, 200 admin senza segreti
    assert client.get("/admin/email-status", headers=h_u).status_code == 403
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("EMAIL_FROM", "Medulla <no-reply@example.com>")
    r_st = client.get("/admin/email-status", headers=h_a)
    assert r_st.status_code == 200
    body = r_st.json()
    assert body["provider"] == "resend"
    assert body["operational"] is False
    assert "RESEND_API_KEY" in body["missing_env_vars"]
    assert body["outbox_counts"]["pending"] >= 1
    assert body["outbox_counts"]["retry_wait"] >= 1
    assert body["outbox_counts"]["failed"] >= 1
    assert body["outbox_counts"]["sent"] >= 1
    assert body["historical_queue_auto_resend"] is False


# =====================================================================
# PARTE B — Corsi precedenti: errore DB -> 503, file degradati, diag admin
# =====================================================================


def test_parte_b_corsi_errore_db_503_metadati_degradati_e_diagnostica_admin(tmp_path: Path, monkeypatch):
    app, client = _setup_auth_app(tmp_path, monkeypatch)
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    uid_admin = str(uuid.uuid4())
    h_a = {"Authorization": f"Bearer {_jwt(uid_a, 'alice@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(uid_b, 'bob@medulla.test')}"}
    h_adm = {"Authorization": f"Bearer {_jwt(uid_admin, 'admin@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200
    assert client.get("/me", headers=h_adm).status_code == 200

    store_a = app.state.store.per_utente(uid_a)
    cid_ok = "a" * 32
    cid_missing = "b" * 32
    cid_unindexed = "c" * 32

    store_a.save(cid_ok, "draft.json", {"id": cid_ok, "status": "draft", "course": {"title": "Corso Valido", "modules": [{}]}})
    store_a.save(cid_unindexed, "draft.json", {"id": cid_unindexed, "status": "draft", "course": {"title": "Solo Storage"}})
    corsi_mod.salva_corso_utente(tmp_path, uid_a, cid_ok, "base", tipo="corso", raise_on_error=True)
    corsi_mod.salva_corso_utente(tmp_path, uid_a, cid_missing, "base", tipo="corso", raise_on_error=True)

    # 1. Utente A vede sia il corso sano che quello con file mancanti (mai perso in silenzio); B vede 0
    r_a = client.get("/account/courses", headers=h_a)
    assert r_a.status_code == 200
    items = {c["extractionId"]: c for c in r_a.json()["courses"]}
    assert items[cid_ok]["metadataStatus"] == "ok"
    assert items[cid_ok]["title"] == "Corso Valido"
    assert items[cid_missing]["metadataStatus"] == "missing_files"
    assert items[cid_missing]["metadataWarning"] is not None
    assert client.get("/account/courses", headers=h_b).json()["courses"] == []

    # 2. Diagnostica admin read-only (dry-run riconciliazione, nessuna mutazione)
    assert client.get(f"/admin/users/{uid_a}/courses-diagnostics", headers=h_a).status_code == 403
    r_diag = client.get(f"/admin/users/{uid_a}/courses-diagnostics", headers=h_adm)
    assert r_diag.status_code == 200
    diag = r_diag.json()
    assert diag["readOnly"] is True
    assert diag["coursesApi"]["count"] == 2
    assert diag["coursesApi"]["degradedCount"] == 1
    assert cid_unindexed in diag["unindexedInStorage"]

    # 3. Errore DB su GET /account/courses -> 503 COURSES_DB_UNAVAILABLE (mai 200 [])
    monkeypatch.setattr(corsi_mod, "open_db", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("DB down")))
    r_err = client.get("/account/courses", headers=h_a)
    assert r_err.status_code == 503
    assert r_err.json()["detail"]["code"] == "COURSES_DB_UNAVAILABLE"


# =====================================================================
# PARTE C — 429, backoff+jitter, split cooldown, cache mappa & async jobs
# =====================================================================


def test_parte_c_rate_limit_coord_retry_after_e_backoff_con_jitter(monkeypatch):
    monkeypatch.setenv("AI_MAX_INLINE_WAIT_SECONDS", "30")
    sleeps: list[float] = []
    now_t = [1000.0]

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        now_t[0] += sec

    # 1. Rispetta Retry-After esatto prima del retry
    attempts = [0]

    def call_with_retry_after():
        attempts[0] += 1
        if attempts[0] == 1:
            raise GenerationError("provider_error", "429", causa={"statoHttp": 429}, retry_after_seconds=4)
        return "ok"

    res = esegui_con_coordinamento_rate_limit(
        call_with_retry_after,
        chunk_id="chunk-1",
        sleep_fn=fake_sleep,
        clock_fn=lambda: now_t[0],
        jitter_fn=lambda a, b: 0.25,
    )
    assert res == "ok"
    assert sleeps == [4.0]

    # 2. Senza Retry-After usa backoff esponenziale + jitter con tetto tentativi
    sleeps2: list[float] = []
    attempts2 = [0]

    def always_429():
        attempts2[0] += 1
        raise GenerationError("provider_error", "429 rate limit", causa={"statoHttp": 429})

    with pytest.raises(GenerationError):
        esegui_con_coordinamento_rate_limit(
            always_429,
            chunk_id="chunk-2",
            max_retries=2,
            sleep_fn=sleeps2.append,
            clock_fn=lambda: 2000.0,
            jitter_fn=lambda a, b: 0.5,
        )
    assert attempts2[0] == 3
    assert len(sleeps2) == 2
    assert sleeps2[1] > sleeps2[0]


def test_parte_c_tpm_429_attende_prima_di_dimezzare_senza_burst(monkeypatch):
    monkeypatch.setenv("AI_MAX_INLINE_WAIT_SECONDS", "10")
    events: list[tuple[str, str | float]] = []
    chunk = Chunk("chunk-1", (SourcePiece("p1-b1", 0, 120, "Testo didattico abbastanza lungo per dimezzare. " * 3),))

    class TpmProvider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, c: Chunk):
            events.append(("call", c.id))
            if c.id == "chunk-1":
                raise GenerationError(
                    "provider_error",
                    "429 TPM tokens per minute limit",
                    causa={"statoHttp": 429, "messaggio": "TPM limit"},
                    retry_after_seconds=3,
                )
            return FakeProvider().module(c)

    draft, _ = _chiama_provider_con_dimezzamento(
        chunk,
        TpmProvider(),
        sleep_fn=lambda s: events.append(("sleep", s)),
        clock_fn=lambda: 5000.0,
    )
    assert len(draft.slides) >= 2
    # Ordine verificato: prima chiamata chunk-1 -> sleep(3.0) -> SOLO DOPO chunk-1a e chunk-1b!
    assert events[0] == ("call", "chunk-1")
    assert events[1] == ("sleep", 3.0)
    assert events[2] == ("call", "chunk-1a")
    assert events[3] == ("call", "chunk-1b")


def test_parte_c_mappa_cache_remota_e_429_in_fusione_senza_rigenerare_blocchi(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AI_MAX_INLINE_WAIT_SECONDS", "10")
    remote = InMemoryStorageBackend()
    store1 = Store(tmp_path, backend=remote)
    ext_id = uuid.uuid4().hex
    testo_8k = ("Contenuto tecnico della mappa concettuale. " * 250)[:8000]
    ext = {
        "id": ext_id,
        "documentId": "doc-map",
        "status": "ready",
        "blocks": [
            {"id": "p1-b1", "page": 1, "label": "P1", "text": testo_8k},
            {"id": "p2-b1", "page": 2, "label": "P2", "text": testo_8k},
        ],
    }
    store1.save(ext_id, "extraction.json", ext)

    map_calls: list[str] = []
    merge_calls = [0]
    sleeps: list[float] = []

    class MapMerge429Provider:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"
        last_usage = {"inputTokens": 200, "outputTokens": 100, "cachedInputTokens": None, "retriesTaken": 0}

        def concept_tree(self, chunk: Chunk):
            map_calls.append(chunk.id)
            return ConceptTreeDraft(
                rootTitle="Mappa Test",
                branches=[
                    ConceptBranchDraft(
                        title=f"Ramo {chunk.id}",
                        nodes=[ConceptNodeDraft(title="Nodo", summary="Sintesi", sourceRefs=[chunk.pieces[0].source_id])],
                    )
                ],
            )

        def concept_merge(self, payload: str):
            merge_calls[0] += 1
            if merge_calls[0] == 1:
                raise GenerationError("provider_error", "429 merge limit", causa={"statoHttp": 429}, retry_after_seconds=2)
            return ConceptMergePlan(
                branches=[ConceptMergeBranch(title="Ramo Unificato", memberBranchIds=["chunk-1-b1", "chunk-2-b1"])]
            )

    res = genera_mappa_con_tetto(
        ext,
        MapMerge429Provider(),
        store1,
        corsa_id="map-run-1",
        sleep_fn=sleeps.append,
        clock_fn=lambda: 9000.0,
    )
    assert res["complete"] is True
    assert len(map_calls) == 2
    assert merge_calls[0] == 2
    assert sleeps == [2.0]

    # Simula restart Render (cancella disco effimero): concept-cache.json sopravvive nello Storage remoto!
    for f in tmp_path.glob("*.json"):
        f.unlink()
    store2 = Store(tmp_path, backend=remote)
    cached = leggi_cache(store2.root, ext_id, store=store2)
    assert len(cached["chunks"]) == 2


def test_parte_c_async_job_waiting_retry_dedup_active_job_e_migrazione_012(tmp_path: Path, monkeypatch):
    app, client = _setup_auth_app(tmp_path, monkeypatch)
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    h_a = {"Authorization": f"Bearer {_jwt(uid_a, 'async.a@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(uid_b, 'async.b@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200

    # Job waiting_retry riusato su doppio click e recuperato da /active-job (isolato per utente)
    ext_id = uuid.uuid4().hex
    job1, reused1 = crea_o_riusa_job(tmp_path, user_id=uid_a, extraction_id=ext_id, blocchi_totali=8, saved_chunks=2)
    assert reused1 is False
    resume_iso = (datetime.now(timezone.utc) + timedelta(seconds=20)).isoformat()
    imposta_waiting_retry_job(tmp_path, job1["job_id"], retry_after_seconds=20, resume_at=resume_iso, saved_chunks=2)

    job2, reused2 = crea_o_riusa_job(tmp_path, user_id=uid_a, extraction_id=ext_id, blocchi_totali=8, saved_chunks=2)
    assert reused2 is True
    assert job2["job_id"] == job1["job_id"]
    assert job2["stato"] == "waiting_retry"
    assert job2["errore_message"] == USER_FRIENDLY_429_MESSAGE

    r_act_a = client.get(f"/extractions/{ext_id}/active-job", headers=h_a)
    assert r_act_a.status_code == 200
    assert r_act_a.json()["active"] is True
    assert r_act_a.json()["job"]["status"] == "waiting_retry"

    r_act_b = client.get(f"/extractions/{ext_id}/active-job", headers=h_b)
    assert r_act_b.status_code == 200
    assert r_act_b.json()["active"] is False

    # Verifica statica migrazione PostgreSQL 012 + rollback fail-safe
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    sql_up = (mig_dir / "012_draft_jobs_waiting_retry_e_kind.sql").read_text(encoding="utf-8")
    sql_rb = (mig_dir / "012_rollback.sql").read_text(encoding="utf-8")
    assert "waiting_retry" in sql_up
    assert "job_kind" in sql_up
    assert "VALUES (15, '015_draft_jobs_waiting_retry_e_kind'" in sql_up
    assert "RAISE EXCEPTION" in sql_rb
