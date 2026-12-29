"""Prove TDD per il punto 1.3 (Rapporto Claude 29/12/2026):
il messaggio di invito (email e WhatsApp) non deve promettere voucher, sconti o importi all'invitato.
"""
from __future__ import annotations

import re
from pathlib import Path

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.inviti_repo import (
    costruisci_link_invito,
    costruisci_testo_invito,
    crea_e_invia_invito_email,
    prepara_invito_whatsapp,
)
from formazione_api.account.repo_utenti import get_or_create_utente

_FORBIDDEN_REWARD_RE = re.compile(
    r"\b(voucher|euro|eur|scont[oi]|omaggi[oi]|gratis|gratuit[oi])\b|€|\b5\b",
    re.IGNORECASE,
)


def _assert_no_reward_promise(text: str) -> None:
    without_url = re.sub(r"https?://\S+", "", text)
    assert _FORBIDDEN_REWARD_RE.search(without_url) is None, (
        f"Il testo dell'invito non deve menzionare voucher, sconti o importi: {without_url!r}"
    )


def _seed_user(tmp_path: Path, user_id: str, email: str, nome: str) -> None:
    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        get_or_create_utente(conn, user_id=user_id, email=email)
        with db_transaction(conn):
            conn.execute(
                "UPDATE utenti SET nome_visualizzato = ?, piano = 'ultra' WHERE user_id = ?",
                (nome, user_id),
            )
    finally:
        conn.close()


def test_1_3_costruisci_testo_invito_conforme_e_senza_promessa_voucher() -> None:
    link = costruisci_link_invito("REF-ABC12345", "tok_clean_001")
    oggetto, corpo = costruisci_testo_invito("Marco", link)

    assert oggetto == "Marco ti invita a Medulla"
    assert corpo == f"Marco ti invita a iscriverti a Medulla.\n\n{link}"
    _assert_no_reward_promise(oggetto)
    _assert_no_reward_promise(corpo)


def test_1_3_whatsapp_ed_email_invito_non_promettono_voucher_o_importi(tmp_path: Path) -> None:
    _seed_user(tmp_path, "u-13", "marco@medulla.test", "Marco")

    wa = prepara_invito_whatsapp(tmp_path, invitante_user_id="u-13", nome_visualizzato="Marco")
    assert wa["messaggio"] == f"Marco ti invita a iscriverti a Medulla.\n\n{wa['link']}"
    _assert_no_reward_promise(wa["messaggio"])

    provider = MockEmailProvider()
    res = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-13",
        invitante_email="marco@medulla.test",
        nome_visualizzato="Marco",
        email_destinatario="invitato@medulla.test",
        email_provider=provider,
    )
    assert res["email_stato"] == "sent"
    sent = [m for m in provider.sent if m["to"] == "invitato@medulla.test"]
    assert len(sent) == 1
    assert sent[0]["subject"] == "Marco ti invita a Medulla"
    assert sent[0]["body"].startswith("Marco ti invita a iscriverti a Medulla.\n\n")
    _assert_no_reward_promise(sent[0]["subject"])
    _assert_no_reward_promise(sent[0]["body"])
