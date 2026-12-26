"""Test automatici per M2 (RLS SQL), M3 (worker outbox con lease) e M4 (adattatori SMTP/Resend)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import smtplib
import time

import httpx
import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.email_adapters import (
    PermanentEmailError,
    ResendEmailProvider,
    SmtpEmailProvider,
    create_email_provider,
)
from formazione_api.account.email_outbox import MockEmailProvider, NoopEmailProvider, elenca_outbox_email
from formazione_api.account.email_outbox_worker import (
    EmailOutboxWorker,
    claim_outbox_batch,
    process_outbox_worker_tick,
)


def _insert_outbox_item(db_target: Path, dedup_key: str, *, next_try: str | None = None, locked_by: str | None = None, locked_until: str | None = None):
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = open_db(resolve_db_path(db_target))
    applica_migrazioni(conn)
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO email_outbox (
                dedup_key, transaction_id, tipo_destinatario, destinatario_email,
                oggetto, corpo_testo, stato, tentativi, max_tentativi,
                ultimo_errore, prossimo_tentativo_il, creato_il, inviato_il,
                locked_by, locked_until
            ) VALUES (?, 'tx_1', 'buyer', 'user@medulla.test', 'Oggetto', 'Corpo', 'pending', 0, 3,
                      NULL, ?, ?, NULL, ?, ?)
            """,
            (dedup_key, next_try or now_iso, now_iso, locked_by, locked_until),
        )
    conn.close()


# ---------------------------------------------------------------------------
# M2: Verifica strutturale SQL RLS e Storage policies
# ---------------------------------------------------------------------------


def test_m2_sql_rls_copre_tutte_le_tabelle_medulla_e_storage_privato():
    base = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    up_sql = (base / "005_rls_e_storage_policies.sql").read_text(encoding="utf-8")
    rb_sql = (base / "005_rollback.sql").read_text(encoding="utf-8")

    for tbl in (
        "medulla_utenti",
        "medulla_corsi_utente",
        "medulla_storage_oggetti",
        "medulla_quote_mensili",
        "medulla_transazioni_acquisto",
        "medulla_voucher",
        "medulla_voucher_eventi",
        "medulla_email_outbox",
        "medulla_generazione_lease",
        "medulla_audit_cambi_piano",
        "medulla_draft_jobs",
        "medulla_inviti",
        "medulla_ruoli_admin",
        "medulla_audit_admin",
        "medulla_eliminazioni_account_job",
    ):
        assert tbl in up_sql
        assert tbl in rb_sql

    assert "ENABLE ROW LEVEL SECURITY" in up_sql
    assert "FORCE ROW LEVEL SECURITY" in up_sql
    assert "REVOKE ALL ON TABLE" in up_sql
    assert "TO anon, authenticated" in up_sql
    assert "USING (false)" in up_sql
    assert "storage.buckets" in up_sql and "public = false" in up_sql
    assert "storage.objects" in up_sql


# ---------------------------------------------------------------------------
# M3: Worker email_outbox atomico con lease, concorrenza, crash recovery, stop
# ---------------------------------------------------------------------------


