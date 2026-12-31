"""Test backend D2: link invito con email precompilata, alias Gmail, HTML escaping e non duplicazione."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import db_transaction, inizializza_db, open_db, resolve_db_path
from formazione_api.account.email_adapters import ResendEmailProvider
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.email_templates import costruisci_html_invito_da_testo
from formazione_api.account.inviti_repo import (
    InviteError,
    aggancia_invito_al_signup,
    costruisci_link_invito,
    crea_e_invia_invito_email,
    prepara_invito_whatsapp,
)
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.main import create_app

_URL_RE = re.compile(r"https://[^\s<>\"']+")


def _estrai_query(testo: str) -> tuple[str, dict[str, list[str]]]:
    match = _URL_RE.search(testo)
    assert match is not None, f"Nessun link HTTPS trovato in: {testo}"
    url = match.group(0)
    return url, parse_qs(urlparse(url).query, keep_blank_values=True)


def test_d2_costruisci_link_invito_codifica_ref_invite_email_e_alias_plus():
    link_std = costruisci_link_invito("REF-AB234567", "tok_test_123", email_destinatario="  Marmoa.JVB@Gmail.com ")
    qs_std = parse_qs(urlparse(link_std).query)
    assert qs_std == {"ref": ["REF-AB234567"], "invite": ["tok_test_123"], "email": ["marmoa.jvb@gmail.com"]}

    # Alias con '+': deve essere percent-encoded come %2B e ricostruito come '+' (mai spazio)
    link_plus = costruisci_link_invito("REF-AB234567", "tok_plus_456", email_destinatario="mario.rossi+collaudo@gmail.com")
    assert "email=mario.rossi%2Bcollaudo%40gmail.com" in link_plus
    assert " " not in link_plus
    qs_plus = parse_qs(urlparse(link_plus).query)
    assert qs_plus["email"] == ["mario.rossi+collaudo@gmail.com"]

    # Canale senza email (es. WhatsApp): firma invariata e nessun parametro email
    link_wa = costruisci_link_invito("REF-AB234567", "tok_wa_789")
    qs_wa = parse_qs(urlparse(link_wa).query)
    assert qs_wa == {"ref": ["REF-AB234567"], "invite": ["tok_wa_789"]}


def test_d2_flussi_invito_email_includono_destinatario_e_html_escape(tmp_path, monkeypatch):
    db_path = resolve_db_path(tmp_path)
    inizializza_db(db_path)
    get_or_create_utente(db_path, "u-inv-1", "invitante@medulla.test")

    # 1) Flusso diretto crea_e_invia_invito_email con ResendEmailProvider (testo + HTML) e alias '+'
    captured_resend: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_resend.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"id": "re_d2_email_1"})

    resend = ResendEmailProvider(
        api_key="re_fake_d2",
        from_email="Medulla <noreply@francas.it>",
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    res1 = crea_e_invia_invito_email(
        tmp_path,
        invitante_user_id="u-inv-1",
        invitante_email="invitante@medulla.test",
        nome_visualizzato="Marco",
        email_destinatario="  Marmoa.JVB+Test@Gmail.com  ",
        email_provider=resend,
    )
    assert res1["email_stato"] == "sent"
    assert len(captured_resend) == 1
    payload = captured_resend[0]
    url_text, qs_text = _estrai_query(payload["text"])
    assert qs_text["email"] == ["marmoa.jvb+test@gmail.com"]
    assert "email=marmoa.jvb%2Btest%40gmail.com" in url_text
    assert "password" not in url_text.lower()
    # HTML: '&' escaped come '&amp;' e destinatario codificato nel link
    assert "&amp;email=marmoa.jvb%2Btest%40gmail.com" in payload["html"]
    assert f"Marco ti invita a iscriverti a Medulla.\n\n{url_text}" == payload["text"]

    # Verifica anche costruisci_html_invito_da_testo direttamente
    html_direct = costruisci_html_invito_da_testo("Marco ti invita a Medulla", payload["text"])
    assert html_direct is not None and "&amp;email=marmoa.jvb%2Btest%40gmail.com" in html_direct

    # 2) Flusso HTTP autenticato POST /referral/invites/email con destinatario normale + WhatsApp invariato
    import time
    import jwt

    secret = "segreto-jwt-d2-inviti-email-test-32ch!!"
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://d2-inv.supabase.co")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
    uid_http = "11111111-1111-4111-8111-111111111111"
    get_or_create_utente(db_path, uid_http, "invitante2@medulla.test")
    tok = jwt.encode(
        {
            "sub": uid_http,
            "email": "invitante2@medulla.test",
            "role": "authenticated",
            "aud": "authenticated",
            "iss": "https://d2-inv.supabase.co/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            "is_anonymous": False,
        },
        secret,
        algorithm="HS256",
    )
    app = create_app(tmp_path)
    mock_http = MockEmailProvider()
    app.state.email_provider = mock_http
    client = TestClient(app)
    r_email = client.post(
        "/referral/invites/email",
        json={"email": "marmoa.jvb@gmail.com"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r_email.status_code == 200, r_email.text
    assert len(mock_http.sent) == 1
    url_http, qs_http = _estrai_query(mock_http.sent[0]["body"])
    assert qs_http["email"] == ["marmoa.jvb@gmail.com"]
    assert "&amp;email=marmoa.jvb%40gmail.com" in mock_http.sent[0]["html"]
    assert "ref=" in url_http and "invite=" in url_http

    wa = prepara_invito_whatsapp(tmp_path, invitante_user_id="u-inv-1", nome_visualizzato="Marco")
    assert "email=" not in wa["link"]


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
