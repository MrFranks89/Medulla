"""Test permanenti di chiusura audit per P0-A, P1-B, P1-C e P2 (ordine Kimi 24/12/2026)."""
from __future__ import annotations

import os
import re
import socket
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient

from conftest import ExternalNetworkBlockedError
from formazione_api.account.db import (
    MIGRAZIONE_001,
    MIGRAZIONE_002,
    MIGRAZIONE_003,
    MIGRAZIONE_004,
    MIGRAZIONE_005,
    applica_migrazioni,
    db_transaction,
    inizializza_db,
    open_db,
)
from formazione_api.account.email_outbox import (
    MockEmailProvider,
    accoda_email_voucher_maturato,
    processa_outbox_email,
)
from formazione_api.account.migrazioni_006 import (
    MYSQL_MIGRAZIONE_006,
    POSTGRES_MIGRAZIONE_006,
    SQLITE_MIGRAZIONE_006,
)
from formazione_api.account.migrazioni_007 import SQLITE_MIGRAZIONE_007
from formazione_api.account.migrazioni_008 import SQLITE_MIGRAZIONE_008
from formazione_api.account.migrazioni_009 import SQLITE_MIGRAZIONE_009
from formazione_api.account.migrazioni_010 import MYSQL_MIGRAZIONE_010, POSTGRES_MIGRAZIONE_010
from formazione_api.account.pagamenti import elabora_evento_webhook
from formazione_api.account.referral_repo import applica_referral, assicura_codice_referral
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.account.voucher_repo import (
    prenota_voucher_rinnovo,
    trasferisci_voucher,
)
from formazione_api.generation.bozze import QuestionDraft
from formazione_api.generation.branch_quiz import BranchQuizDraft
from formazione_api.generation.errors import GenerationError
from formazione_api.main import create_app
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend
from formazione_api.voice_recall import ValutazioneOraleLLM

JWT_SECRET = "segreto-jwt-chiusura-audit-32-chars!"
SUPABASE_URL = "https://audit-medulla.supabase.co"

