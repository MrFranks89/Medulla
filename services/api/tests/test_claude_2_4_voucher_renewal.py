"""Prove TDD per il punto 2.4 (Rapporto Claude 29/12/2026):
rinnovo pagato con voucher nel mese prenotato (Ultra e Pro), voucher scaduto fra
prenotazione e addebito (pagamento comunque registrato + anomalia visibile all'admin),
regola mese futuro mantenuta alla prenotazione, idempotenza, titolarità e riscatto unico.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import time
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.pagamenti import elabora_evento_webhook, firma_webhook
from formazione_api.account.repo_utenti import get_or_create_utente
from formazione_api.account.voucher_regole import (
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    VoucherError,
)
from formazione_api.account.voucher_repo import (
    genera_voucher_per_conversione_pro,
    prenota_voucher_rinnovo,
    trasferisci_voucher,
)
from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-2-4.supabase.co"
JWT_SECRET = "segreto_jwt_claude_2_4_voucher_2026!!"
WEBHOOK_SECRET = "whsec_claude_2_4_test!!"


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
        JWT_SECRET,
        algorithm="HS256",
    )


def _seed_ultra_with_voucher(tmp_path, *, now_dec: datetime) -> tuple[str, str, dict]:
    conn = open_db(resolve_db_path(tmp_path))
    try:
        applica_migrazioni(conn)
        u_ultra = get_or_create_utente(conn, user_id="u-ultra-24", email="ultra24@medulla.test")
        u_inv = get_or_create_utente(conn, user_id="u-inv-24", email="inv24@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (u_ultra.user_id,))
            conn.execute(
                """
                INSERT INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il)
                VALUES (?, ?, ?, ?)
                """,
                (u_inv.user_id, u_ultra.user_id, u_ultra.codice_referral or "REF-ULTRA24", now_dec.isoformat()),
            )
            v = genera_voucher_per_conversione_pro(
                conn,
                invited_user_id=u_inv.user_id,
                pro_transaction_id=f"tx-origin-{uuid.uuid4().hex[:8]}",
                now_utc=now_dec,
            )
        assert v is not None
        return u_ultra.user_id, u_inv.user_id, v
    finally:
        conn.close()


def test_2_4_rinnovo_ultra_nel_mese_prenotato_e_prenotazione_mese_corrente_bloccata(tmp_path):
    now_dec = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    now_jan = datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)
    uid_ultra, _, voucher = _seed_ultra_with_voucher(tmp_path, now_dec=now_dec)

    # Prenotare sul mese corrente (2026-12) resta vietato!
    with pytest.raises(VoucherError) as exc_curr:
        prenota_voucher_rinnovo(
            tmp_path,
            voucher_id=voucher["voucher_id"],
            user_id=uid_ultra,
            modalita=MODE_ULTRA_NEXT_MONTH,
            target_billing_period="2026-12",
            now_utc=now_dec,
        )
    assert exc_curr.value.code == "BILLING_PERIOD_NOT_FUTURE"

    # Prenotazione corretta a dicembre per gennaio 2027
    prenota_voucher_rinnovo(
        tmp_path,
        voucher_id=voucher["voucher_id"],
        user_id=uid_ultra,
        modalita=MODE_ULTRA_NEXT_MONTH,
        target_billing_period="2027-01",
        now_utc=now_dec,
    )

    # Addebito il 1° gennaio 2027 nel mese prenotato -> DEVE riuscire e riscattare il voucher!
    res = elabora_evento_webhook(
        tmp_path,
        payload={
            "event_type": "payment.completed",
            "event_id": "ev-ultra-jan-1",
            "transaction_id": "tx-ultra-jan-1",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": voucher["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": "2027-01",
        },
        email_provider=MockEmailProvider(),
        now_utc=now_jan,
    )
    assert res["transaction"]["stato"] == "completed"
    assert res["transaction"]["sconto_centesimi"] == 500
    assert res["voucher_applicato"] is not None
    assert res["voucher_applicato"]["stato"] == "riscattato"
    assert res.get("voucher_anomalia") is None

    # Idempotenza: stesso evento ricevuto due volte non duplica nulla
    res_dup = elabora_evento_webhook(
        tmp_path,
        payload={
            "event_type": "payment.completed",
            "event_id": "ev-ultra-jan-1",
            "transaction_id": "tx-ultra-jan-1",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": voucher["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": "2027-01",
        },
        email_provider=MockEmailProvider(),
        now_utc=now_jan,
    )
    assert res_dup["idempotent"] is True


def test_2_4_rinnovo_pro_nel_mese_prenotato_funziona(tmp_path):
    now_dec = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    now_jan = datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)
    uid_ultra, _, voucher = _seed_ultra_with_voucher(tmp_path, now_dec=now_dec)

    conn = open_db(resolve_db_path(tmp_path))
    try:
        u_pro = get_or_create_utente(conn, user_id="u-pro-24", email="pro24@medulla.test")
        with db_transaction(conn):
            conn.execute("UPDATE utenti SET piano = 'pro' WHERE user_id = ?", (u_pro.user_id,))
    finally:
        conn.close()

    trasferisci_voucher(
        tmp_path,
        voucher_id=voucher["voucher_id"],
        proprietario_user_id=uid_ultra,
        beneficiario_user_id="u-pro-24",
        now_utc=now_dec,
    )
    prenota_voucher_rinnovo(
        tmp_path,
        voucher_id=voucher["voucher_id"],
        user_id="u-pro-24",
        modalita=MODE_PRO_NEXT_MONTH,
        target_billing_period="2027-01",
        now_utc=now_dec,
    )

    res = elabora_evento_webhook(
        tmp_path,
        payload={
            "event_type": "payment.completed",
            "event_id": "ev-pro-jan-1",
            "transaction_id": "tx-pro-jan-1",
            "user_id": "u-pro-24",
            "piano": "pro",
            "voucher_code": voucher["codice"],
            "voucher_mode": MODE_PRO_NEXT_MONTH,
            "billing_period": "2027-01",
        },
        email_provider=MockEmailProvider(),
        now_utc=now_jan,
    )
    assert res["transaction"]["stato"] == "completed"
    assert res["transaction"]["sconto_centesimi"] == 499
    assert res["voucher_applicato"]["stato"] == "riscattato"
    assert res.get("voucher_anomalia") is None


def test_2_4_voucher_scaduto_tra_prenotazione_e_addebito_registra_pagamento_e_segnala_anomalia_admin(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin24@medulla.test")

    now_dec = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    now_jan = datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)
    uid_ultra, _, voucher = _seed_ultra_with_voucher(tmp_path, now_dec=now_dec)

    prenota_voucher_rinnovo(
        tmp_path,
        voucher_id=voucher["voucher_id"],
        user_id=uid_ultra,
        modalita=MODE_ULTRA_NEXT_MONTH,
        target_billing_period="2027-01",
        now_utc=now_dec,
    )

    # Voucher scade il 31/12/2026 prima dell'addebito del 01/01/2027; downgrade utente a base per verificare attivazione piano!
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute(
            "UPDATE voucher SET scade_il = '2026-12-31T23:59:59+00:00' WHERE voucher_id = ?",
            (voucher["voucher_id"],),
        )
        conn.execute("UPDATE utenti SET piano = 'base' WHERE user_id = ?", (uid_ultra,))
    conn.close()

    res = elabora_evento_webhook(
        tmp_path,
        payload={
            "event_type": "payment.completed",
            "event_id": "ev-expired-jan-1",
            "transaction_id": "tx-expired-jan-1",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": voucher["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": "2027-01",
        },
        email_provider=MockEmailProvider(),
        now_utc=now_jan,
    )

    # Il pagamento valido DEVE essere registrato e attivare il piano Ultra, senza applicare lo sconto del voucher scaduto
    assert res["transaction"]["stato"] == "completed"
    assert res["transaction"]["sconto_centesimi"] == 0
    assert res["transaction"]["voucher_id"] is None
    assert res["voucher_applicato"] is None
    assert res["voucher_anomalia"] is not None
    assert res["voucher_anomalia"]["code"] == "VOUCHER_EXPIRED"

    conn = open_db(resolve_db_path(tmp_path))
    u_piano = conn.execute("SELECT piano FROM utenti WHERE user_id = ?", (uid_ultra,)).fetchone()["piano"]
    conn.close()
    assert u_piano == "ultra"

    # Anomalia visibile all'amministratore tramite endpoint admin dedicato (e 403 per non-admin)
    app = create_app(str(tmp_path))
    client = TestClient(app)
    h_admin = {"Authorization": f"Bearer {_jwt(str(uuid.uuid4()), 'admin24@medulla.test')}"}
    h_user = {"Authorization": f"Bearer {_jwt(str(uuid.uuid4()), 'normale24@medulla.test')}"}
    assert client.get("/admin/voucher-anomalies", headers=h_user).status_code == 403
    r_anom = client.get("/admin/voucher-anomalies", headers=h_admin)
    assert r_anom.status_code == 200, r_anom.text
    items = r_anom.json()["items"]
    assert any(
        it["tipo_evento"] == "PAYMENT_VOUCHER_ANOMALY"
        and it["dettagli"].get("code") == "VOUCHER_EXPIRED"
        and it["dettagli"].get("transaction_id") == "tx-expired-jan-1"
        for it in items
    )
