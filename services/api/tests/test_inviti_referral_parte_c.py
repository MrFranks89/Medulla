"""Test Parte C: migrazione 012/009, RLS, inviti WhatsApp/Email, aggancio signup e voucher."""
from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider, NoopEmailProvider
from formazione_api.account.inviti_repo import (
    DEFAULT_PUBLIC_APP_URL,
    InviteError,
    aggancia_invito_al_signup,
    costruisci_link_invito,
    costruisci_testo_invito,
    crea_e_invia_invito_email,
    prepara_invito_whatsapp,
    sanitizza_nome_invitante,
)
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.account.voucher_repo import genera_voucher_per_conversione_pro
from formazione_api.main import create_app


def _fake_provider(mode: str = "ok") -> MockEmailProvider:
    return MockEmailProvider(fail_always=(mode == "fail"))


def _seed_user(db_root: Path, user_id: str, email: str, nome: str | None, piano: str = "ultra") -> str:
    conn = open_db(resolve_db_path(db_root))
    try:
        applica_migrazioni(conn)
        u = get_or_create_utente(conn, user_id=user_id, email=email)
        with db_transaction(conn):
            if nome is not None:
                conn.execute("UPDATE utenti SET nome_visualizzato = ? WHERE user_id = ?", (nome, user_id))
            if piano != "base":
                conn.execute(
                    "UPDATE utenti SET piano = ? WHERE user_id = ?",
                    (piano, user_id),
                )
        return u.codice_referral
    finally:
        conn.close()


def test_migrazione_009_postgres_rls_e_rollback_failsafe() -> None:
    root = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
    up_sql = (root / "009_inviti_referral_e_rls.sql").read_text(encoding="utf-8")
    down_sql = (root / "009_rollback.sql").read_text(encoding="utf-8")
    rls_005 = (root / "005_rls_e_storage_policies.sql").read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS medulla_inviti" in up_sql
    assert "'invitee'" in up_sql
    assert "ENABLE ROW LEVEL SECURITY" in up_sql
    assert "FORCE ROW LEVEL SECURITY" in up_sql
    assert "REVOKE ALL ON TABLE public.medulla_inviti FROM anon, authenticated" in up_sql
    assert "deny_all_client_medulla_inviti" in up_sql
    assert "VALUES (12," in up_sql

    assert "medulla_inviti" in down_sql
    assert "RAISE EXCEPTION" in down_sql
    assert "DROP TABLE IF EXISTS public.medulla_inviti" in down_sql
    assert "'medulla_inviti'" in rls_005


def test_messaggio_verbatim_link_medulla_e_fallback_nome() -> None:
    assert sanitizza_nome_invitante("Marco") == "Marco"
    assert sanitizza_nome_invitante("marco@example.com") == "Un tuo amico"
    assert sanitizza_nome_invitante("   ") == "Un tuo amico"

    link = costruisci_link_invito("REF-ABC12345", "tok_test_999")
    assert link.startswith(DEFAULT_PUBLIC_APP_URL)
    assert "civis.app" not in link
    assert "ref=REF-ABC12345" in link
    assert "invite=tok_test_999" in link

    oggetto, corpo = costruisci_testo_invito("Marco", link)
    assert oggetto == "Marco ti invita a Medulla"
    assert corpo == (
        "Marco ti invita a iscriverti a Medulla. "
        "Ecco un voucher da 5 euro per te\n\n"
        f"{link}"
    )