SENSITIVE_KEYS_LOWER = {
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


def _jwt(user_id: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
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


def _find_sensitive_keys(obj: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if str(k).lower() in SENSITIVE_KEYS_LOWER:
                found.append(path)
            found.extend(_find_sensitive_keys(v, path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_find_sensitive_keys(item, f"{prefix}[{idx}]"))
    return found


def _set_piano(db_path: Path, user_id: str, piano: str) -> None:
    conn = open_db(db_path)
    try:
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = ? WHERE user_id = ?", (piano, user_id))
    finally:
        conn.close()


# =====================================================================
# 1. P0-A — Constraint voucher/email, upgrade legacy, no INSERT OR IGNORE
# =====================================================================


def test_p0a_fresh_sqlite_accoda_e_invia_una_sola_email_voucher_owner_e_retry_zero_duplicati(tmp_path: Path):
    db_path = tmp_path / "accounts.sqlite3"
    inizializza_db(db_path)

    u_ultra = "10000000-0000-4000-8000-000000000001"
    u_pro = "10000000-0000-4000-8000-000000000002"
    conn = open_db(db_path)
    try:
        get_or_create_utente(conn, u_ultra, "ultra@medulla.test")
        get_or_create_utente(conn, u_pro, "invitato@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (u_ultra,))
        codice_ref = assicura_codice_referral(conn, u_ultra)
        applica_referral(conn, u_pro, codice_ref)
    finally:
        conn.close()

    # Conversione Pro qualificante con provider email mock
    provider = MockEmailProvider()
    res1 = elabora_evento_webhook(
        db_path,
        payload={
            "event_id": "evt-p0a-fresh-1",
            "event_type": "payment.completed",
            "transaction_id": "tx-p0a-fresh-1",
            "user_id": u_pro,
            "piano": "pro",
        },
        email_provider=provider,
    )
    assert res1["voucher_generato"] is not None
    assert res1["voucher_generato"]["valore_centesimi"] == 500
    assert res1["voucher_generato"]["sconto_percentuale"] == 0

    # Retry identico del webhook -> nessuna email duplicata
    res2 = elabora_evento_webhook(
        db_path,
        payload={
            "event_id": "evt-p0a-fresh-1",
            "event_type": "payment.completed",
            "transaction_id": "tx-p0a-fresh-1",
            "user_id": u_pro,
            "piano": "pro",
        },
        email_provider=provider,
    )
    assert res2["idempotent"] is True

    # Verifica outbox: esattamente 1 riga voucher_owner, già marcata sent
    conn = open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM email_outbox WHERE transaction_id = ? AND tipo_destinatario = 'voucher_owner'",
            ("tx-p0a-fresh-1",),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["destinatario_email"] == "ultra@medulla.test"
        assert rows[0]["stato"] == "sent"
    finally:
        conn.close()

    # Nessuna email residua pendente in outbox; esattamente 1 email inviata a ultra@medulla.test
    stats = processa_outbox_email(db_path, provider=provider)
    assert stats["sent"] == 0
    assert len(provider.sent) == 3  # admin + buyer + voucher_owner
    owner_mails = [m for m in provider.sent if m["to"] == "ultra@medulla.test"]
    assert len(owner_mails) == 1
    assert "5,00 EUR" in owner_mails[0]["subject"]
    assert "50%" not in owner_mails[0]["body"]


def test_p0a_upgrade_da_schema_legacy_sqlite_preserva_dati_e_abilita_voucher_owner_e_v2(tmp_path: Path):
    """Costruisce un DB SQLite con i vecchi CHECK legacy (v6..v9) e applica la migrazione 010."""
    db_path = tmp_path / "legacy.sqlite3"
    conn = open_db(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                nome TEXT NOT NULL,
                applicato_il TEXT NOT NULL
            )
            """
        )
        legacy_006 = (
            SQLITE_MIGRAZIONE_006
            .replace(
                "CHECK (tipo_destinatario IN ('admin', 'buyer', 'voucher_owner'))",
                "CHECK (tipo_destinatario IN ('admin', 'buyer'))",
            )
            .replace(
                "CHECK (modalita_uso IN ('ULTRA_NEXT_MONTH_CREDIT', 'PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT'))",
                "CHECK (modalita_uso IN ('sconto_ultra_5eur', 'regalo_pro_50pct'))",
            )
            .replace(
                "CHECK (stato IN ('attivo', 'riservato', 'trasferito', 'riscattato', 'revocato', 'scaduto'))",
                "CHECK (stato IN ('attivo', 'trasferito', 'riscattato', 'revocato', 'scaduto'))",
            )
            .replace(
                "sconto_percentuale INTEGER NOT NULL DEFAULT 0",
                "sconto_percentuale INTEGER NOT NULL DEFAULT 50",
            )
        )
        for ver, name, sql in [
            (1, "001", MIGRAZIONE_001),
            (2, "002", MIGRAZIONE_002),
            (3, "003", MIGRAZIONE_003),
            (4, "004", MIGRAZIONE_004),
            (5, "005", MIGRAZIONE_005),
            (6, "006", legacy_006),
            (7, "007", SQLITE_MIGRAZIONE_007),
            (8, "008", SQLITE_MIGRAZIONE_008),
            (9, "009", SQLITE_MIGRAZIONE_009),
        ]:
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_version (version, nome, applicato_il) VALUES (?, ?, '2026-12-20T00:00:00Z')",
                (ver, name),
            )

        # Popola righe preesistenti in email_outbox e voucher (inclusa riga legacy)
        conn.execute(
            """
            INSERT INTO email_outbox (
                dedup_key, transaction_id, tipo_destinatario, destinatario_email,
                oggetto, corpo_testo, stato, tentativi, max_tentativi, creato_il, locked_by
            ) VALUES ('tx-old:buyer', 'tx-old', 'buyer', 'old@medulla.test', 'Old', 'Body', 'sent', 1, 5, '2026-12-20T00:00:00Z', NULL)
            """
        )
        conn.execute(
            """
            INSERT INTO voucher (
                voucher_id, codice, proprietario_user_id, origine_transaction_id,
                modalita_uso, valore_centesimi, sconto_percentuale, stato, creato_il
            ) VALUES ('v-old', 'MED-OLD1-OLD2-OLD3', 'u-old', 'tx-old-v', 'sconto_ultra_5eur', 500, 0, 'attivo', '2026-12-20T00:00:00Z')
            """
        )

        # Prima della migrazione 010: accodare voucher_owner DEVE sollevare IntegrityError (NON silenzioso!)
        with pytest.raises(sqlite3.IntegrityError):
            accoda_email_voucher_maturato(
                conn,
                owner_email="ultra@medulla.test",
                voucher={"codice": "MED-TEST-0001-0002"},
                pro_transaction_id="tx-pre-mig",
            )

        # Ora applica migrazioni -> esegue 010 (rebuild transazionale)
        applica_migrazioni(conn)

        # Verifica che la versione 10 sia registrata e i dati preesistenti intatti
        vers = {int(r["version"]) for r in conn.execute("SELECT version FROM schema_version").fetchall()}
        assert 10 in vers
        old_mail = conn.execute("SELECT * FROM email_outbox WHERE dedup_key = 'tx-old:buyer'").fetchone()
        assert old_mail is not None and old_mail["destinatario_email"] == "old@medulla.test"
        old_v = conn.execute("SELECT * FROM voucher WHERE voucher_id = 'v-old'").fetchone()
        assert old_v is not None and old_v["modalita_uso"] == "ULTRA_NEXT_MONTH_CREDIT"

        # Verifica che dopo la migrazione 010:
        # 1) voucher_owner si inserisce senza errori
        accoda_email_voucher_maturato(
            conn,
            owner_email="ultra@medulla.test",
            voucher={"codice": "MED-POST-0001-0002"},
            pro_transaction_id="tx-post-mig",
        )
        post_mail = conn.execute(
            "SELECT * FROM email_outbox WHERE dedup_key = 'tx-post-mig:voucher_owner'"
        ).fetchone()
        assert post_mail is not None

        # 2) modalita_uso legacy 'regalo_pro_50pct' viene respinta dal CHECK
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO voucher (
                    voucher_id, codice, proprietario_user_id, origine_transaction_id,
                    modalita_uso, valore_centesimi, sconto_percentuale, stato, creato_il
                ) VALUES ('v-bad', 'MED-BAD1-BAD2-BAD3', 'u-old', 'tx-bad', 'regalo_pro_50pct', 500, 50, 'attivo', '2026-12-24T00:00:00Z')
                """
            )

        # 3) Voucher v2: reserve ('riservato') + transfer + riscatto funzionano dopo la migrazione
        get_or_create_utente(conn, "u-old", "old@medulla.test")
        get_or_create_utente(conn, "u-new-pro", "newpro@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = 'u-old'")
            conn.execute(
                """
                INSERT INTO voucher (
                    voucher_id, codice, proprietario_user_id, origine_transaction_id,
                    modalita_uso, valore_centesimi, sconto_percentuale, stato, creato_il
                ) VALUES ('v-gift', 'MED-GIFT-0001-0002', 'u-old', 'tx-gift-orig', NULL, 500, 0, 'attivo', '2026-12-24T00:00:00Z')
                """
            )
    finally:
        conn.close()

    ris = prenota_voucher_rinnovo(
        db_path,
        voucher_id="v-old",
        user_id="u-old",
        modalita="ULTRA_NEXT_MONTH_CREDIT",
        target_billing_period="2027-01",
        reserved_for_payment_id="pay-mig-1",
        now_utc=datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc),
    )
    assert ris["stato"] == "riservato"

    tr = trasferisci_voucher(
        db_path,
        voucher_id="v-gift",
        proprietario_user_id="u-old",
        beneficiario_user_id="u-new-pro",
    )
    assert tr["stato"] == "trasferito"

    # Riscatto completo sul prezzo Pro reale: lo sconto è limitato a 499 cent (4,99 EUR).
    tx_res = elabora_evento_webhook(
        db_path,
        payload={
            "event_id": "evt-gift-redeem",
            "event_type": "payment.completed",
            "transaction_id": "tx-gift-redeem",
            "user_id": "u-new-pro",
            "piano": "pro",
            "voucher_code": "MED-GIFT-0001-0002",
            "voucher_mode": "PRO_FIRST_ACTIVATION_FEE",
            "is_first_activation": True,
        },
    )
    assert tx_res["transaction"]["sconto_centesimi"] == 499
    assert tx_res["voucher_applicato"]["stato"] == "riscattato"


def test_p0a_ddl_postgres_e_mysql_statici_rigorosi():
    """Verifica statica rigorosa dei DDL PostgreSQL (002 + 007 + rollback) e MySQL (006 + 010)."""
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    sql_002 = (mig_dir / "002_commerciale_persistenza_voucher_email.sql").read_text(encoding="utf-8")
    sql_007 = (mig_dir / "007_allineamento_constraint_voucher_email.sql").read_text(encoding="utf-8")
    sql_007_rb = (mig_dir / "007_rollback.sql").read_text(encoding="utf-8")

    # 002 fresh install
    for token in (
        "chk_medulla_voucher_modalita_uso",
        "ULTRA_NEXT_MONTH_CREDIT",
        "PRO_FIRST_ACTIVATION_FEE",
        "PRO_NEXT_MONTH_CREDIT",
        "chk_medulla_voucher_stato",
        "'riservato'",
        "sconto_percentuale INTEGER NOT NULL DEFAULT 0",
        "chk_medulla_email_outbox_tipo_dest",
        "'voucher_owner'",
    ):
        assert token in sql_002, f"Token mancante in 002: {token}"
    assert "regalo_pro_50pct" not in sql_002
    assert "sconto_ultra_5eur" not in sql_002
    assert "DEFAULT 50 " not in sql_002

    # 007 upgrade + rollback
    assert "pg_constraint" in sql_007
    assert "chk_medulla_voucher_modalita_uso" in sql_007
    assert "chk_medulla_voucher_stato" in sql_007
    assert "chk_medulla_email_outbox_tipo_dest" in sql_007
    assert "'voucher_owner'" in sql_007
    assert "'riservato'" in sql_007
    assert "SET DEFAULT 0" in sql_007
    assert "VALUES (10, '010_allineamento_constraint_voucher_email'" in sql_007
    for c_name in ("chk_medulla_voucher_modalita_uso", "chk_medulla_voucher_stato", "chk_medulla_email_outbox_tipo_dest"):
        assert f"DROP CONSTRAINT IF EXISTS {c_name}" in sql_007_rb

    # Verifica comportamento fail-safe di 007_rollback.sql:
    # 1) Transazione atomica e guardia DO $$ con RAISE EXCEPTION PRIMA di qualsiasi DROP/UPDATE/DELETE
    assert "BEGIN;" in sql_007_rb and "COMMIT;" in sql_007_rb
    idx_raise = sql_007_rb.find("RAISE EXCEPTION")
    idx_first_drop = sql_007_rb.find("DROP CONSTRAINT")
    idx_first_delete = sql_007_rb.find("DELETE FROM medulla_schema_version")
    assert idx_raise != -1 and idx_first_drop != -1 and idx_first_delete != -1
    assert idx_raise < idx_first_drop < idx_first_delete, "La guardia RAISE EXCEPTION deve precedere DROP e DELETE"

    # 2) Controlli obbligatori su dati/stati v2 incompatibili e indicazione backup/migrazione forward
    for guard_token in (
        "stato = 'riservato'",
        "reserved_for_payment_id IS NOT NULL",
        "'PRO_FIRST_ACTIVATION_FEE'",
        "'PRO_NEXT_MONTH_CREDIT'",
        "tipo_destinatario = 'voucher_owner'",
        "backup",
        "migrazione forward",
    ):
        assert guard_token in sql_007_rb, f"Guardia fail-safe mancante in 007_rollback.sql: {guard_token}"

    # 3) Vietata ogni riconversione automatica delle modalità Pro v2 verso regalo_pro_50pct
    assert not re.search(r"SET\s+modalita_uso\s*=\s*'regalo_pro_50pct'", sql_007_rb, re.IGNORECASE)

    # 4) Nel solo ramo compatibile: ripristino default e di TUTTI e tre i CHECK legacy (mai schema senza vincoli)
    for restore_token in (
        "ALTER COLUMN sconto_percentuale SET DEFAULT 50",
        "ADD CONSTRAINT chk_medulla_voucher_modalita_uso_legacy",
        "ADD CONSTRAINT chk_medulla_voucher_stato_legacy",
        "ADD CONSTRAINT chk_medulla_email_outbox_tipo_dest_legacy",
        "CHECK (stato IN ('attivo', 'trasferito', 'riscattato', 'revocato', 'scaduto'))",
        "CHECK (tipo_destinatario IN ('admin', 'buyer'))",
    ):
        assert restore_token in sql_007_rb, f"Ripristino vincoli legacy mancante in 007_rollback.sql: {restore_token}"

    # Runtime POSTGRES_MIGRAZIONE_006 + 010 e MYSQL_MIGRAZIONE_006 + 010
    pg_all = "\n".join(POSTGRES_MIGRAZIONE_006 + POSTGRES_MIGRAZIONE_010)
    assert "sconto_percentuale INTEGER NOT NULL DEFAULT 0" in pg_all
    assert "sconto_percentuale INTEGER NOT NULL DEFAULT 50" not in pg_all
    assert "'voucher_owner'" in pg_all
    assert "'riservato'" in pg_all

    my_006 = "\n".join(MYSQL_MIGRAZIONE_006)
    assert "sconto_percentuale INT NOT NULL DEFAULT 0" in my_006
    assert "DEFAULT 50," not in my_006
    assert any("MODIFY COLUMN sconto_percentuale INT NOT NULL DEFAULT 0" in s for s in MYSQL_MIGRAZIONE_010)


# =====================================================================
# 2. P1-B — Zero leak token/costi/provider/cause a Pro/Ultra non-admin
# =====================================================================


class _FakeBranchProvider:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"

    def __init__(self, *, fail_error: GenerationError | None = None):
        self.fail_error = fail_error

    def genera(self, prompt: str):
        if self.fail_error:
            raise self.fail_error
        return BranchQuizDraft(
            questions=[
                QuestionDraft(
                    kind="single",
                    prompt=f"Domanda verifica {i} sul testo?",
                    situation="",
                    sentence="",
                    wrong="",
                    options=["Risposta A", "Risposta B"],
                    correctIndex=0,
                    correctIndexes=[],
                    correct=False,
                    pairTerms=[],
                    rationales=["Corretta", "Errata"],
                    explanation="Spiegazione didattica",
                    sourceRefs=["b1"],
                    difficulty="base",
                )
                for i in range(3)
            ]
        )


class _FakeVoiceEval:
    provider_name = "groq"
    model = "openai/gpt-oss-20b"
    last_usage = {"inputTokens": 120, "outputTokens": 45}

    def valuta(self, prompt: str):
        return ValutazioneOraleLLM(
            score=84,
            covered=["Scarsità"],
            missing=[],
            advice="Esposizione chiara e sintetica.",
        )


def _setup_tree_for_user(app, user_id: str, ext_id: str) -> None:
    ustore = app.state.store.per_utente(user_id)
    ustore.save(
        ext_id,
        "extraction.json",
        {
            "id": ext_id,
            "documentId": "d" * 32,
            "blocks": [
                {
                    "id": "b1",
                    "page": 1,
                    "text": "La scarsita delle risorse impone scelte razionali e un costo opportunita.",
                }
            ],
        },
    )
    ustore.save(
        ext_id,
        "concept-tree.json",
        {
            "treeHash": "hash_p1b_ok",
            "complete": True,
            "tree": {
                "rootTitle": "Economia",
                "branches": [
                    {
                        "id": "branch-1",
                        "title": "Scarsità",
                        "originBlocks": ["b1"],
                        "nodes": [
                            {
                                "id": "node-1",
                                "title": "Costo Opportunità",
                                "summary": "Ogni scelta implica una rinuncia.",
                                "originBlocks": ["b1"],
                                "keyTerms": ["Scarsità", "Costo opportunità"],
                            }
                        ],
                    }
                ],
            },
        },
    )


def test_p1b_non_admin_pro_ultra_zero_leak_e_admin_mantiene_dettagli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")

    app = create_app(tmp_path)
    app.state.generation_provider = _FakeBranchProvider()
    app.state.voice_evaluator = _FakeVoiceEval()
    client = TestClient(app)

    u_pro = "20000000-0000-4000-8000-000000000001"
    u_ultra = "20000000-0000-4000-8000-000000000002"
    u_admin = "20000000-0000-4000-8000-000000000003"
    h_pro = {"Authorization": f"Bearer {_jwt(u_pro, 'pro@medulla.test')}"}
    h_ultra = {"Authorization": f"Bearer {_jwt(u_ultra, 'ultra@medulla.test')}"}
    h_admin = {"Authorization": f"Bearer {_jwt(u_admin, 'admin@medulla.test')}"}

    for h in (h_pro, h_ultra, h_admin):
        assert client.get("/me", headers=h).status_code == 200
    db_path = tmp_path / "accounts.sqlite3"
    _set_piano(db_path, u_pro, "pro")
    _set_piano(db_path, u_ultra, "ultra")
    _set_piano(db_path, u_admin, "ultra")

    ext_id = "e" * 32
    for uid in (u_pro, u_ultra, u_admin):
        _setup_tree_for_user(app, uid, ext_id)

    # 1. Pro non-admin: branch quiz preview, generate (201), cache (200), list (200)
    r_prev = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz/preview",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 3},
        headers=h_pro,
    )
    assert r_prev.status_code == 200, r_prev.text
    assert _find_sensitive_keys(r_prev.json()) == []
    assert r_prev.json()["fitsBudget"] is True

    r_gen = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 3},
        headers=h_pro,
    )
    assert r_gen.status_code == 201, r_gen.text
    assert _find_sensitive_keys(r_gen.json()) == []

    r_cached = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 3},
        headers=h_pro,
    )
    assert r_cached.status_code == 200, r_cached.text
    assert r_cached.json()["cached"] is True
    assert _find_sensitive_keys(r_cached.json()) == []

    r_list = client.get(f"/extractions/{ext_id}/concept-tree/quiz", headers=h_pro)
    assert r_list.status_code == 200
    assert _find_sensitive_keys(r_list.json()) == []

    # 2. Pro non-admin: errore provider non espone 'cause' né nome fornitore
    app.state.generation_provider = _FakeBranchProvider(
        fail_error=GenerationError(
            "provider_failed",
            "Groq HTTP 429 rate limit",
            causa={"fornitore": "groq", "statoHttp": 429, "tipo": "rate_limit"},
        )
    )
    r_err = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 4, "idempotencyKey": "err-key-1"},
        headers=h_pro,
    )
    assert r_err.status_code == 502
    assert _find_sensitive_keys(r_err.json()) == []
    assert "groq" not in r_err.text.lower()

    # Admin sullo stesso errore vede 'cause'
    r_err_adm = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 4, "idempotencyKey": "err-key-adm"},
        headers=h_admin,
    )
    assert r_err_adm.status_code == 502
    assert "cause" in r_err_adm.json()["detail"]

    # Ripristina provider OK
    app.state.generation_provider = _FakeBranchProvider()

    # 3. Ultra non-admin: Voice Recall preview + run -> zero chiavi sensibili
    r_vprev = client.post(
        f"/extractions/{ext_id}/voice-recall/preview",
        json={"branchId": "branch-1", "nodeId": "node-1", "inputTipo": "testo"},
        headers=h_ultra,
    )
    assert r_vprev.status_code == 200, r_vprev.text
    assert _find_sensitive_keys(r_vprev.json()) == []
    assert r_vprev.json()["fitsBudget"] is True

    r_vrun = client.post(
        f"/extractions/{ext_id}/voice-recall",
        data={
            "text": "La scarsita delle risorse comporta sempre un costo opportunita nelle scelte economiche.",
            "branchId": "branch-1",
            "nodeId": "node-1",
        },
        headers=h_ultra,
    )
    assert r_vrun.status_code == 200, r_vrun.text
    assert _find_sensitive_keys(r_vrun.json()) == []
    assert r_vrun.json()["score"] > 0

    # 4. Admin mantiene tutti i dettagli su branch quiz e voice recall
    r_adm_bq = client.post(
        f"/extractions/{ext_id}/concept-tree/quiz/preview",
        json={"branchId": "branch-1", "treeHash": "hash_p1b_ok", "questionCount": 3},
        headers=h_admin,
    )
    assert r_adm_bq.status_code == 200
    assert "maxCostUsd" in r_adm_bq.json()
    assert "remainingBudgetUsd" in r_adm_bq.json()

    r_adm_vr = client.post(
        f"/extractions/{ext_id}/voice-recall/preview",
        json={"branchId": "branch-1", "nodeId": "node-1", "inputTipo": "testo"},
        headers=h_admin,
    )
    assert r_adm_vr.status_code == 200
    assert "maxCostUsd" in r_adm_vr.json()
    assert "valutatore" in r_adm_vr.json()


