"""Test obbligatori Rettifica Finale 2026-12-28 (Rettifica A: migrazione 013; Rettifica B: retry inviti dopo noop)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import time
import uuid

import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, inizializza_db, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider, NoopEmailProvider, _inserisci_outbox_idempotente
from formazione_api.account.email_outbox_worker import process_outbox_worker_tick
from formazione_api.account.inviti_repo import InviteError, crea_e_invia_invito_email
from formazione_api.account.repo_utenti import get_or_create_utente


def _seed_user(tmp_path: Path, uid: str, email: str, nome: str = "Utente") -> None:
    inizializza_db(resolve_db_path(tmp_path))
    get_or_create_utente(resolve_db_path(tmp_path), uid, email, nome)


# =====================================================================
# RETTIFICA A — Migrazione PostgreSQL 013: medulla_schema_version & idempotenza
# =====================================================================


def test_rettifica_a_migrazione_013_usa_medulla_schema_version_e_non_ripete_backfill(tmp_path: Path):
    mig_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    sql_up = (mig_dir / "013_email_outbox_auto_dispatch.sql").read_text(encoding="utf-8")
    sql_rb = (mig_dir / "013_rollback.sql").read_text(encoding="utf-8")

    # 1. Verifica statica anti-regressione su tabella e colonne registro
    for text in (sql_up, sql_rb):
        assert "medulla_schema_migrations" not in text
        assert "applied_at" not in text
        assert re.search(r"\bname\b", text) is None

    assert "INSERT INTO medulla_schema_version (version, nome, applicato_il)" in sql_up
    assert "VALUES (16, '016_email_outbox_auto_dispatch', NOW())" in sql_up
    assert "IF NOT EXISTS (SELECT 1 FROM medulla_schema_version WHERE version = 16)" in sql_up
    assert "DELETE FROM medulla_schema_version WHERE version = 16" in sql_rb
    assert "RAISE EXCEPTION" in sql_rb

    # 2. Simulazione prima applicazione + nuova riga eleggibile + seconda esecuzione -> backfill NON ripetuto
    db_path = tmp_path / "mig013_idempotent.sqlite3"
    inizializza_db(db_path)

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = open_db(db_path)
    try:
        with db_transaction(conn):
            _inserisci_outbox_idempotente(
                conn,
                dedup_key="storico-pre-16",
                transaction_id="tx-hist",
                tipo_destinatario="invitee",
                destinatario_email="storico@example.com",
                oggetto="Storico",
                corpo_testo="Testo",
                now_iso=now_iso,
                auto_dispatch=0,
            )
            _inserisci_outbox_idempotente(
                conn,
                dedup_key="nuovo-post-16",
                transaction_id="tx-new",
                tipo_destinatario="invitee",
                destinatario_email="nuovo@example.com",
                oggetto="Nuovo",
                corpo_testo="Testo",
                now_iso=now_iso,
                auto_dispatch=1,
            )

        # Riesecuzione di applica_migrazioni dopo che v16 è già registrata in schema_version
        applica_migrazioni(conn)
        rows = {
            r["dedup_key"]: int(r["auto_dispatch"])
            for r in conn.execute("SELECT dedup_key, auto_dispatch FROM email_outbox").fetchall()
        }
        ver_row = conn.execute("SELECT version, nome FROM schema_version WHERE version = 16").fetchone()
    finally:
        conn.close()

    assert ver_row is not None and ver_row["nome"] == "016_email_outbox_auto_dispatch"
    assert rows["storico-pre-16"] == 0
    assert rows["nuovo-post-16"] == 1


# =====================================================================
# RETTIFICA B — Retry esplicito invito dopo noop, concorrenza, scadenza e ownership
# =====================================================================


def test_rettifica_b_retry_esplicito_dopo_noop_idempotenza_e_isolamento_storici(tmp_path: Path):
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    _seed_user(tmp_path, uid_a, "alice@medulla.test", "Alice")
    _seed_user(tmp_path, uid_b, "bob@medulla.test", "Bob")

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    # Inserisce una seconda riga storica non correlata (auto_dispatch = 0)
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        _inserisci_outbox_idempotente(
            conn,
            dedup_key="altro-storico-noop",
            transaction_id="inv-altro",
            tipo_destinatario="invitee",
            destinatario_email="altro.storico@example.com",
            oggetto="Vecchio",
            corpo_testo="Vecchio testo",
            now_iso=now_iso,
            auto_dispatch=0,
        )
    conn.close()

    # 1. Tentativo con NoopEmailProvider -> 503, auto_dispatch = 0, nessun invio
    with pytest.raises(InviteError) as err_noop:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid_a,
            invitante_email="alice@medulla.test",
            nome_visualizzato="Alice",
            email_destinatario="amico@example.com",
            email_provider=NoopEmailProvider(),
            now_utc=now_dt,
        )
    assert err_noop.value.status_code == 503
    assert err_noop.value.code == "EMAIL_PROVIDER_NOT_CONFIGURED"

    conn = open_db(resolve_db_path(tmp_path))
    row_after_noop = conn.execute(
        "SELECT dedup_key, stato, auto_dispatch FROM email_outbox WHERE destinatario_email = 'amico@example.com'"
    ).fetchone()
    conn.close()
    assert row_after_noop is not None
    assert row_after_noop["stato"] == "pending"
    assert int(row_after_noop["auto_dispatch"]) == 0
    dedup_alice = str(row_after_noop["dedup_key"])

    # 2. Tick periodico del worker con provider reale finto -> 0 invii per tutte le righe protette!
    prov_tick = MockEmailProvider()
    rep = process_outbox_worker_tick(tmp_path, provider=prov_tick, now_utc=now_dt)
    assert rep["sent"] == 0
    assert prov_tick.sent == []

    # 3. Altro utente (Bob) invita la stessa email -> NON riattiva la riga auto_dispatch=0 di Alice!
    prov_bob = MockEmailProvider()
    res_bob = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id=uid_b,
        invitante_email="bob@medulla.test",
        nome_visualizzato="Bob",
        email_destinatario="amico@example.com",
        email_provider=prov_bob,
        now_utc=now_dt,
    )
    assert res_bob["email_stato"] == "sent"
    assert len(prov_bob.sent) == 1
    conn = open_db(resolve_db_path(tmp_path))
    alice_still_blocked = conn.execute(
        "SELECT stato, auto_dispatch FROM email_outbox WHERE dedup_key = ?",
        (dedup_alice,),
    ).fetchone()
    conn.close()
    assert alice_still_blocked["stato"] == "pending"
    assert int(alice_still_blocked["auto_dispatch"]) == 0

    # 4. Alice ripete esplicitamente lo stesso invito con provider ora configurato -> ESATTAMENTE 1 invio!
    prov_ok = MockEmailProvider()
    res_retry = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id=uid_a,
        invitante_email="alice@medulla.test",
        nome_visualizzato="Alice",
        email_destinatario="amico@example.com",
        email_provider=prov_ok,
        now_utc=now_dt,
    )
    assert res_retry["email_stato"] == "sent"
    assert [m["to"] for m in prov_ok.sent] == ["amico@example.com"]

    # L'altra riga storica NON deve essere stata toccata né spedita
    conn = open_db(resolve_db_path(tmp_path))
    other_hist = conn.execute(
        "SELECT stato, auto_dispatch FROM email_outbox WHERE dedup_key = 'altro-storico-noop'"
    ).fetchone()
    conn.close()
    assert other_hist["stato"] == "pending"
    assert int(other_hist["auto_dispatch"]) == 0

    # 5. Ripetizione dopo 'sent' -> 0 nuovi invii e risposta idempotente duplicato=True
    prov_dup = MockEmailProvider()
    res_dup = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id=uid_a,
        invitante_email="alice@medulla.test",
        nome_visualizzato="Alice",
        email_destinatario="amico@example.com",
        email_provider=prov_dup,
        now_utc=now_dt,
    )
    assert res_dup["duplicato"] is True
    assert res_dup["email_stato"] == "sent"
    assert prov_dup.sent == []


def test_rettifica_b_concorrenza_retry_errore_temporaneo_e_invito_scaduto(tmp_path: Path):
    uid = str(uuid.uuid4())
    _seed_user(tmp_path, uid, "owner@medulla.test", "Owner")
    now_dt = datetime.now(timezone.utc)

    # 1. Invito creato con noop -> due retry espliciti concorrenti producono ESATTAMENTE 1 email
    with pytest.raises(InviteError):
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="owner@medulla.test",
            nome_visualizzato="Owner",
            email_destinatario="conc@example.com",
            email_provider=NoopEmailProvider(),
            now_utc=now_dt,
        )

    class SlowMockProvider(MockEmailProvider):
        def send(self, *, to_email: str, subject: str, body_text: str) -> None:
            time.sleep(0.05)
            super().send(to_email=to_email, subject=subject, body_text=body_text)

    prov_conc = SlowMockProvider()

    def _call_retry():
        try:
            return crea_e_invia_invito_email(
                tmp_path,
                invitante_user_id=uid,
                invitante_email="owner@medulla.test",
                nome_visualizzato="Owner",
                email_destinatario="conc@example.com",
                email_provider=prov_conc,
                now_utc=now_dt,
            )
        except InviteError as exc:
            return {"error": exc.code}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_call_retry)
        f2 = pool.submit(_call_retry)
        f1.result()
        f2.result()
    assert len(prov_conc.sent) == 1

    # 2. Retry dopo noop che incontra errore temporaneo -> retry_wait con auto_dispatch=1 -> worker completa 1 volta
    with pytest.raises(InviteError):
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="owner@medulla.test",
            nome_visualizzato="Owner",
            email_destinatario="temp.after.noop@example.com",
            email_provider=NoopEmailProvider(),
            now_utc=now_dt,
        )
    prov_flaky = MockEmailProvider(fail_times=1)
    with pytest.raises(InviteError) as err_tmp:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="owner@medulla.test",
            nome_visualizzato="Owner",
            email_destinatario="temp.after.noop@example.com",
            email_provider=prov_flaky,
            now_utc=now_dt,
        )
    assert err_tmp.value.code == "EMAIL_DELIVERY_TEMPORARY_ERROR"
    rep = process_outbox_worker_tick(tmp_path, provider=prov_flaky, now_utc=now_dt + timedelta(minutes=5))
    assert rep["sent"] == 1
    assert [m["to"] for m in prov_flaky.sent] == ["temp.after.noop@example.com"]

    # 3. Invito scaduto: la vecchia riga outbox auto_dispatch=0 NON viene mai riattivata
    with pytest.raises(InviteError):
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id=uid,
            invitante_email="owner@medulla.test",
            nome_visualizzato="Owner",
            email_destinatario="scaduto@example.com",
            email_provider=NoopEmailProvider(),
            now_utc=now_dt,
        )
    conn = open_db(resolve_db_path(tmp_path))
    old_row = conn.execute(
        "SELECT dedup_key FROM email_outbox WHERE destinatario_email = 'scaduto@example.com'"
    ).fetchone()
    old_dedup = str(old_row["dedup_key"])
    with db_transaction(conn):
        conn.execute(
            "UPDATE inviti SET scade_il = ? WHERE email_dedup_key = ?",
            ((now_dt - timedelta(days=1)).isoformat(), old_dedup),
        )
    conn.close()

    # Tick periodico non spedisce la riga scaduta protetta
    prov_exp = MockEmailProvider()
    process_outbox_worker_tick(tmp_path, provider=prov_exp, now_utc=now_dt)
    assert prov_exp.sent == []
    conn = open_db(resolve_db_path(tmp_path))
    old_after = conn.execute(
        "SELECT stato, auto_dispatch FROM email_outbox WHERE dedup_key = ?",
        (old_dedup,),
    ).fetchone()
    conn.close()
    assert old_after["stato"] == "pending"
    assert int(old_after["auto_dispatch"]) == 0