def test_whatsapp_prepare_e_email_invito_outbox_e_rate_limit(tmp_path: Path) -> None:
    _seed_user(tmp_path, "u-inviter", "inviter@example.com", "Marco")
    wa = prepara_invito_whatsapp(
        tmp_path,
        invitante_user_id="u-inviter",
        nome_visualizzato="Marco",
    )
    assert wa["stato"] == "prepared"
    assert "civis.app" not in wa["link"]
    assert wa["messaggio"].startswith(
        "Marco ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n"
    )

    # Provider non configurato (Noop) -> 503 esplicito, mai falso 'sent'
    with pytest.raises(InviteError) as exc_noop:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id="u-inviter",
            invitante_email="inviter@example.com",
            nome_visualizzato="Marco",
            email_destinatario="amico@example.com",
            email_provider=NoopEmailProvider(),
        )
    assert exc_noop.value.status_code == 503
    assert exc_noop.value.code == "EMAIL_PROVIDER_NOT_CONFIGURED"

    # Provider in errore -> 502 esplicito, mai falso 'sent'
    with pytest.raises(InviteError) as exc_fail:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id="u-inviter",
            invitante_email="inviter@example.com",
            nome_visualizzato="Marco",
            email_destinatario="amico2@example.com",
            email_provider=_fake_provider(mode="fail"),
        )
    assert exc_fail.value.status_code == 502
    assert exc_fail.value.code == "EMAIL_DELIVERY_TEMPORARY_ERROR"

    # Provider reale/configurato -> invio riuscito + oggetto/corpo corretti
    ok_provider = _fake_provider(mode="ok")
    res_ok = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inviter",
        invitante_email="inviter@example.com",
        nome_visualizzato="Marco",
        email_destinatario="  Amico3@Example.com ",
        email_provider=ok_provider,
    )
    assert res_ok["email_stato"] == "sent"
    assert res_ok["duplicato"] is False
    # Verifica che il corpo inviato all'amico abbia il testo verbatim e link Medulla
    sent_amico3 = [m for m in ok_provider.sent if m["to"] == "amico3@example.com"]
    assert len(sent_amico3) == 1
    assert sent_amico3[0]["subject"] == "Marco ti invita a Medulla"
    assert sent_amico3[0]["body"].startswith(
        "Marco ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n"
    )
    assert "civis.app" not in sent_amico3[0]["body"]

    # Dedup stesso destinatario: non reinvia
    res_dup = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inviter",
        invitante_email="inviter@example.com",
        nome_visualizzato="Marco",
        email_destinatario="amico3@example.com",
        email_provider=ok_provider,
    )
    assert res_dup["duplicato"] is True
    assert len([m for m in ok_provider.sent if m["to"] == "amico3@example.com"]) == 1

    # Self-invite bloccato
    with pytest.raises(InviteError) as exc_self:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id="u-inviter",
            invitante_email="inviter@example.com",
            nome_visualizzato="Marco",
            email_destinatario="inviter@example.com",
            email_provider=ok_provider,
        )
    assert exc_self.value.code == "SELF_INVITE_NOT_ALLOWED"

    # Rate limit orario -> 429
    with pytest.raises(InviteError) as exc_rl:
        for idx in range(12):
            crea_e_invia_invito_email(
                tmp_path,
                invitante_user_id="u-inviter",
                invitante_email="inviter@example.com",
                nome_visualizzato="Marco",
                email_destinatario=f"rl{idx}@example.com",
                email_provider=ok_provider,
            )
    assert exc_rl.value.status_code == 429
    assert exc_rl.value.code == "INVITE_RATE_LIMITED"


