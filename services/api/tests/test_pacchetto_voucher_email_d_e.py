"""Test Parte D (Voucher v2 Ultra->Pro 5 EUR, concorrenza, rimborso) e Parte E (Email acquisti idempotenti)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import db_transaction, open_db
from formazione_api.account.email_outbox import MockEmailProvider, processa_outbox_email
from formazione_api.account.pagamenti import firma_webhook
from formazione_api.account.voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_ULTRA_NEXT_MONTH,
    prossimo_periodo_mese,
)
from formazione_api.account.voucher_repo import VoucherError, riscatta_voucher_su_conn, storico_eventi_voucher
from formazione_api.main import create_app

SEGRETO = "segreto_jwt_voucher_email_molto_lungo!!"
WEBHOOK_SECRET = "whsec_test_medulla_mock_secret_12345"
SUPABASE_URL = "https://medulla-billing.supabase.co"
UID_ULTRA = "30000000-0000-4000-8000-000000000001"
UID_FRIEND = "30000000-0000-4000-8000-000000000002"
UID_OTHER = "30000000-0000-4000-8000-000000000003"
UID_INVITED = "30000000-0000-4000-8000-000000000004"
UID_ADMIN = "30000000-0000-4000-8000-000000000099"


def _jwt(uid: str, email: str) -> str:
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        SEGRETO,
        algorithm="HS256",
    )


def _post_webhook(client: TestClient, payload: dict, *, secret: str = WEBHOOK_SECRET, sig_override: str | None = None):
    raw = json.dumps(payload).encode("utf-8")
    sig = sig_override if sig_override is not None else f"sha256={firma_webhook(raw, secret)}"
    return client.post(
        "/billing/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )


def _collega_referral(dati, invitante_id: str, invitato_id: str, codice: str = "REF-ULTRA-01") -> None:
    conn = open_db(dati / "accounts.sqlite3")
    try:
        with db_transaction(conn):
            conn.execute(
                """
                INSERT OR IGNORE INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il)
                VALUES (?, ?, ?, ?)
                """,
                (invitato_id, invitante_id, codice, datetime.now(timezone.utc).isoformat()),
            )
    finally:
        conn.close()


@pytest.fixture
def env_billing(monkeypatch, tmp_path):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    monkeypatch.setenv("ADMIN_NOTIFICATION_EMAIL", "direzione@medulla.test")
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("PRO_PRICE_EUR_CENTS", "1000")
    monkeypatch.setenv("ULTRA_PRICE_EUR_CENTS", "2000")
    monkeypatch.setenv("SUPPORT_EMAIL", "supporto@medulla.test")

    app = create_app(str(dati))
    mock_email = MockEmailProvider()
    app.state.email_provider = mock_email
    client = TestClient(app)

    headers = {
        "ultra": {"Authorization": f"Bearer {_jwt(UID_ULTRA, 'ultra@medulla.test')}"},
        "friend": {"Authorization": f"Bearer {_jwt(UID_FRIEND, 'amico@medulla.test')}"},
        "other": {"Authorization": f"Bearer {_jwt(UID_OTHER, 'terzo@medulla.test')}"},
        "invited": {"Authorization": f"Bearer {_jwt(UID_INVITED, 'invitato@medulla.test')}"},
        "admin": {"Authorization": f"Bearer {_jwt(UID_ADMIN, 'admin@medulla.test')}"},
    }
    for h in headers.values():
        assert client.get("/me", headers=h).status_code == 200

    return client, app, dati, headers, mock_email


def test_acquisto_ultra_non_genera_voucher_e_invia_due_email_idempotenti(env_billing):
    client, _, dati, headers, mock_email = env_billing

    # Firma errata rifiutata (401)
    bad = _post_webhook(
        client,
        {"event_id": "ev_bad", "event_type": "payment.completed", "transaction_id": "tx_bad", "user_id": UID_ULTRA, "piano": "ultra"},
        sig_override="sha256=deadbeef",
    )
    assert bad.status_code == 401

    # Pagamento fallito o pendente: nessun voucher, nessuna email, piano invariato
    for st in ("payment.pending", "payment.failed", "payment.cancelled"):
        r = _post_webhook(
            client,
            {"event_id": f"ev_{st}", "event_type": st, "transaction_id": f"tx_{st}", "user_id": UID_ULTRA, "piano": "ultra"},
        )
        assert r.status_code == 200
        assert r.json()["voucher_generato"] is None
    assert len(mock_email.sent) == 0
    assert client.get("/vouchers/me", headers=headers["ultra"]).json()["vouchers"] == []
    assert client.get("/me", headers=headers["ultra"]).json()["piano_effettivo"] == "base"

    # Acquisto Ultra confermato -> 0 voucher (ADDENDUM 2026-12-24)
    payload = {
        "event_id": "ev_ultra_001",
        "event_type": "payment.completed",
        "transaction_id": "tx_ultra_001",
        "user_id": UID_ULTRA,
        "piano": "ultra",
    }
    r_ok = _post_webhook(client, payload)
    assert r_ok.status_code == 200, r_ok.text
    body = r_ok.json()
    assert body["idempotent"] is False
    assert body["transaction"]["importo_finale_centesimi"] == 2000
    assert body["voucher_generato"] is None

    assert client.get("/me", headers=headers["ultra"]).json()["piano_effettivo"] == "ultra"
    assert client.get("/vouchers/me", headers=headers["ultra"]).json()["vouchers"] == []

    # Verificate le 2 email (amministratore + acquirente) senza segreti e senza promessa voucher immediato
    assert len(mock_email.sent) == 2
    admin_mail = next(m for m in mock_email.sent if m["to"] == "direzione@medulla.test")
    buyer_mail = next(m for m in mock_email.sent if m["to"] == "ultra@medulla.test")
    assert "ULTRA" in admin_mail["body"] and "tx_ultra_001" in admin_mail["body"] and "20.00 EUR" in admin_mail["body"]
    assert "Grazie" in buyer_mail["body"] and "supporto@medulla.test" in buyer_mail["body"]
    assert "voucher" not in buyer_mail["body"].lower()
    assert "50%" not in buyer_mail["body"]
    assert WEBHOOK_SECRET not in admin_mail["body"] and WEBHOOK_SECRET not in buyer_mail["body"]

    # Webhook duplicato: 0 duplicati
    r_dup1 = _post_webhook(client, payload)
    assert r_dup1.status_code == 200 and r_dup1.json()["idempotent"] is True
    r_dup2 = _post_webhook(client, {**payload, "event_id": "ev_ultra_001_retry"})
    assert r_dup2.status_code == 200 and r_dup2.json()["idempotent"] is True
    assert len(mock_email.sent) == 2


def test_voucher_conversione_pro_uso_ultra_5_eur_e_concorrenza(env_billing):
    client, _, dati, headers, _ = env_billing
    # 1. Utente attiva Ultra + invita UID_INVITED
    assert _post_webhook(
        client,
        {"event_id": "ev_u1", "event_type": "payment.completed", "transaction_id": "tx_u1", "user_id": UID_ULTRA, "piano": "ultra"},
    ).status_code == 200
    _collega_referral(dati, UID_ULTRA, UID_INVITED)
    # 2. Invitato attiva primo Pro -> 1 voucher da 5,00 EUR all'invitante Ultra
    r_conv = _post_webhook(
        client,
        {"event_id": "ev_p1", "event_type": "payment.completed", "transaction_id": "tx_p1", "user_id": UID_INVITED, "piano": "pro"},
    )
    assert r_conv.status_code == 200
    v = r_conv.json()["voucher_generato"]
    assert v is not None and v["valore_centesimi"] == 500 and v["sconto_percentuale"] == 0
    codice = v["codice"]
    next_period = prossimo_periodo_mese()

    # Anteprima uso proprio Ultra sul prossimo rinnovo: 20.00 - 5.00 = 15.00 EUR
    prev = client.post(
        "/vouchers/preview-discount",
        json={"codice": codice, "piano": "ultra", "modalita_uso": MODE_ULTRA_NEXT_MONTH, "target_billing_period": next_period},
        headers=headers["ultra"],
    )
    assert prev.status_code == 200
    assert prev.json()["sconto_centesimi"] == 500
    assert prev.json()["importo_finale_centesimi"] == 1500

    # Trasferimento ad amico Pro + riscatto concorrente sulla fee di entrata (5,00 EUR fissi, mai 50%)
    r_tr = client.post(
        f"/vouchers/{v['voucher_id']}/transfer",
        json={"beneficiario_email": "amico@medulla.test"},
        headers=headers["ultra"],
    )
    assert r_tr.status_code == 200

    db_path = dati / "accounts.sqlite3"

    def _tenta(i: int) -> bool:
        conn = open_db(db_path)
        try:
            with db_transaction(conn):
                riscatta_voucher_su_conn(
                    conn,
                    codice=codice,
                    user_id=UID_FRIEND,
                    piano_acquisto="pro",
                    payment_discount_id=f"tx_conc_{i}",
                    modalita_richiesta=MODE_PRO_FIRST_ACTIVATION,
                )
            return True
        except VoucherError:
            return False
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        esiti = list(pool.map(_tenta, range(2)))
    assert esiti.count(True) == 1
    assert esiti.count(False) == 1


def test_email_outbox_retry_controllato_e_acquisto_non_duplicato(env_billing):
    client, app, dati, headers, _ = env_billing
    failing = MockEmailProvider(fail_always=True)
    app.state.email_provider = failing

    r = _post_webhook(
        client,
        {"event_id": "ev_mail_err", "event_type": "payment.completed", "transaction_id": "tx_mail_err", "user_id": UID_FRIEND, "piano": "pro"},
    )
    assert r.status_code == 200
    assert client.get("/me", headers=headers["friend"]).json()["piano_effettivo"] == "pro"
    assert r.json()["email_outbox"]["retry_wait"] == 2

    assert client.get("/admin/email-outbox", headers=headers["friend"]).status_code == 403
    outbox = client.get("/admin/email-outbox", headers=headers["admin"]).json()["items"]
    assert len(outbox) == 2
    assert all(item["stato"] == "retry_wait" for item in outbox)

    t_future = datetime.now(timezone.utc) + timedelta(hours=10)
    for step in range(4):
        processa_outbox_email(dati, provider=failing, now_utc=t_future + timedelta(hours=step * 2))
    outbox_fin = client.get("/admin/email-outbox", headers=headers["admin"]).json()["items"]
    assert all(item["stato"] == "failed" and item["tentativi"] == 5 for item in outbox_fin)