# =====================================================================
# 3. P1-C — Multi-tenant e percorso DB dei duelli (anche su storage remoto)
# =====================================================================


def test_p1c_duelli_usa_base_root_app_ignora_env_e_isola_storage_remoto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    # Imposta FORMAZIONE_DATA_DIR a una cartella COMPLETAMENTE DIVERSA per dimostrare che viene ignorata!
    wrong_dir = tmp_path / "wrong_env_dir"
    wrong_dir.mkdir()
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(wrong_dir))

    app_dir = tmp_path / "real_app_dir"
    app_dir.mkdir()
    backend = InMemoryStorageBackend()
    app = create_app(app_dir)
    app.state.store = Store(app_dir, backend=backend)
    client = TestClient(app)

    u_pro = "30000000-0000-4000-8000-000000000001"
    u_free = "30000000-0000-4000-8000-000000000002"
    h_pro = {"Authorization": f"Bearer {_jwt(u_pro, 'pro_duel@medulla.test')}"}
    h_free = {"Authorization": f"Bearer {_jwt(u_free, 'free_duel@medulla.test')}"}

    assert client.get("/me", headers=h_pro).status_code == 200
    assert client.get("/me", headers=h_free).status_code == 200
    _set_piano(app_dir / "accounts.sqlite3", u_pro, "pro")

    # Entrambi gli utenti hanno lo STESSO extraction_id nello storage remoto (test isolamento multi-tenant!)
    shared_ext_id = "f" * 32
    questions = [
        {
            "id": f"q{i}",
            "kind": "single",
            "prompt": f"Domanda duello {i}?",
            "options": [{"id": f"o{i}_0", "text": "Giusta"}, {"id": f"o{i}_1", "text": "Errata"}],
            "correctOptionId": f"o{i}_0",
            "explanation": f"Spiegazione segreta {i}",
        }
        for i in range(6)
    ]
    app.state.store.per_utente(u_pro).save(shared_ext_id, "course.json", {"title": "Corso Pro", "questions": questions})
    app.state.store.per_utente(u_free).save(shared_ext_id, "course.json", {"title": "Corso Free Separato", "questions": questions})
    # Stato gamification iniziale distinto per Free con xp = 77 (non deve essere sovrascritto da Pro!)
    app.state.store.per_utente(u_free).save(
        shared_ext_id,
        "gamification.json",
        {"schemaVersion": 1, "extractionId": shared_ext_id, "xp": 77, "livello": 1},
    )

    # 1. Pro crea duello -> scritto nel DB di app_dir (NON wrong_dir!)
    r_create = client.post("/duels", json={"extraction_id": shared_ext_id, "n_domande": 5}, headers=h_pro)
    assert r_create.status_code == 201, r_create.text
    duel_id = r_create.json()["duello_id"]
    invite_code = r_create.json()["codice_invito"]
    assert not (wrong_dir / "accounts.sqlite3").exists()

    # 2. Invito pubblico usa lo stesso DB di app_dir e NON espone soluzioni
    r_inv = client.get(f"/duels/invite/{invite_code}")
    assert r_inv.status_code == 200, r_inv.text
    assert "Spiegazione segreta" not in r_inv.text
    assert "correctIndex" not in r_inv.text

    # 3. Free accetta e avvia (soluzioni nascoste)
    assert client.post(f"/duels/{duel_id}/accept", json={"codice_invito": invite_code}, headers=h_free).status_code == 200
    r_start_free = client.post(f"/duels/{duel_id}/start", headers=h_free)
    assert r_start_free.status_code == 200
    domande = r_start_free.json()["domande"]
    assert all("correctIndex" not in d and "explanation" not in d for d in domande)

    # Prima della consegna, /result blocca con 409
    assert client.get(f"/duels/{duel_id}/result", headers=h_free).status_code == 409

    # 4. Pro avvia e consegna (5/5 corrette), Free consegna (0/5 corrette) -> duello chiuso
    r_start_pro = client.post(f"/duels/{duel_id}/start", headers=h_pro)
    assert r_start_pro.status_code == 200
    r_sub_pro = client.post(
        f"/duels/{duel_id}/submit",
        json={"risposte": [{"domanda_id": d["domanda_id"], "scelta": 0, "ms": 1000} for d in domande]},
        headers=h_pro,
    )
    assert r_sub_pro.status_code == 200 and r_sub_pro.json()["duello_chiuso"] is False

    r_sub_free = client.post(
        f"/duels/{duel_id}/submit",
        json={"risposte": [{"domanda_id": d["domanda_id"], "scelta": 1, "ms": 1500} for d in domande]},
        headers=h_free,
    )
    assert r_sub_free.status_code == 200 and r_sub_free.json()["duello_chiuso"] is True

    # 5. Risultato per entrambi e isolamento gamification su storage remoto:
    # Free (perdente, +5 XP) ha 77 + 5 = 82 nel proprio store; Pro (vincitore, +30 XP) ha 30 solo nel proprio store!
    r_res_free = client.get(f"/duels/{duel_id}/result", headers=h_free)
    assert r_res_free.status_code == 200
    assert r_res_free.json()["stato"] == "completato"
    assert r_res_free.json()["esito"]["vincitore_id"] == u_pro
    assert len(r_res_free.json()["soluzioni"]) == 5

    r_res_pro = client.get(f"/duels/{duel_id}/result", headers=h_pro)
    assert r_res_pro.status_code == 200
    assert r_res_pro.json()["esito"]["vincitore_id"] == u_pro

    g_free = app.state.store.per_utente(u_free).load(shared_ext_id, "gamification.json")
    g_pro = app.state.store.per_utente(u_pro).load(shared_ext_id, "gamification.json")
    assert g_free["xp"] == 82
    assert g_pro["xp"] == 30
    # Nessun file globale scritto su store root senza utente!
    assert app.state.store.load(shared_ext_id, "gamification.json") is None
    assert not (wrong_dir / "accounts.sqlite3").exists()


# =====================================================================
# 4. P2 — Guardia anti-rete e assenza chiavi/fallback provider reale
# =====================================================================


def test_p2_guardia_anti_rete_blocca_host_esterni_e_neutralizza_api_keys():
    # Nessuna *_API_KEY deve essere presente di default nei test
    leaked_keys = [k for k in os.environ if k.upper().endswith("_API_KEY")]
    assert leaked_keys == [], f"Chiavi API non neutralizzate nell'ambiente test: {leaked_keys}"

    # Tentativo diretto verso api.groq.com bloccato dalla guardia
    with pytest.raises(ExternalNetworkBlockedError):
        socket.create_connection(("api.groq.com", 443), timeout=1)

    with pytest.raises(ExternalNetworkBlockedError):
        socket.getaddrinfo("api.openai.com", 443)

    # Tentativo di creare un provider reale senza chiavi -> fallisce localmente senza rete
    from formazione_api.generation.selection import create_provider

    with pytest.raises(GenerationError) as exc:
        create_provider()
    assert exc.value.code == "not_configured"