def test_aggancio_automatico_signup_sicurezza_e_voucher_pro(tmp_path: Path) -> None:
    _seed_user(tmp_path, "u-ultra", "ultra@example.com", "Giulia", piano="ultra")
    ok_provider = _fake_provider(mode="ok")
    res = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-ultra",
        invitante_email="ultra@example.com",
        nome_visualizzato="Giulia",
        email_destinatario="nuovo@example.com",
        email_provider=ok_provider,
    )
    assert res["email_stato"] == "sent"
    sent_body = [m["body"] for m in ok_provider.sent if m["to"] == "nuovo@example.com"][0]
    token = sent_body.split("invite=")[1].strip()

    conn = open_db(resolve_db_path(tmp_path))
    try:
        # 1. Utente con email diversa non puo' consumare l'invito email altrui
        get_or_create_utente(conn, user_id="u-other", email="altro@example.com")
        with db_transaction(conn):
            wrong = aggancia_invito_al_signup(
                conn,
                user_id="u-other",
                email="altro@example.com",
                invite_token=token,
            )
        assert wrong is None

        # 2. L'invitato si registra con l'email verificata corrispondente:
        # get_or_create_utente aggancia automaticamente l'invito pendente
        get_or_create_utente(conn, user_id="u-invited", email="Nuovo@Example.com")

        row = conn.execute(
            "SELECT stato, invitato_user_id FROM inviti WHERE invito_id = ?",
            (res["invito_id"],),
        ).fetchone()
        assert row["stato"] == "registered"
        assert row["invitato_user_id"] == "u-invited"

        acc = conn.execute(
            "SELECT invitante_user_id FROM referral_accrediti WHERE invitato_user_id = ?",
            ("u-invited",),
        ).fetchone()
        assert acc is not None
        assert acc["invitante_user_id"] == "u-ultra"

        # 3. Secondo account non puo' riutilizzare lo stesso invito gia' consumato
        get_or_create_utente(conn, user_id="u-second", email="nuovo@example.com")
        with db_transaction(conn):
            again = aggancia_invito_al_signup(
                conn,
                user_id="u-second",
                email="nuovo@example.com",
                invite_token=token,
            )
        assert again is None

        # 4. Acquisto Pro dell'invitato emette 1 voucher da 500 centesimi per Ultra
        with db_transaction(conn):
            voucher = genera_voucher_per_conversione_pro(
                conn,
                invited_user_id="u-invited",
                pro_transaction_id="tx_test_invito_001",
            )
        assert voucher is not None
        assert voucher["proprietario_user_id"] == "u-ultra"
        assert voucher["valore_centesimi"] == 500

        # 5. Invito WhatsApp: aggancio via token al signup di un nuovo utente
        wa = prepara_invito_whatsapp(
            tmp_path,
            invitante_user_id="u-ultra",
            nome_visualizzato="Giulia",
        )
        wa_token = wa["invite_token"]
        get_or_create_utente(
            conn,
            user_id="u-wa",
            email="wa-friend@example.com",
            invite_token=wa_token,
        )
        tok_hash = hashlib.sha256(wa_token.encode("utf-8")).hexdigest()
        wa_row = conn.execute(
            "SELECT stato, invitato_user_id FROM inviti WHERE token_hash = ?",
            (tok_hash,),
        ).fetchone()
        assert wa_row["stato"] == "registered"
        assert wa_row["invitato_user_id"] == "u-wa"
    finally:
        conn.close()


def test_http_endpoints_inviti_whatsapp_ed_email(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    monkeypatch.setenv("FORMAZIONE_AUTH_REQUIRED", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-secret-key-32-chars-minimum!!")
    app = create_app(storage_dir=tmp_path)
    from formazione_api.account.auth import utente_corrente

    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        u = get_or_create_utente(conn, user_id="u-http-1", email="http1@example.com")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET nome_visualizzato = 'Elena' WHERE user_id = 'u-http-1'")
        u = get_or_create_utente(conn, user_id="u-http-1", email="http1@example.com")
    finally:
        conn.close()

    app.dependency_overrides[utente_corrente] = lambda: u
    client = TestClient(app)

    r_wa = client.post("/referral/invites/prepare", json={"canale": "whatsapp"})
    assert r_wa.status_code == 200
    body_wa = r_wa.json()
    assert body_wa["stato"] == "prepared"
    assert "Elena ti invita a iscriverti a Medulla." in body_wa["messaggio"]
    assert "civis.app" not in body_wa["link"]

    app.state.email_provider = NoopEmailProvider()
    r_noop = client.post("/referral/invites/email", json={"email": "dest@example.com"})
    assert r_noop.status_code == 503
    assert r_noop.json()["detail"]["code"] == "EMAIL_PROVIDER_NOT_CONFIGURED"

    fake_ok = _fake_provider(mode="ok")
    app.state.email_provider = fake_ok
    r_ok = client.post("/referral/invites/email", json={"email": "dest-ok@example.com"})
    assert r_ok.status_code == 200
    assert r_ok.json()["email_stato"] == "sent"
    assert any(m["to"] == "dest-ok@example.com" for m in fake_ok.sent)

    r_bad = client.post("/referral/invites/email", json={"email": "non-valida"})
    assert r_bad.status_code == 422
