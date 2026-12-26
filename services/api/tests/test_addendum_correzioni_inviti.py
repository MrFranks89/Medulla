"""Test Addendum Correttivo Inviti (2026-12-26): punti 1, 2, 3, 4, 7."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.db_mysql import translate_sql_for_mysql
from formazione_api.account.db_postgres import translate_sql_for_postgres
from formazione_api.account.email_outbox import MockEmailProvider, _inserisci_outbox_idempotente
from formazione_api.account.inviti_repo import (
    DEFAULT_PUBLIC_APP_URL,
    crea_e_invia_invito_email,
    get_public_app_url,
    prepara_invito_whatsapp,
)
from formazione_api.account.migrazioni_012 import MYSQL_MIGRAZIONE_012, POSTGRES_MIGRAZIONE_012
from formazione_api.account.repo_utenti import elimina_utente_completo, get_or_create_utente
from formazione_api.main import create_app


def test_punto1_blocca_url_arbitrari_in_whatsapp_ed_email(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    monkeypatch.setenv("FORMAZIONE_AUTH_REQUIRED", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-secret-key-32-chars-minimum!!")
    monkeypatch.delenv("APP_PUBLIC_URL", raising=False)

    # Allowlist server-side: rifiuta http://, domini esterni, query/userinfo
    assert get_public_app_url("https://dominio-esterno.invalid/percorso") == DEFAULT_PUBLIC_APP_URL
    assert get_public_app_url("http://www.francas.it/provasito/formazione/medulla/app/") == DEFAULT_PUBLIC_APP_URL
    assert get_public_app_url("https://www.francas.it/provasito/formazione/medulla/app") == DEFAULT_PUBLIC_APP_URL

    app = create_app(storage_dir=tmp_path)
    from formazione_api.account.auth import utente_corrente

    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        get_or_create_utente(conn, user_id="u-url-1", email="url1@example.com")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET nome_visualizzato = 'Luca' WHERE user_id = 'u-url-1'")
        u = get_or_create_utente(conn, user_id="u-url-1", email="url1@example.com")
    finally:
        conn.close()

    app.dependency_overrides[utente_corrente] = lambda: u
    fake_email = MockEmailProvider()
    app.state.email_provider = fake_email
    client = TestClient(app)

    evil_url = "https://dominio-esterno.invalid/percorso"
    r_wa = client.post(
        "/referral/invites/prepare",
        json={"canale": "whatsapp", "app_url": evil_url},
    )
    assert r_wa.status_code == 200
    body_wa = r_wa.json()
    assert body_wa["link"].startswith(DEFAULT_PUBLIC_APP_URL)
    assert "dominio-esterno.invalid" not in body_wa["link"]
    assert "dominio-esterno.invalid" not in body_wa["messaggio"]

    r_em = client.post(
        "/referral/invites/email",
        json={"email": "vittima@example.com", "app_url": evil_url},
    )
    assert r_em.status_code == 200
    assert r_em.json()["email_stato"] == "sent"
    assert len(fake_email.sent) == 1
    assert DEFAULT_PUBLIC_APP_URL in fake_email.sent[0]["body"]
    assert "dominio-esterno.invalid" not in fake_email.sent[0]["body"]

    # Verifica anche outbox DB: nessun dominio arbitrario salvato
    conn_chk = open_db(resolve_db_path(tmp_path))
    try:
        row = conn_chk.execute(
            "SELECT corpo_testo FROM email_outbox WHERE tipo_destinatario = 'invitee'"
        ).fetchone()
        assert row is not None
        assert DEFAULT_PUBLIC_APP_URL in row["corpo_testo"]
        assert "dominio-esterno.invalid" not in row["corpo_testo"]
    finally:
        conn_chk.close()


def test_punto2_runtime_postgres_012_allineata_a_009_rls_e_policy() -> None:
    pg_sql = "\n".join(POSTGRES_MIGRAZIONE_012)
    idx_enable = pg_sql.find("ALTER TABLE public.medulla_inviti ENABLE ROW LEVEL SECURITY")
    idx_force = pg_sql.find("ALTER TABLE public.medulla_inviti FORCE ROW LEVEL SECURITY")
    idx_revoke = pg_sql.find("REVOKE ALL ON TABLE public.medulla_inviti FROM anon, authenticated")
    idx_drop = pg_sql.find("DROP POLICY IF EXISTS deny_all_client_medulla_inviti ON public.medulla_inviti")
    idx_create = pg_sql.find("CREATE POLICY deny_all_client_medulla_inviti")

    assert min(idx_enable, idx_force, idx_revoke, idx_drop, idx_create) >= 0
    assert idx_enable < idx_force < idx_revoke < idx_drop < idx_create
    assert "AS RESTRICTIVE" in pg_sql
    assert "USING (false)" in pg_sql
    assert "WITH CHECK (false)" in pg_sql


def test_punto3_elimina_utente_rimuove_inviti_e_outbox_invitee_preservando_commerciali(
    tmp_path: Path,
) -> None:
    db_path = resolve_db_path(tmp_path)
    conn = open_db(db_path)
    try:
        applica_migrazioni(conn)
        get_or_create_utente(conn, user_id="u-del-inviter", email="inviter@example.com")
        get_or_create_utente(conn, user_id="u-other", email="other@example.com")
    finally:
        conn.close()

    provider = MockEmailProvider()
    crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-del-inviter",
        invitante_email="inviter@example.com",
        nome_visualizzato="Inviter",
        email_destinatario="amico@example.com",
        email_provider=provider,
    )
    prepara_invito_whatsapp(
        tmp_path,
        invitante_user_id="u-del-inviter",
        nome_visualizzato="Inviter",
    )
    # Invito di un altro utente verso u-del-inviter (dove u-del-inviter e' invitato)
    crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-other",
        invitante_email="other@example.com",
        nome_visualizzato="Other",
        email_destinatario="inviter@example.com",
        email_provider=provider,
    )

    conn2 = open_db(db_path)
    try:
        with db_transaction(conn2):
            conn2.execute(
                "UPDATE inviti SET invitato_user_id = 'u-del-inviter', stato = 'registered' "
                "WHERE invitante_user_id = 'u-other'"
            )
            # Email commerciale non correlata (buyer) deve restare intatta
            _inserisci_outbox_idempotente(
                conn2,
                dedup_key="buyer:tx_comm_1",
                transaction_id="tx_comm_1",
                tipo_destinatario="buyer",
                destinatario_email="buyer@example.com",
                oggetto="Ricevuta Pro",
                corpo_testo="Grazie per l'acquisto.",
                now_iso="2026-12-26T10:00:00+00:00",
            )
    finally:
        conn2.close()

    # Prima cancellazione: rimuove inviti e outbox invitee correlati, mantiene email commerciale
    elimina_utente_completo(db_path, "u-del-inviter")

    # Seconda cancellazione: idempotente senza errori
    elimina_utente_completo(db_path, "u-del-inviter")

    conn3 = open_db(db_path)
    try:
        left_inv = conn3.execute(
            "SELECT COUNT(*) AS c FROM inviti WHERE invitante_user_id = ? OR invitato_user_id = ?",
            ("u-del-inviter", "u-del-inviter"),
        ).fetchone()["c"]
        assert left_inv == 0

        left_invitee_outbox = conn3.execute(
            "SELECT COUNT(*) AS c FROM email_outbox WHERE tipo_destinatario = 'invitee'"
        ).fetchone()["c"]
        assert left_invitee_outbox == 0

        buyer_outbox = conn3.execute(
            "SELECT COUNT(*) AS c FROM email_outbox WHERE dedup_key = 'buyer:tx_comm_1'"
        ).fetchone()["c"]
        assert buyer_outbox == 1
    finally:
        conn3.close()

    # Verifica traduzione SQL delete inviti/outbox per PostgreSQL e MySQL
    q_inv = "DELETE FROM inviti WHERE invitante_user_id = ? OR invitato_user_id = ?"
    q_out = "DELETE FROM email_outbox WHERE tipo_destinatario = 'invitee' AND (transaction_id = ? OR dedup_key = ?)"
    assert "DELETE FROM medulla_inviti" in translate_sql_for_postgres(q_inv)
    assert "DELETE FROM medulla_inviti" in translate_sql_for_mysql(q_inv)
    assert "DELETE FROM medulla_email_outbox" in translate_sql_for_postgres(q_out)
    assert "DELETE FROM medulla_email_outbox" in translate_sql_for_mysql(q_out)


def test_punto7_mysql_migrazione_012_vincolo_unico_pending() -> None:
    mysql_sql = "\n".join(MYSQL_MIGRAZIONE_012)
    assert "pending_email_key" in mysql_sql
    assert "GENERATED ALWAYS AS" in mysql_sql
    assert "UNIQUE KEY uq_medulla_inviti_owner_email_pending (invitante_user_id, pending_email_key)" in mysql_sql
