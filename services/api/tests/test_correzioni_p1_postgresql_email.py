"""Test di regressione per P1-01 (source_referral_id), P1-02 (referral NULL PG) e P1-03 (email wiring)."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import (
    applica_migrazioni,
    db_transaction,
    inizializza_db,
    open_db,
    resolve_db_path,
)
from formazione_api.account.db_postgres import PostgresConnectionAdapter
from formazione_api.account.email_adapters import PermanentEmailError, create_email_provider
from formazione_api.account.email_outbox import (
    EmailProviderDisabledError,
    MockEmailProvider,
    NoopEmailProvider,
    processa_outbox_email,
)
from formazione_api.account.email_outbox_worker import process_outbox_worker_tick
from formazione_api.account.migrazioni_008 import MYSQL_MIGRAZIONE_008, POSTGRES_MIGRAZIONE_008
from formazione_api.account.migrazioni_011 import MYSQL_MIGRAZIONE_011, POSTGRES_MIGRAZIONE_011
from formazione_api.account.pagamenti import elabora_evento_webhook, firma_webhook
from formazione_api.account.postgres_migrations import POSTGRES_MIGRAZIONI, applica_migrazioni_postgres
from formazione_api.account.referral_repo import (
    ReferralCodeUnknown,
    applica_referral,
    assicura_codice_referral,
    registra_accesso_recente,
)
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.main import create_app

SUPABASE_URL = "https://p1-test.medulla.test"
JWT_SECRET = "segreto-jwt-correzioni-p1-32-caratteri!!"
WEBHOOK_SECRET = "whsec-correzioni-p1-test-2026!!"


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


def _post_webhook(client: TestClient, payload: dict) -> object:
    raw = json.dumps(payload).encode("utf-8")
    sig = f"sha256={firma_webhook(raw, WEBHOOK_SECRET)}"
    return client.post(
        "/billing/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )


# =====================================================================
# P1-01 — source_referral_id VARCHAR(160) & Migrazione forward 011
# =====================================================================


def test_p1_01_ddl_fresh_e_migrazione_011_postgres_mysql():
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    sql_004 = (mig_dir / "004_voucher_v2_e_audit_piano.sql").read_text(encoding="utf-8")
    sql_008 = (mig_dir / "008_source_referral_id_varchar_160.sql").read_text(encoding="utf-8")
    sql_008_rb = (mig_dir / "008_rollback.sql").read_text(encoding="utf-8")

    # Fresh install 004 + migrazioni_008 allineati a VARCHAR(160)
    assert "source_referral_id VARCHAR(160) NULL" in sql_004
    assert "source_referral_id VARCHAR(64)" not in sql_004
    assert any("source_referral_id VARCHAR(160) NULL" in s for s in POSTGRES_MIGRAZIONE_008)
    assert any("source_referral_id VARCHAR(160) NULL" in s for s in MYSQL_MIGRAZIONE_008)

    # Migrazione forward 008 (schema version 11) + rollback fail-safe
    assert "ALTER TABLE medulla_voucher" in sql_008
    assert "ALTER COLUMN source_referral_id TYPE VARCHAR(160)" in sql_008
    assert "VALUES (11, '011_source_referral_id_varchar_160'" in sql_008
    assert "RAISE EXCEPTION" in sql_008_rb
    assert "LENGTH(source_referral_id) > 64" in sql_008_rb
    assert sql_008_rb.find("RAISE EXCEPTION") < sql_008_rb.find("TYPE VARCHAR(64)")

    # Runtime migrations versione 11
    assert [v for v, _, _ in POSTGRES_MIGRAZIONI] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
    assert any("ALTER COLUMN source_referral_id TYPE VARCHAR(160)" in s for s in POSTGRES_MIGRAZIONE_011)
    assert any("MODIFY COLUMN source_referral_id VARCHAR(160) NULL" in s for s in MYSQL_MIGRAZIONE_011)


def test_p1_01_conversione_pro_due_uuid_canonici_76_char_e_upgrade_da_v10(tmp_path: Path):
    db_path = tmp_path / "p1_01.sqlite3"
    inizializza_db(db_path)

    u_ultra = "11111111-2222-4333-8444-555555555555"
    u_inv = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    conn = open_db(db_path)
    try:
        get_or_create_utente(conn, u_ultra, "ultra_uuid@medulla.test")
        get_or_create_utente(conn, u_inv, "inv_uuid@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (u_ultra,))
        codice = assicura_codice_referral(conn, u_ultra)
        applica_referral(conn, u_inv, codice)
    finally:
        conn.close()

    mock_email = MockEmailProvider()
    res = elabora_evento_webhook(
        db_path,
        payload={
            "event_id": "evt-p1-01-uuid",
            "event_type": "payment.completed",
            "transaction_id": "tx-p1-01-uuid",
            "user_id": u_inv,
            "piano": "pro",
        },
        email_provider=mock_email,
    )
    voucher = res["voucher_generato"]
    assert voucher is not None
    expected_ref = f"ref:{u_ultra}:{u_inv}"
    assert len(expected_ref) == 77
    assert voucher["source_referral_id"] == expected_ref
    assert len(voucher["source_referral_id"]) <= 160

    # Verifica upgrade da v10 -> v11 su adapter PostgreSQL mockato: emette l'ALTER COLUMN TYPE VARCHAR(160)
    executed_pg: list[str] = []

    class _RecordingPgCursor:
        def __init__(self, sq: sqlite3.Connection):
            self._cur = sq.cursor()

        def execute(self, sql: str, params=None):
            executed_pg.append(sql)
            up = sql.strip().upper()
            if (
                up.startswith(("DO $$", "REVOKE ", "DROP POLICY", "CREATE POLICY"))
                or (
                    "ALTER TABLE" in up
                    and ("CONSTRAINT" in up or "ALTER COLUMN" in up or "ROW LEVEL SECURITY" in up)
                )
            ):
                return
            adapted = sql.replace("%s", "?")
            adapted = re.sub(r"\bTIMESTAMPTZ\b", "TEXT", adapted, flags=re.IGNORECASE)
            adapted = re.sub(r"\bADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\b", "ADD COLUMN", adapted, flags=re.IGNORECASE)
            adapted = re.sub(
                r"\bINTEGER\s+GENERATED\s+ALWAYS\s+AS\s+IDENTITY\s+PRIMARY\s+KEY\b",
                "INTEGER PRIMARY KEY AUTOINCREMENT",
                adapted,
                flags=re.IGNORECASE,
            )
            if params is None:
                self._cur.execute(adapted)
            else:
                self._cur.execute(adapted, tuple(str(p) if hasattr(p, "isoformat") else p for p in params))

        def fetchone(self):
            r = self._cur.fetchone()
            return dict(r) if r is not None else None

        def fetchall(self):
            return [dict(r) for r in self._cur.fetchall()]

        @property
        def rowcount(self):
            return self._cur.rowcount

    class _RecordingPgConn:
        def __init__(self):
            self._sq = sqlite3.connect(":memory:", isolation_level=None)
            self._sq.row_factory = sqlite3.Row
            self.autocommit = True

        def cursor(self):
            return _RecordingPgCursor(self._sq)

        def commit(self):
            if self._sq.in_transaction:
                self._sq.execute("COMMIT")

        def rollback(self):
            if self._sq.in_transaction:
                self._sq.execute("ROLLBACK")

        def close(self):
            self._sq.close()

    pg_conn = PostgresConnectionAdapter(_RecordingPgConn())
    try:
        # Simula DB già migrato fino alla versione 10
        applica_migrazioni_postgres(pg_conn)
        pg_conn.execute("DELETE FROM medulla_schema_version WHERE version = 11")
        executed_pg.clear()

        # Upgrade da v10 -> v11
        applica_migrazioni_postgres(pg_conn)
        assert any("ALTER COLUMN source_referral_id TYPE VARCHAR(160)" in s for s in executed_pg)
        vers = [int(r["version"]) for r in pg_conn.execute("SELECT version FROM medulla_schema_version ORDER BY version").fetchall()]
        assert vers == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
    finally:
        pg_conn.close()


# =====================================================================
# P1-02 — Referral NULL-safe compatibile PostgreSQL (zero ? IS NULL)
# =====================================================================


class _StrictPostgresNullGuardConn:
    """Wrapper SQLite che fallisce come psycopg v3 (IndeterminateDatatype) se vede '? IS NULL'."""

    def __init__(self, inner: sqlite3.Connection):
        self._inner = inner

    @property
    def in_transaction(self) -> bool:
        return self._inner.in_transaction

    def execute(self, sql: str, params=()):
        if re.search(r"(?:\?|%s|\$\d+)\s+IS\s+NULL", sql, flags=re.IGNORECASE):
            raise AssertionError(f"Parametro NULL non tipizzato vietato su PostgreSQL: {sql}")
        return self._inner.execute(sql, params)


def test_p1_02_referral_accessi_recenti_tutte_combinazioni_null_e_finestra_24h(tmp_path: Path):
    db_path = tmp_path / "p1_02.sqlite3"
    inizializza_db(db_path)
    raw = open_db(db_path)
    conn = _StrictPostgresNullGuardConn(raw)
    try:
        u1 = "22222222-2222-4222-8222-222222222221"
        u2 = "22222222-2222-4222-8222-222222222222"
        get_or_create_utente(raw, u1, "invitante@medulla.test")
        get_or_create_utente(raw, u2, "invitato@medulla.test")

        # 1. device NULL / IP presente
        registra_accesso_recente(conn, u1, None, "ip_hash_1")
        # Ripetizione entro 24h -> NON duplica
        registra_accesso_recente(conn, u1, None, "ip_hash_1")
        # 2. device presente / IP NULL -> distinta dalla precedente (nessuna collisione!)
        registra_accesso_recente(conn, u1, "dev_hash_1", None)
        # 3. entrambi presenti
        registra_accesso_recente(conn, u1, "dev_hash_1", "ip_hash_1")
        # 4. entrambi assenti -> no-op
        registra_accesso_recente(conn, u1, None, None)

        rows = raw.execute("SELECT device_hash, ip_hash FROM accessi_recenti WHERE user_id = ?", (u1,)).fetchall()
        assert len(rows) == 3
        coppie = {(r["device_hash"], r["ip_hash"]) for r in rows}
        assert coppie == {(None, "ip_hash_1"), ("dev_hash_1", None), ("dev_hash_1", "ip_hash_1")}

        # 5. Oltre 24 ore -> nuova registrazione consentita
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        with db_transaction(raw):
            raw.execute(
                "UPDATE accessi_recenti SET visto_il = ? WHERE user_id = ? AND device_hash IS NULL AND ip_hash = ?",
                (old_iso, u1, "ip_hash_1"),
            )
        registra_accesso_recente(conn, u1, None, "ip_hash_1")
        rows_after = raw.execute(
            "SELECT * FROM accessi_recenti WHERE user_id = ? AND device_hash IS NULL AND ip_hash = ?",
            (u1, "ip_hash_1"),
        ).fetchall()
        assert len(rows_after) == 2

        # 6. Riscatto valido, codice sconosciuto e doppio riscatto (con device NULL / IP presente)
        codice = assicura_codice_referral(raw, u1)
        r_ok = applica_referral(conn, u2, codice, device_hash=None, ip_hash="ip_hash_2", is_redeem=True)
        assert r_ok.accreditato is True and r_ok.esito == "ACCREDITATO"
        r_dup = applica_referral(conn, u2, codice, device_hash=None, ip_hash="ip_hash_2", is_redeem=True)
        assert r_dup.accreditato is False

        u3 = "22222222-2222-4222-8222-222222222223"
        get_or_create_utente(raw, u3, "terzo@medulla.test")
        with pytest.raises(ReferralCodeUnknown):
            applica_referral(conn, u3, "REF-ZZZZ9999", device_hash="dev_3", ip_hash=None, is_redeem=True)
    finally:
        raw.close()


# =====================================================================
# P1-03 — Provider email reale via factory e ZERO falsi 'sent'
# =====================================================================


def test_p1_03_create_app_smtp_locale_irraggiungibile_nessuna_riga_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Riproduce esattamente lo scenario Kimi: create_app() reale + EMAIL_PROVIDER=smtp su 127.0.0.1:9."""
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("ADMIN_NOTIFICATION_EMAIL", "admin@medulla.test")
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "9")
    monkeypatch.setenv("SMTP_STARTTLS", "false")
    monkeypatch.setenv("EMAIL_FROM", "noreply@medulla.test")
    monkeypatch.setenv("EMAIL_TIMEOUT_SECONDS", "1")

    app = create_app(tmp_path)
    # Nessun mock iniettato su app.state.email_provider!
    assert app.state.email_provider is None
    client = TestClient(app)

    uid = "33333333-3333-4333-8333-333333333331"
    h_user = {"Authorization": f"Bearer {_jwt(uid, 'buyer@medulla.test')}"}
    assert client.get("/me", headers=h_user).status_code == 200

    res = _post_webhook(
        client,
        {
            "event_id": "evt-smtp-down-1",
            "event_type": "payment.completed",
            "transaction_id": "tx-smtp-down-1",
            "user_id": uid,
            "piano": "pro",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["email_outbox"]["sent"] == 0
    assert body["email_outbox"]["retry_wait"] == 2

    conn = open_db(resolve_db_path(tmp_path))
    try:
        rows = conn.execute("SELECT * FROM email_outbox WHERE transaction_id = 'tx-smtp-down-1'").fetchall()
        assert len(rows) == 2
        for r in rows:
            assert r["stato"] == "retry_wait"
            assert int(r["tentativi"]) == 1
            assert r["ultimo_errore"] is not None and "SMTP" in r["ultimo_errore"]
            assert r["prossimo_tentativo_il"] is not None
            assert r["inviato_il"] is None
    finally:
        conn.close()


def test_p1_03_noop_e_config_mancante_non_marcano_mai_sent_e_visibili_admin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("EMAIL_PROVIDER", "noop")

    # Anche una chiamata diretta a NoopEmailProvider.send() non deve mai fingere successo
    with pytest.raises(EmailProviderDisabledError):
        NoopEmailProvider().send(to_email="a@b.it", subject="S", body_text="B")

    app = create_app(tmp_path)
    client = TestClient(app)

    uid = "33333333-3333-4333-8333-333333333332"
    admin_uid = "33333333-3333-4333-8333-333333333339"
    h_user = {"Authorization": f"Bearer {_jwt(uid, 'noop_buyer@medulla.test')}"}
    h_admin = {"Authorization": f"Bearer {_jwt(admin_uid, 'admin@medulla.test')}"}
    assert client.get("/me", headers=h_user).status_code == 200
    assert client.get("/me", headers=h_admin).status_code == 200

    r = _post_webhook(
        client,
        {
            "event_id": "evt-noop-1",
            "event_type": "payment.completed",
            "transaction_id": "tx-noop-1",
            "user_id": uid,
            "piano": "pro",
        },
    )
    assert r.status_code == 200
    assert r.json()["email_outbox"]["sent"] == 0

    outbox_admin = client.get("/admin/email-outbox", headers=h_admin)
    assert outbox_admin.status_code == 200
    items = outbox_admin.json()["items"]
    assert len(items) == 2
    assert all(i["stato"] == "pending" for i in items)
    assert all("EMAIL_PROVIDER_NOT_CONFIGURED" in (i["ultimo_errore"] or "") for i in items)

    # Configurazione SMTP incompleta (SMTP_HOST vuoto) -> nessun crash e nessuna riga 'sent'
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("EMAIL_FROM", raising=False)
    tick_res = process_outbox_worker_tick(tmp_path)
    assert tick_res["sent"] == 0

    # Quando finalmente un provider mock è configurato/iniettato, il worker recupera e invia le 2 pending!
    mock_prov = MockEmailProvider()
    tick_ok = process_outbox_worker_tick(tmp_path, provider=mock_prov)
    assert tick_ok["sent"] == 2
    assert len(mock_prov.sent) == 2


def test_p1_03_errore_permanente_failed_e_due_worker_concorrenti(tmp_path: Path):
    db_path = tmp_path / "p1_03_worker.sqlite3"
    inizializza_db(db_path)

    # 1. Errore permanente -> failed immediato senza loop
    conn = open_db(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO email_outbox (
                dedup_key, transaction_id, tipo_destinatario, destinatario_email,
                oggetto, corpo_testo, stato, tentativi, max_tentativi,
                prossimo_tentativo_il, creato_il
            ) VALUES ('tx-perm:buyer', 'tx-perm', 'buyer', 'bad@medulla.test', 'S', 'B', 'pending', 0, 5, ?, ?)
            """,
            (now_iso, now_iso),
        )
    conn.close()

    class _PermFailProvider:
        def send(self, *, to_email: str, subject: str, body_text: str) -> None:
            raise PermanentEmailError("Destinatario rifiutato 550")

    res_perm = processa_outbox_email(db_path, provider=_PermFailProvider())
    assert res_perm["failed"] == 1 and res_perm["retry_wait"] == 0 and res_perm["sent"] == 0

    # 2. Due worker concorrenti su 1 email -> esattamente 1 invio grazie al lease atomico
    conn = open_db(db_path)
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO email_outbox (
                dedup_key, transaction_id, tipo_destinatario, destinatario_email,
                oggetto, corpo_testo, stato, tentativi, max_tentativi,
                prossimo_tentativo_il, creato_il
            ) VALUES ('tx-conc:buyer', 'tx-conc', 'buyer', 'ok@medulla.test', 'S', 'B', 'pending', 0, 5, ?, ?)
            """,
            (now_iso, now_iso),
        )
    conn.close()

    shared_mock = MockEmailProvider()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(process_outbox_worker_tick, db_path, worker_id="w1", provider=shared_mock)
        f2 = pool.submit(process_outbox_worker_tick, db_path, worker_id="w2", provider=shared_mock)
        r1, r2 = f1.result(), f2.result()

    assert r1["sent"] + r2["sent"] == 1
    assert len(shared_mock.sent) == 1
