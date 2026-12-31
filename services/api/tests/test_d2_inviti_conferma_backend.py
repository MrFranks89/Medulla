"""Test backend D2: auto-invito tramite alias Gmail bloccato e non duplicazione referral su ripresa."""
from __future__ import annotations

import pytest

from formazione_api.account.db import db_transaction, inizializza_db, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.inviti_repo import (
    InviteError,
    aggancia_invito_al_signup,
    crea_e_invia_invito_email,
)
from formazione_api.account.repo_utenti import get_or_create_utente


def test_d2_auto_invito_alias_gmail_bloccato(tmp_path):
    db_path = resolve_db_path(tmp_path)
    inizializza_db(db_path)
    get_or_create_utente(db_path, "u-gmail-1", "mario.rossi@gmail.com")

    with pytest.raises(InviteError) as exc:
        crea_e_invia_invito_email(
            tmp_path,
            invitante_user_id="u-gmail-1",
            invitante_email="mario.rossi@gmail.com",
            nome_visualizzato="Mario",
            email_destinatario="mario.rossi+test@gmail.com",
            email_provider=MockEmailProvider(),
        )
    assert exc.value.code == "SELF_INVITE_NOT_ALLOWED"


def test_d2_ripresa_registrazione_pendente_non_duplica_ne_consuma_due_volte_invito(tmp_path):
    db_path = resolve_db_path(tmp_path)
    inizializza_db(db_path)
    get_or_create_utente(db_path, "u-inv-ultra", "ultra@medulla.test")

    mock = MockEmailProvider()
    res = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inv-ultra",
        invitante_email="ultra@medulla.test",
        nome_visualizzato="Elena",
        email_destinatario="nuovo@medulla.test",
        email_provider=mock,
    )
    assert res["email_stato"] == "sent"

    # Primo accesso dopo conferma email -> crea utente e aggancia l'invito 1 sola volta
    u1 = get_or_create_utente(db_path, "u-invitato-1", "nuovo@medulla.test")
    assert u1.user_id == "u-invitato-1"

    # Secondo accesso / tentativo di ripresa dello stesso account -> nessuna duplicazione
    u2 = get_or_create_utente(db_path, "u-invitato-1", "nuovo@medulla.test")
    assert u2.user_id == "u-invitato-1"
    conn = open_db(db_path)
    try:
        with db_transaction(conn):
            second_hook = aggancia_invito_al_signup(conn, user_id="u-invitato-1", email="nuovo@medulla.test")
        assert second_hook is None
        cnt = conn.execute(
            "SELECT COUNT(*) AS n FROM referral_accrediti WHERE invitato_user_id = ?",
            ("u-invitato-1",),
        ).fetchone()["n"]
        assert cnt == 1
        inv = conn.execute("SELECT stato, invitato_user_id FROM inviti WHERE invito_id = ?", (res["invito_id"],)).fetchone()
        assert inv["stato"] == "registered" and inv["invitato_user_id"] == "u-invitato-1"
    finally:
        conn.close()
