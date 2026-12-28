"""Suite permanente e rieseguibile dell'audit end-to-end Medulla (16/16 scenari).

Copertura 1-a-1 per step:
  - Step 1 (Generale):   test_01 .. test_03
  - Step 2 (Backend):    test_04 .. test_08
  - Step 3a (Free):      test_09 .. test_10
  - Step 3b (Pro):       test_11 .. test_12
  - Step 3c (Ultra):     test_13 .. test_16

Ambiente interamente temporaneo, storage remoto simulato (InMemoryStorageBackend), provider
AI/Concept/Voice/Email mockati, webhook HMAC firmati mock. Guardia anti-rete e pulizia *_API_KEY
attive via conftest.py: nessuna chiamata reale di rete/AI/email/pagamenti.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

_API_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _p in (str(_API_ROOT), str(_TESTS_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.email_adapters import PermanentEmailError, ResendEmailProvider
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.email_outbox_worker import process_outbox_worker_tick
from formazione_api.account.pagamenti import firma_webhook
from formazione_api.account.voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    periodo_corrente_mese,
    prossimo_periodo_mese,
)
from formazione_api.generation.bozze import QuestionDraft
from formazione_api.generation.branch_quiz import BranchQuizDraft
from formazione_api.generation.causa import errore_fornitore
from formazione_api.generation.chunks import Chunk
from formazione_api.generation.coordinatore import (
    GenerationLeaseConflict,
    acquisisci_lease_generazione,
    rilascia_lease_generazione,
    rinnova_lease_generazione,
)
from formazione_api.main import create_app
from formazione_api.ripresa_generazione import Ripresa
from formazione_api.storage import Store
from formazione_api.storage_backend import (
    InMemoryStorageBackend,
    StorageBackendError,
    SupabaseStorageBackend,
    create_storage_backend,
)
from formazione_api.storage_cache import LocalMaterializeCache
from formazione_api.storage_gc import esegui_gc_storage
from formazione_api.voice_recall import ValutazioneOraleLLM
from test_generation import FakeProvider

REPO_ROOT = Path(__file__).resolve().parents[3]
SUPABASE_URL = "https://medulla-audit.supabase.co"
JWT_SECRET = "segreto_jwt_audit_completo_2026_medulla!!"
WEBHOOK_SECRET = "whsec_audit_completo_2026_mock!!"

SENSITIVE_NON_ADMIN_KEYS = {
    "estimatedinputtokens",
    "estimatedoutputtokens",
    "expectedcostusd",
    "maxcostusd",
    "remainingbudgetusd",
    "costusd",
    "costotrascrizioneusd",
    "costovalutazionemaxusd",
    "provider",
    "model",
    "usage",
    "cause",
    "maxcalls",
    "spending",
    "crossvalidation",
    "valutatore",
}


def _find_sensitive_keys(obj: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if str(k).lower() in SENSITIVE_NON_ADMIN_KEYS:
                found.append(path)
            found.extend(_find_sensitive_keys(v, path))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(_find_sensitive_keys(item, f"{prefix}[{i}]"))
    return found


def _make_jwt(uid: str, email: str) -> str:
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


def _make_pdf_bytes(num_pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _post_webhook(client: TestClient, payload: dict[str, Any], *, sig_override: str | None = None):
    raw = json.dumps(payload).encode("utf-8")
    sig = sig_override if sig_override is not None else f"sha256={firma_webhook(raw, WEBHOOK_SECRET)}"
    return client.post(
        "/billing/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )


class _AuditFakeConceptProvider:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"

    def concept_tree(self, chunk: Chunk) -> dict[str, Any]:
        ref = chunk.pieces[0].source_id
        return {
            "rootTitle": "Albero Concettuale Audit",
            "summary": "Sintesi mappa concettuale di audit.",
            "branches": [
                {
                    "id": "branch-1",
                    "title": "Fondamenti Normativi",
                    "description": "Principi generali della sezione.",
                    "originBlocks": [ref],
                    "nodes": [
                        {
                            "id": "node-1-1",
                            "title": "Principio di sicurezza",
                            "summary": "Regola fondamentale estratta dal documento.",
                            "sourceRefs": [ref],
                            "originBlocks": [ref],
                            "keyTerms": ["sicurezza", "controllo", "registro"],
                        }
                    ],
                }
            ],
        }


class _AuditFakeGenerationProvider(FakeProvider):
    provider_name = "groq"
    model = "openai/gpt-oss-20b"

    def genera(self, prompt: str) -> BranchQuizDraft:
        return BranchQuizDraft(
            questions=[
                QuestionDraft(
                    kind="single",
                    prompt=f"Domanda ramo {idx} verificata?",
                    situation="",
                    sentence="",
                    wrong="",
                    options=["Opzione corretta", "Distrattore 1", "Distrattore 2"],
                    correctIndex=0,
                    correctIndexes=[],
                    correct=True,
                    pairTerms=[],
                    rationales=["Corretta", "Errata", "Errata"],
                    difficulty="base",
                    explanation="Spiegazione basata sul blocco sorgente.",
                    sourceRefs=["b1"],
                )
                for idx in range(1, 4)
            ]
        )


class _AuditFakeVoiceEvaluator:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"
    last_usage = {"inputTokens": 200, "outputTokens": 120}

    def valuta(self, prompt: str) -> ValutazioneOraleLLM:
        return ValutazioneOraleLLM(
            score=85,
            covered=["sicurezza", "controllo"],
            missing=["registro"],
            advice="Richiama anche il registro dei controlli.",
        )


@pytest.fixture
def audit_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Ambiente end-to-end completamente isolato con 6 utenti (Free, Pro, Ultra, Invitato, Regalo, Admin)."""
    root = tmp_path / "medulla_app_data"
    root.mkdir()
    # Anche FORMAZIONE_DATA_DIR viene puntata altrove per verificare che l'app usi base_root!
    distractor_dir = tmp_path / "env_data_dir_diversa"
    distractor_dir.mkdir()

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(distractor_dir))
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("ADMIN_NOTIFICATION_EMAIL", "direzione@medulla.test")
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("PRO_PRICE_EUR_CENTS", "499")
    monkeypatch.setenv("ULTRA_PRICE_EUR_CENTS", "1990")
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")
    monkeypatch.setenv("GENERATION_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("GENERATION_LEASE_TTL_SECONDS", "2")
    monkeypatch.setenv("BASE_QUIZ_LIMIT", "10")

    remote_backend = InMemoryStorageBackend()
    cache = LocalMaterializeCache(max_items=64, max_bytes=10 * 1024 * 1024, ttl_seconds=300)
    store = Store(root, backend=remote_backend, cache=cache)

    app = create_app(str(root))
    app.state.store = store
    mock_email = MockEmailProvider()
    app.state.email_provider = mock_email
    app.state.generation_provider = _AuditFakeGenerationProvider()
    app.state.concept_provider = _AuditFakeConceptProvider()
    app.state.voice_evaluator = _AuditFakeVoiceEvaluator()
    client = TestClient(app)

    users = {
        "free": (str(uuid.uuid4()), "free@medulla.test"),
        "pro": (str(uuid.uuid4()), "pro@medulla.test"),
        "ultra": (str(uuid.uuid4()), "ultra@medulla.test"),
        "inv_pro": (str(uuid.uuid4()), "invitato.pro@medulla.test"),
        "gift_pro": (str(uuid.uuid4()), "regalo.pro@medulla.test"),
        "admin": (str(uuid.uuid4()), "admin@medulla.test"),
    }
    headers = {k: {"Authorization": f"Bearer {_make_jwt(uid, email)}"} for k, (uid, email) in users.items()}
    for h in headers.values():
        assert client.get("/me", headers=h).status_code == 200

    return {
        "root": root,
        "distractor_dir": distractor_dir,
        "app": app,
        "client": client,
        "store": store,
        "mock_email": mock_email,
        "users": users,
        "headers": headers,
    }


def _attiva_piano(root: Path, user_id: str, piano: str) -> None:
    conn = open_db(resolve_db_path(root))
    try:
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = ? WHERE user_id = ?", (piano, user_id))
    finally:
        conn.close()


# =====================================================================
# STEP 1 — GENERALE (3 scenari)
# =====================================================================


def test_01_generale_health_auth_e_blocco_anonimi_401(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    r_h = client.get("/health")
    assert r_h.status_code == 200 and r_h.json()["status"] == "ok"

    r_ac = client.get("/auth/config")
    ac = r_ac.json()
    assert r_ac.status_code == 200 and ac["auth_required"] is True
    assert "SUPABASE_SERVICE_ROLE_KEY" not in json.dumps(ac)

    assert client.get("/me").status_code == 401
    assert client.get("/account/materials").status_code == 401
    assert client.get("/vouchers/me").status_code == 401


def test_02_generale_assenza_regola_50pct_in_codice_voucher():
    file_voucher = [
        REPO_ROOT / "services" / "api" / "formazione_api" / "account" / "voucher_regole.py",
        REPO_ROOT / "services" / "api" / "formazione_api" / "account" / "voucher_repo.py",
        REPO_ROOT / "services" / "api" / "formazione_api" / "account" / "voucher_riscatto.py",
        REPO_ROOT / "services" / "api" / "formazione_api" / "account" / "email_outbox.py",
        REPO_ROOT / "services" / "api" / "migrations" / "postgres" / "002_commerciale_persistenza_voucher_email.sql",
        REPO_ROOT / "apps" / "learner" / "src" / "api" / "vouchers.ts",
        REPO_ROOT / "apps" / "learner" / "src" / "components" / "account" / "VouchersCard.tsx",
    ]
    offenders = []
    for path in file_voucher:
        txt = path.read_text(encoding="utf-8")
        if "50%" in txt or "50pct" in txt:
            offenders.append(path.name)
    assert offenders == [], f"Residui 50%/50pct trovati in: {offenders}"


def test_03_generale_isolamento_config_e_admin_outbox(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    h = audit_env["headers"]
    for ruolo in ("free", "pro", "ultra"):
        cfg = client.get("/generation/config", headers=h[ruolo]).json()
        assert "provider" not in cfg and "spending" not in cfg
        assert client.get("/admin/email-outbox", headers=h[ruolo]).status_code == 403

    cfg_adm = client.get("/generation/config", headers=h["admin"]).json()
    assert "spending" in cfg_adm
    assert client.get("/admin/email-outbox", headers=h["admin"]).status_code == 200


# =====================================================================
# STEP 2 — GESTIONE BACKEND (5 scenari)
# =====================================================================


def test_04_backend_migrazioni_001_010_e_storage_factory(
    audit_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    root: Path = audit_env["root"]
    conn = open_db(resolve_db_path(root))
    try:
        vers = [int(r["version"]) for r in conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()]
    finally:
        conn.close()
    assert vers == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]

    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "audit-fake-key")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "medulla-private")
    sb = create_storage_backend(root)
    assert isinstance(sb, SupabaseStorageBackend) and sb.is_remote

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    with pytest.raises(StorageBackendError):
        create_storage_backend(root)


def test_05_backend_lease_heartbeat_oltre_ttl_e_isolamento_owner(audit_env: dict[str, Any]):
    root: Path = audit_env["root"]
    with acquisisci_lease_generazione(root, user_id="u_hb", extraction_id="e_hb", heartbeat_interval=0.2) as lease:
        time.sleep(2.3)  # > TTL=2s
        assert lease.renew_count >= 2 and not lease.is_lost()
        with pytest.raises(GenerationLeaseConflict) as exc:
            with acquisisci_lease_generazione(root, user_id="u_hb", extraction_id="e_hb"):
                pass
        assert exc.value.code == "generation_in_progress"
        assert rinnova_lease_generazione(root, "vecchio-owner") is False
        assert rilascia_lease_generazione(root, "vecchio-owner") == 0


def test_06_backend_cache_lru_ttl_e_storage_gc(audit_env: dict[str, Any]):
    root: Path = audit_env["root"]
    store: Store = audit_env["store"]
    uid_free = audit_env["users"]["free"][0]
    uid_pro = audit_env["users"]["pro"][0]

    sa = store.per_utente(uid_free)
    sb = store.per_utente(uid_pro)
    rid = "f" * 32
    sa.save_bytes(rid, "source", b"BYTES_FREE")
    sb.save_bytes(rid, "source", b"BYTES_PRO")
    assert sa.materialize_path(rid, "source").read_bytes() == b"BYTES_FREE"
    assert sb.materialize_path(rid, "source").read_bytes() == b"BYTES_PRO"

    sa.delete_resource(rid)
    with pytest.raises(FileNotFoundError):
        sa.materialize_path(rid, "source")

    orphan = store.per_utente(uid_free).root / f"{'e' * 32}.preview.p1.png"
    orphan.write_bytes(b"ORPHAN_PNG")
    old = time.time() - 7200
    os.utime(orphan, (old, old))

    dry = esegui_gc_storage(root, min_age_seconds=3600, dry_run=True)
    assert dry["candidate_count"] >= 1 and orphan.exists()
    exe = esegui_gc_storage(root, min_age_seconds=3600, dry_run=False)
    assert exe["deleted_count"] >= 1 and not orphan.exists()
    sb.delete_resource(rid)


def test_07_backend_webhook_hmac_stati_monotonici_e_mismatch(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    uid_pro = audit_env["users"]["pro"][0]
    uid_free = audit_env["users"]["free"][0]
    h_pro = audit_env["headers"]["pro"]

    # Firma errata -> 401
    r_bad = _post_webhook(
        client,
        {"event_id": "bad1", "event_type": "payment.completed", "transaction_id": "tx_bad", "user_id": uid_pro, "piano": "pro"},
        sig_override="sha256=0000",
    )
    assert r_bad.status_code == 401

    # Attivazione Pro valida
    r_ok = _post_webhook(
        client,
        {"event_id": "ev_pro_init", "event_type": "payment.completed", "transaction_id": "tx_pro_init", "user_id": uid_pro, "piano": "pro"},
    )
    assert r_ok.status_code == 200 and r_ok.json()["voucher_generato"] is None

    # Failed tardivo dopo completed -> ignorato (stato monotonico)
    r_ooo = _post_webhook(
        client,
        {"event_id": "ev_pro_ooo", "event_type": "payment.failed", "transaction_id": "tx_pro_init", "user_id": uid_pro, "piano": "pro"},
    )
    assert r_ooo.status_code == 200 and r_ooo.json()["ignored_out_of_order"] is True
    assert r_ooo.json()["transaction"]["stato"] == "completed"
    assert client.get("/me", headers=h_pro).json()["piano_effettivo"] == "pro"

    # Mismatch user_id sulla stessa transazione -> 409
    r_mis = _post_webhook(
        client,
        {"event_id": "ev_pro_mis", "event_type": "payment.refunded", "transaction_id": "tx_pro_init", "user_id": uid_free, "piano": "pro"},
    )
    assert r_mis.status_code == 409


def test_08_backend_email_worker_e_adattatore_resend_mock(audit_env: dict[str, Any]):
    root: Path = audit_env["root"]
    mock_email: MockEmailProvider = audit_env["mock_email"]

    tick = process_outbox_worker_tick(root, worker_id="audit-w1", provider=mock_email)
    assert tick["claimed"] == 0

    t_ok = httpx.MockTransport(lambda req: httpx.Response(200, json={"id": "re_ok"}))
    ResendEmailProvider(
        api_key="re_mock",
        from_email="noreply@medulla.test",
        http_client=httpx.Client(transport=t_ok),
    ).send(to_email="a@medulla.test", subject="S", body_text="B")

    t_422 = httpx.MockTransport(lambda req: httpx.Response(422, json={"error": "bad"}))
    with pytest.raises(PermanentEmailError):
        ResendEmailProvider(
            api_key="re_mock",
            from_email="noreply@medulla.test",
            http_client=httpx.Client(transport=t_422),
        ).send(to_email="a@medulla.test", subject="S", body_text="B")


# =====================================================================
# STEP 3a — UTENTE FREE / BASE (2 scenari)
# =====================================================================


def test_09_free_policy_regola_pagine_40_20_e_quota_1_mese(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    h_free = audit_env["headers"]["free"]

    assert client.get("/me", headers=h_free).json()["piano_effettivo"] == "base"
    pol = client.get("/account/policy", headers=h_free).json()["policy"]
    assert pol["corsi_al_mese"] == 1 and pol["upload_consuma_corso"] is True
    assert pol["limite_quiz_mensile"] == 10 and pol["permessi"]["pubblicita"] is True
    assert pol["permessi"]["mappa_concettuale"] is False
    assert pol["permessi"]["duelli_creazione"] is False
    assert pol["permessi"]["ripasso_dinamico_sfida"] is False
    assert pol["permessi"]["ripetizione_voce"] is False

    # Upload PDF 40p -> maxAllowedPages=20, consuma 1/1
    r_up = client.post(
        "/documents",
        files={"file": ("manuale_40p.pdf", io.BytesIO(_make_pdf_bytes(40)), "application/pdf")},
        headers=h_free,
    )
    assert r_up.status_code == 201, r_up.text
    doc40 = r_up.json()
    assert doc40["pageCount"] == 40 and doc40["maxAllowedPages"] == 20 and doc40["pageLimitApplied"] is True

    # Secondo upload stesso mese -> 403 COURSE_LIMIT_REACHED
    r_up2 = client.post(
        "/documents",
        files={"file": ("secondo.txt", io.BytesIO(b"Secondo file."), "text/plain")},
        headers=h_free,
    )
    assert r_up2.status_code == 403 and r_up2.json()["detail"]["code"] == "COURSE_LIMIT_REACHED"

    # Estrazione 25 pagine (>20) -> 403 PLAN_PAGE_LIMIT_EXCEEDED
    r_over = client.post(
        f"/documents/{doc40['id']}/extract",
        json={"engine": "native", "selection": {"mode": "range", "fromPage": 1, "toPage": 25}},
        headers=h_free,
    )
    assert r_over.status_code == 403 and r_over.json()["detail"]["code"] == "PLAN_PAGE_LIMIT_EXCEEDED"

    # Delete non ripristina la quota mensile
    assert client.delete(f"/documents/{doc40['id']}", headers=h_free).status_code == 204
    q = client.get("/me", headers=h_free).json()["quota_mensile"]
    assert q["corsi_usati_mese"] == 1 and q["corsi_residui_mese"] == 0


def test_10_free_limite_10_quiz_e_blocco_403_giochi_pro_ultra(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    store: Store = audit_env["store"]
    uid_free = audit_env["users"]["free"][0]
    h_free = audit_env["headers"]["free"]

    for _ in range(10):
        assert client.post("/account/quiz-usage", json={"quantita": 1}, headers=h_free).status_code == 200
    r_q11 = client.post("/account/quiz-usage", json={"quantita": 1}, headers=h_free)
    assert r_q11.status_code == 403 and r_q11.json()["detail"]["code"] == "QUIZ_LIMIT_REACHED"

    ext_id = uuid.uuid4().hex
    store.per_utente(uid_free).save(
        ext_id,
        "extraction.json",
        {"id": ext_id, "documentId": "d", "status": "ready", "blocks": [{"id": "b1", "page": 1, "label": "P1", "text": "Testo."}]},
    )
    assert client.post(f"/extractions/{ext_id}/concept-tree", json={}, headers=h_free).status_code == 403
    assert client.get(f"/extractions/{ext_id}/gamification", headers=h_free).status_code == 403
    assert client.post(f"/extractions/{ext_id}/voice-recall/preview", json={"branchId": "b1", "inputTipo": "testo"}, headers=h_free).status_code == 403
    assert client.post("/duels", json={"extraction_id": ext_id, "n_domande": 5}, headers=h_free).status_code == 403

    funs = {f["chiave"]: f["attiva"] for f in client.get("/funzioni", headers=h_free).json()["funzioni"]}
    assert all(v is False for v in funs.values())


# =====================================================================
# STEP 3b — UTENTE PRO (2 scenari)
# =====================================================================


def test_11_pro_upload_estrazione_generazione_privacy_e_quiz_illimitati(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    uid_pro = audit_env["users"]["pro"][0]
    h_pro = audit_env["headers"]["pro"]
    _attiva_piano(audit_env["root"], uid_pro, "pro")

    pol = client.get("/account/policy", headers=h_pro).json()["policy"]
    assert pol["corsi_al_mese"] == 2 and pol["upload_consuma_corso"] is False and pol["permessi"]["pubblicita"] is False

    r_pdf = client.post(
        "/documents",
        files={"file": ("manuale_pro_40p.pdf", io.BytesIO(_make_pdf_bytes(40)), "application/pdf")},
        headers=h_pro,
    )
    assert r_pdf.status_code == 201 and r_pdf.json()["maxAllowedPages"] == 40 and r_pdf.json()["pageLimitApplied"] is False
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 0

    testo = ("Il registro dei controlli documenta ogni verifica periodica di sicurezza. " * 25).encode("utf-8")
    r_txt = client.post("/documents", files={"file": ("sicurezza_pro.txt", io.BytesIO(testo), "text/plain")}, headers=h_pro)
    assert r_txt.status_code == 201
    doc_id = r_txt.json()["id"]

    r_ext = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro)
    assert r_ext.status_code == 201
    ext_id = r_ext.json()["id"]
    assert client.get("/me", headers=h_pro).json()["quota_mensile"]["corsi_usati_mese"] == 1

    est = client.get(f"/extractions/{ext_id}/generation-estimate", headers=h_pro).json()
    assert _find_sensitive_keys(est) == []

    r_gen = client.post(f"/extractions/{ext_id}/generate", json={"title": "Corso Pro Sicurezza", "questionsPerCheck": 2}, headers=h_pro)
    assert r_gen.status_code == 201, r_gen.text
    draft = r_gen.json()
    assert "usage" not in draft
    for m in draft["course"]["modules"]:
        assert len(m["exam"]["questionIds"]) >= 3 and m["exam"]["questionsPerAttempt"] == 2

    r_q = client.post("/account/quiz-usage", json={"quantita": 15}, headers=h_pro)
    assert r_q.status_code == 200 and r_q.json()["illimitati"] is True


def test_12_pro_giochi_mappa_branch_quiz_zero_leak_e_duello_pro_vs_free(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    store: Store = audit_env["store"]
    uid_pro = audit_env["users"]["pro"][0]
    h_pro = audit_env["headers"]["pro"]
    h_free = audit_env["headers"]["free"]
    _attiva_piano(audit_env["root"], uid_pro, "pro")

    testo = ("Il registro dei controlli documenta ogni verifica periodica di sicurezza. " * 25).encode("utf-8")
    doc_id = client.post("/documents", files={"file": ("pro_giochi.txt", io.BytesIO(testo), "text/plain")}, headers=h_pro).json()["id"]
    ext_id = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_pro).json()["id"]

    # 1. Mappa concettuale
    r_tree = client.post(f"/extractions/{ext_id}/concept-tree", json={}, headers=h_pro)
    assert r_tree.status_code == 200
    tree = r_tree.json()
    assert tree["complete"] is True and len(tree["branches"]) >= 1

    # 2. Branch Quiz: preview + generate (201) + cache (200) + list (200) -> ZERO leak non-admin (P1-B)!
    r_bqp = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz/preview",
        json={"branchId": "branch-1", "treeHash": tree["treeHash"], "questionCount": 3},
        headers=h_pro,
    )
    assert r_bqp.status_code == 200, r_bqp.text
    assert _find_sensitive_keys(r_bqp.json()) == []
    assert r_bqp.json()["fitsBudget"] is True

    r_bq = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": tree["treeHash"], "questionCount": 3},
        headers=h_pro,
    )
    assert r_bq.status_code == 201, r_bq.text
    assert _find_sensitive_keys(r_bq.json()) == []

    r_bq_cache = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": tree["treeHash"], "questionCount": 3},
        headers=h_pro,
    )
    assert r_bq_cache.status_code == 200 and r_bq_cache.json()["cached"] is True
    assert _find_sensitive_keys(r_bq_cache.json()) == []

    # 3. Funzioni Ultra-only bloccate per Pro
    assert client.get(f"/extractions/{ext_id}/gamification", headers=h_pro).status_code == 403
    assert client.post(f"/extractions/{ext_id}/voice-recall/preview", json={"branchId": "branch-1", "inputTipo": "testo"}, headers=h_pro).status_code == 403

    # 4. Duello asincrono Pro vs Free su storage remoto e con FORMAZIONE_DATA_DIR diversa (P1-C)!
    duel_course_id = uuid.uuid4().hex
    duel_qs = [
        {
            "id": f"dq-{i}",
            "kind": "single",
            "prompt": f"Domanda duello {i}?",
            "options": ["Corretta", "Sbagliata A", "Sbagliata B"],
            "correctIndex": 0,
            "explanation": "Spiegazione verificata.",
            "sourceRefs": ["b1"],
        }
        for i in range(1, 7)
    ]
    store.per_utente(uid_pro).save(
        duel_course_id,
        "course.json",
        {"id": duel_course_id, "status": "published", "course": {"id": duel_course_id, "title": "Corso Duello Pro", "questions": duel_qs}},
    )

    r_duel = client.post("/duels", json={"extraction_id": duel_course_id, "n_domande": 5}, headers=h_pro)
    assert r_duel.status_code == 201, r_duel.text
    duel_id = r_duel.json()["duello_id"]
    inv_code = r_duel.json()["codice_invito"]

    # Verifica che il DB della env distractor non sia stato toccato
    assert not (audit_env["distractor_dir"] / "accounts.sqlite3").exists()

    r_inv = client.get(f"/duels/invite/{inv_code}")
    assert r_inv.status_code == 200 and r_inv.json()["duello_id"] == duel_id
    assert client.post(f"/duels/{duel_id}/accept", json={"codice_invito": inv_code}, headers=h_free).status_code == 200

    for h_player in (h_pro, h_free):
        r_st = client.post(f"/duels/{duel_id}/start", headers=h_player)
        assert r_st.status_code == 200
        qs = r_st.json()["domande"]
        assert len(qs) == 5
        assert all("correctIndex" not in q and "explanation" not in q for q in qs)
        risposte = [{"domanda_id": q["domanda_id"], "scelta": 0, "ms": 1200} for q in qs]
        assert client.post(f"/duels/{duel_id}/submit", json={"risposte": risposte}, headers=h_player).status_code == 200

    r_res = client.get(f"/duels/{duel_id}/result", headers=h_pro)
    assert r_res.status_code == 200 and r_res.json()["stato"] == "completato"
    assert not (audit_env["distractor_dir"] / "accounts.sqlite3").exists()


# =====================================================================
# STEP 3c — UTENTE ULTRA (4 scenari)
# =====================================================================


def test_13_ultra_acquisto_zero_voucher_e_conversione_pro_con_email_voucher_owner(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    root: Path = audit_env["root"]
    mock_email: MockEmailProvider = audit_env["mock_email"]
    uid_ultra = audit_env["users"]["ultra"][0]
    uid_inv_pro = audit_env["users"]["inv_pro"][0]
    h_ultra = audit_env["headers"]["ultra"]

    # 1. Acquisto Ultra da solo -> ZERO voucher + email senza promesse voucher/50%
    mails_before = len(mock_email.sent)
    r_u = _post_webhook(
        client,
        {"event_id": "ev_ultra_1", "event_type": "payment.completed", "transaction_id": "tx_ultra_1", "user_id": uid_ultra, "piano": "ultra"},
    )
    assert r_u.status_code == 200 and r_u.json()["voucher_generato"] is None
    assert client.get("/vouchers/me", headers=h_ultra).json()["vouchers"] == []
    ultra_mails = [m for m in mock_email.sent[mails_before:] if m["to"] == "ultra@medulla.test"]
    assert len(ultra_mails) == 1
    assert "voucher" not in ultra_mails[0]["body"].lower() and "50%" not in ultra_mails[0]["body"]

    # 2. Referral registrato -> ancora ZERO voucher
    conn = open_db(resolve_db_path(root))
    try:
        with db_transaction(conn):
            conn.execute(
                "INSERT INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il) VALUES (?, ?, 'REF-ULT', ?)",
                (uid_inv_pro, uid_ultra, datetime.now(timezone.utc).isoformat()),
            )
    finally:
        conn.close()
    assert client.get("/vouchers/me", headers=h_ultra).json()["vouchers"] == []

    # 3. Prima conversione Pro dell'invitato -> 1 voucher 5,00 EUR fissi + 1 email voucher_owner senza PII (P0-A)!
    r_conv = _post_webhook(
        client,
        {"event_id": "ev_inv_pro_1", "event_type": "payment.completed", "transaction_id": "tx_inv_pro_1", "user_id": uid_inv_pro, "piano": "pro"},
    )
    assert r_conv.status_code == 200
    v = r_conv.json()["voucher_generato"]
    assert v is not None and v["proprietario_user_id"] == uid_ultra
    assert v["valore_centesimi"] == 500 and v["sconto_percentuale"] == 0

    # 4. Secondo rinnovo Pro -> ZERO nuovi voucher
    r_conv2 = _post_webhook(
        client,
        {"event_id": "ev_inv_pro_2", "event_type": "payment.completed", "transaction_id": "tx_inv_pro_2", "user_id": uid_inv_pro, "piano": "pro"},
    )
    assert r_conv2.status_code == 200 and r_conv2.json()["voucher_generato"] is None
    assert len(client.get("/vouchers/me", headers=h_ultra).json()["vouchers"]) == 1

    # 5. Email voucher_owner ricevuta esattamente 1 volta e priva di PII invitato
    v_mails = [m for m in mock_email.sent if m["to"] == "ultra@medulla.test" and "5,00 EUR" in m["body"]]
    assert len(v_mails) == 1
    assert "invitato.pro@medulla.test" not in v_mails[0]["body"]


def test_14_ultra_ciclo_voucher_v2_p0_1_p0_2_prenotazione_regalo_e_riscatto_5eur(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    root: Path = audit_env["root"]
    uid_ultra = audit_env["users"]["ultra"][0]
    uid_inv_pro = audit_env["users"]["inv_pro"][0]
    uid_pro = audit_env["users"]["pro"][0]
    uid_gift = audit_env["users"]["gift_pro"][0]
    h_ultra = audit_env["headers"]["ultra"]
    h_gift = audit_env["headers"]["gift_pro"]

    _attiva_piano(root, uid_ultra, "ultra")
    conn = open_db(resolve_db_path(root))
    try:
        with db_transaction(conn):
            conn.execute(
                "INSERT INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il) VALUES (?, ?, 'REF-ULT2', ?)",
                (uid_inv_pro, uid_ultra, datetime.now(timezone.utc).isoformat()),
            )
    finally:
        conn.close()

    r_conv = _post_webhook(
        client,
        {"event_id": "ev_v_life_1", "event_type": "payment.completed", "transaction_id": "tx_v_life_1", "user_id": uid_inv_pro, "piano": "pro"},
    )
    v = r_conv.json()["voucher_generato"]
    nxt = prossimo_periodo_mese()
    curr = periodo_corrente_mese()

    # P0-1: riscatto diretto senza pagamento -> 403
    assert (
        client.post(
            "/vouchers/redeem",
            json={"codice": v["codice"], "piano": "ultra", "payment_discount_id": "fake", "modalita_uso": MODE_ULTRA_NEXT_MONTH, "target_billing_period": nxt},
            headers=h_ultra,
        ).status_code
        == 403
    )

    # Mese corrente rifiutato (409)
    assert (
        client.post(
            f"/vouchers/{v['voucher_id']}/reserve",
            json={"modalita_uso": MODE_ULTRA_NEXT_MONTH, "target_billing_period": curr},
            headers=h_ultra,
        ).status_code
        == 409
    )

    # Prenotazione mese futuro -> riservato (blocca trasferimento 409)
    r_res = client.post(
        f"/vouchers/{v['voucher_id']}/reserve",
        json={"modalita_uso": MODE_ULTRA_NEXT_MONTH, "target_billing_period": nxt},
        headers=h_ultra,
    )
    assert r_res.status_code == 200 and r_res.json()["voucher"]["stato"] == "riservato"
    assert client.post(f"/vouchers/{v['voucher_id']}/transfer", json={"beneficiario_email": "regalo.pro@medulla.test"}, headers=h_ultra).status_code == 409

    # P0-2: fallimento estraneo di altro utente NON rilascia la prenotazione
    _post_webhook(
        client,
        {"event_id": "ev_stranger_fail", "event_type": "payment.failed", "transaction_id": "tx_stranger", "user_id": uid_pro, "piano": "ultra", "voucher_code": v["codice"], "billing_period": nxt},
    )
    assert client.get("/vouchers/me", headers=h_ultra).json()["vouchers"][0]["stato"] == "riservato"

    # Rilascio titolare -> trasferimento a nuovo Pro -> riscatto 4,99 - 4,99 = 0 EUR
    assert client.post(f"/vouchers/{v['voucher_id']}/release", headers=h_ultra).status_code == 200
    r_tr = client.post(f"/vouchers/{v['voucher_id']}/transfer", json={"beneficiario_email": "regalo.pro@medulla.test"}, headers=h_ultra)
    assert r_tr.status_code == 200 and r_tr.json()["voucher"]["stato"] == "trasferito"

    v_gift = client.get("/vouchers/me", headers=h_gift).json()["vouchers"][0]
    assert set(v_gift["azioni_disponibili"]) == {MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH}

    r_pay = _post_webhook(
        client,
        {
            "event_id": "ev_gift_pay",
            "event_type": "payment.completed",
            "transaction_id": "tx_gift_pay",
            "user_id": uid_gift,
            "piano": "pro",
            "voucher_code": v["codice"],
            "voucher_mode": MODE_PRO_FIRST_ACTIVATION,
        },
    )
    assert r_pay.status_code == 200
    assert r_pay.json()["transaction"]["sconto_centesimi"] == 499
    assert r_pay.json()["transaction"]["importo_finale_centesimi"] == 0
    assert r_pay.json()["voucher_applicato"]["stato"] == "riscattato"


def test_15_ultra_giochi_gamification_flashcards_sopravvivenza_e_voice_recall_zero_leak(audit_env: dict[str, Any]):
    client: TestClient = audit_env["client"]
    uid_ultra = audit_env["users"]["ultra"][0]
    h_ultra = audit_env["headers"]["ultra"]
    _attiva_piano(audit_env["root"], uid_ultra, "ultra")

    testo = ("La sicurezza operativa richiede controllo periodico e compilazione del registro. " * 25).encode("utf-8")
    doc_id = client.post("/documents", files={"file": ("manuale_ultra.txt", io.BytesIO(testo), "text/plain")}, headers=h_ultra).json()["id"]
    ext_id = client.post(f"/documents/{doc_id}/extract", json={"engine": "native", "selection": {"mode": "all"}}, headers=h_ultra).json()["id"]

    assert client.post(f"/extractions/{ext_id}/concept-tree", json={}, headers=h_ultra).status_code == 200
    assert client.get(f"/extractions/{ext_id}/gamification", headers=h_ultra).status_code == 200

    r_ev = client.post(
        f"/extractions/{ext_id}/gamification/events",
        json={
            "eventId": uuid.uuid4().hex,
            "tipo": "flashcard_valutata",
            "clientDate": date.today().isoformat(),
            "cardId": "node-1-1",
            "valutazione": "facile",
        },
        headers=h_ultra,
    )
    assert r_ev.status_code == 200 and r_ev.json()["xp"] > 0

    r_surv = client.post(
        f"/extractions/{ext_id}/gamification/events",
        json={
            "eventId": uuid.uuid4().hex,
            "tipo": "sopravvivenza_fine",
            "clientDate": date.today().isoformat(),
            "serie": 5,
            "risultati": [{"questionId": "q1", "corretta": True}],
        },
        headers=h_ultra,
    )
    assert r_surv.status_code == 200 and r_surv.json()["recordSopravvivenza"] == 5

    r_fc = client.get(f"/extractions/{ext_id}/gamification/flashcards", headers=h_ultra)
    assert r_fc.status_code == 200 and len(r_fc.json()["carte"]) >= 1

    # Voice Recall preview + esecuzione -> ZERO leak USD/provider/costi a non-admin Ultra (P1-B)!
    r_vp = client.post(
        f"/extractions/{ext_id}/voice-recall/preview",
        json={"branchId": "branch-1", "inputTipo": "testo"},
        headers=h_ultra,
    )
    assert r_vp.status_code == 200, r_vp.text
    assert _find_sensitive_keys(r_vp.json()) == []
    assert r_vp.json()["fitsBudget"] is True

    r_vr = client.post(
        f"/extractions/{ext_id}/voice-recall",
        data={"branchId": "branch-1", "text": "La sicurezza operativa prevede controllo periodico e registro."},
        headers=h_ultra,
    )
    assert r_vr.status_code == 200, r_vr.text
    assert _find_sensitive_keys(r_vr.json()) == []
    assert r_vr.json()["score"] >= 50


def test_16_ultra_documento_lungo_429_zero_leak_e_ripresa_asincrona_m10(
    audit_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    client: TestClient = audit_env["client"]
    app = audit_env["app"]
    store: Store = audit_env["store"]
    uid_ultra = audit_env["users"]["ultra"][0]
    h_ultra = audit_env["headers"]["ultra"]
    _attiva_piano(audit_env["root"], uid_ultra, "ultra")

    testo_8k = ("Contenuto normativo dettagliato per documento lungo Ultra. " * 200)[:8000]
    ext_long = {
        "id": uuid.uuid4().hex,
        "documentId": "doc-long-ultra",
        "status": "ready",
        "warnings": [],
        "pageCount": 8,
        "documentPageCount": 8,
        "blocks": [{"id": f"p{i}-b1", "page": i, "label": f"Sezione {i}", "text": testo_8k} for i in range(1, 9)],
    }
    store.per_utente(uid_ultra).save(ext_long["id"], "extraction.json", ext_long)

    est = client.get(f"/extractions/{ext_long['id']}/generation-estimate", headers=h_ultra).json()
    assert est["isLongJob"] is True and _find_sensitive_keys(est) == []

    calls1: list[str] = []

    class _Prov429B3:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict[str, Any]:
            calls1.append(chunk.id)
            if len(calls1) == 3:
                req = httpx.Request("POST", "https://api.example.test/v1/chat/completions")
                resp = httpx.Response(
                    429,
                    request=req,
                    headers={"Retry-After": "30", "x-ratelimit-remaining-tokens": "0"},
                    json={"error": {"message": "RL"}},
                )
                e = Exception("429")
                e.status_code = 429  # type: ignore[attr-defined]
                e.response = resp  # type: ignore[attr-defined]
                raise errore_fornitore(self.provider_name, e)
            return FakeProvider().module(chunk)

    app.state.generation_provider = _Prov429B3()
    r_fail = client.post(f"/extractions/{ext_long['id']}/generate", json={"title": "Manuale Lungo Ultra"}, headers=h_ultra)
    assert r_fail.status_code == 502
    det = r_fail.json()["detail"]
    assert "cause" not in det and det["savedChunks"] == 2 and det["totalChunks"] == 8
    assert det["retryAfterSeconds"] is not None and "resumeAt" in det
    assert "groq" not in det["message"].lower() and "quota" not in det["message"].lower()

    # Ripresa asincrona M10: solo i 6 blocchi rimanenti (mai 1 e 2)
    monkeypatch.setattr(Ripresa, "attesa_residua", lambda self, now_utc=None: None)
    calls2: list[str] = []

    class _ProvOk:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"

        def module(self, chunk: Chunk) -> dict[str, Any]:
            calls2.append(chunk.id)
            return FakeProvider().module(chunk)

    app.state.generation_provider = _ProvOk()
    r_job = client.post(f"/extractions/{ext_long['id']}/generate-jobs", json={"title": "Manuale Lungo Ultra"}, headers=h_ultra)
    assert r_job.status_code == 202
    jid = r_job.json()["jobId"]

    deadline = time.time() + 10
    final = None
    while time.time() < deadline:
        poll = client.get(f"/generation/jobs/{jid}", headers=h_ultra).json()
        if poll["status"] in ("completed", "failed", "cancelled"):
            final = poll
            break
        time.sleep(0.05)

    assert final is not None and final["status"] == "completed"
    assert final["progress"] == {"completed": 8, "total": 8}
    assert len(calls2) == 6


if __name__ == "__main__":
    rc = pytest.main([__file__, "-v"])
    if rc == 0:
        print("\n=== AUDIT END-TO-END MEDULLA: 16/16 PASS ===")
    sys.exit(rc)