def test_m3_worker_concorrente_non_invia_due_volte_e_gestisce_errori_e_crash(tmp_path):
    now = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)
    _insert_outbox_item(tmp_path, "k_conc_1", next_try=now.isoformat())

    # 1. Due worker concorrenti: al massimo 1 preleva e invia!
    prov = MockEmailProvider()

    def _run(i: int):
        return process_outbox_worker_tick(tmp_path, worker_id=f"w-{i}", provider=prov, now_utc=now)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_run, range(2)))
    assert sum(r["sent"] for r in results) == 1
    assert len(prov.sent) == 1

    # 2. Errore permanente -> marcato 'failed' al primo tentativo (nessun retry sprecato)
    _insert_outbox_item(tmp_path, "k_perm", next_try=now.isoformat())

    class PermFailProvider:
        def send(self, *, to_email: str, subject: str, body_text: str) -> None:
            raise PermanentEmailError("Destinatario inesistente")

    res_perm = process_outbox_worker_tick(tmp_path, worker_id="w-perm", provider=PermFailProvider(), now_utc=now)
    assert res_perm["failed"] == 1
    row_perm = next(i for i in elenca_outbox_email(tmp_path) if i["dedup_key"] == "k_perm")
    assert row_perm["stato"] == "failed" and row_perm["tentativi"] == 1

    # 3. Ripresa dopo crash: riga con locked_until scaduto viene prelevata da un nuovo worker
    expired = (now - timedelta(seconds=10)).isoformat()
    _insert_outbox_item(tmp_path, "k_crash", next_try=now.isoformat(), locked_by="dead-worker", locked_until=expired)
    prov2 = MockEmailProvider()
    res_rec = process_outbox_worker_tick(tmp_path, worker_id="w-live", provider=prov2, now_utc=now)
    assert res_rec["sent"] == 1 and len(prov2.sent) == 1

    # 4. Spegnimento controllato di EmailOutboxWorker
    _insert_outbox_item(tmp_path, "k_bg", next_try=(datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat())
    prov3 = MockEmailProvider()
    worker = EmailOutboxWorker(tmp_path, provider=prov3, poll_interval=0.05)
    worker.start()
    time.sleep(0.2)
    worker.stop(timeout=2.0)
    assert len(prov3.sent) == 1


# ---------------------------------------------------------------------------
# M4: Adattatori email SMTP & Resend HTTP mockati + factory env
# ---------------------------------------------------------------------------


def test_m4_adattatori_smtp_resend_e_factory(monkeypatch):
    # Default sicuro: noop
    monkeypatch.delenv("EMAIL_PROVIDER", raising=False)
    assert isinstance(create_email_provider(), NoopEmailProvider)

    monkeypatch.setenv("EMAIL_PROVIDER", "mock")
    assert isinstance(create_email_provider(), MockEmailProvider)

    # SMTP mockato (successo + errore auth permanente)
    sent_msgs = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host, self.port, self.timeout = host, port, timeout
            self.started_tls = False
            self.logged_in = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            self.started_tls = True

        def login(self, u, p):
            if p == "bad":
                raise smtplib.SMTPAuthenticationError(535, b"auth failed")
            self.logged_in = True

        def send_message(self, msg):
            sent_msgs.append(msg)

    smtp_ok = SmtpEmailProvider(
        host="smtp.example.test",
        port=587,
        username="mailer",
        password="secret",
        from_email="noreply@medulla.test",
        smtp_factory=FakeSMTP,
    )
    smtp_ok.send(to_email="dest@medulla.test", subject="Test", body_text="Ciao")
    assert len(sent_msgs) == 1
    assert sent_msgs[0]["To"] == "dest@medulla.test"

    smtp_bad = SmtpEmailProvider(
        host="smtp.example.test",
        port=587,
        username="mailer",
        password="bad",
        from_email="noreply@medulla.test",
        smtp_factory=FakeSMTP,
    )
    with pytest.raises(PermanentEmailError):
        smtp_bad.send(to_email="dest@medulla.test", subject="Test", body_text="Ciao")

    # Resend HTTP mockato (200 ok, 422 permanente, 500 temporaneo)
    def make_client(status_code: int) -> httpx.Client:
        transport = httpx.MockTransport(lambda req: httpx.Response(status_code, json={"id": "re_1"}))
        return httpx.Client(transport=transport)

    ResendEmailProvider(api_key="re_test_key", from_email="noreply@medulla.test", http_client=make_client(200)).send(
        to_email="dest@medulla.test", subject="OK", body_text="Corpo"
    )
    with pytest.raises(PermanentEmailError):
        ResendEmailProvider(api_key="re_test_key", from_email="noreply@medulla.test", http_client=make_client(422)).send(
            to_email="dest@medulla.test", subject="Bad", body_text="Corpo"
        )
    with pytest.raises(RuntimeError):
        ResendEmailProvider(api_key="re_test_key", from_email="noreply@medulla.test", http_client=make_client(500)).send(
            to_email="dest@medulla.test", subject="Tmp", body_text="Corpo"
        )
