"""Test sul template HTML in stile sito Medulla/Francas per le email di invito (senza invii reali)."""
from __future__ import annotations

import json
import httpx

from formazione_api.account.db import inizializza_db, resolve_db_path
from formazione_api.account.email_adapters import ResendEmailProvider
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.email_templates import costruisci_html_invito_da_testo
from formazione_api.account.inviti_repo import crea_e_invia_invito_email
from formazione_api.account.repo_utenti import get_or_create_utente


def test_template_html_invito_stile_sito_medulla_e_escape_sicuro():
    link = "https://www.francas.it/provasito/formazione/medulla/app/?ref=REF-AB234567&invite=tok123"
    html_out = costruisci_html_invito_da_testo(
        "Marco <script> ti invita a Medulla",
        f"Marco <script> ti invita a iscriverti a Medulla.\n\n{link}",
    )
    assert html_out is not None
    # Branding e palette coerenti con il sito Medulla/Francas
    assert "Medulla" in html_out
    assert "Il sapere, un passo alla volta." in html_out
    assert "#01401A" in html_out
    assert "#E3EFE7" in html_out
    assert "#f3f7f8" in html_out
    assert "#000000" in html_out
    assert "Accetta l&#39;invito su Medulla" in html_out
    # Link preservato correttamente e nessun XSS
    assert "&lt;script&gt;" in html_out
    assert "<script>" not in html_out
    assert "ref=REF-AB234567&amp;invite=tok123" in html_out
    # Nessuna promessa di voucher o sconto all'invitato
    assert "voucher" not in html_out.lower()
    assert "sconto" not in html_out.lower()


def test_invio_invito_resend_include_text_e_html_stile_sito(tmp_path):
    db_path = resolve_db_path(tmp_path)
    inizializza_db(db_path)
    get_or_create_utente(db_path, "u-inv-html-1", "invitante@medulla.test")
    captured: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"id": "re_test_html_1"})

    http_client = httpx.Client(transport=httpx.MockTransport(_handler))
    provider = ResendEmailProvider(
        api_key="re_fake_key",
        from_email="Medulla <noreply@francas.it>",
        http_client=http_client,
    )
    res = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inv-html-1",
        invitante_email="invitante@medulla.test",
        nome_visualizzato="Marco",
        email_destinatario="amico@medulla.test",
        email_provider=provider,
    )
    assert res["email_stato"] == "sent"
    assert len(captured) == 1
    payload = captured[0]
    assert payload["to"] == ["amico@medulla.test"]
    assert payload["subject"] == "Marco ti invita a Medulla"
    assert "https://www.francas.it/provasito/formazione/medulla/app/?" in payload["text"]
    assert "html" in payload
    assert "#01401A" in payload["html"]
    assert "Il sapere, un passo alla volta." in payload["html"]
    assert "Accetta l&#39;invito su Medulla" in payload["html"]


def test_invio_invito_mock_provider_riceve_body_e_html(tmp_path):
    db_path = resolve_db_path(tmp_path)
    inizializza_db(db_path)
    get_or_create_utente(db_path, "u-inv-html-2", "invitante2@medulla.test")
    mock = MockEmailProvider()
    res = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inv-html-2",
        invitante_email="invitante2@medulla.test",
        nome_visualizzato="Giulia",
        email_destinatario="collega@medulla.test",
        email_provider=mock,
    )
    assert res["email_stato"] == "sent"
    assert len(mock.sent) == 1
    assert "Giulia ti invita" in mock.sent[0]["body"]
    assert "html" in mock.sent[0] and "#01401A" in mock.sent[0]["html"]
