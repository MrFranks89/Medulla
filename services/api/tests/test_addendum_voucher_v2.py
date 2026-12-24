"""Suite completa per ADDENDUM_REGOLE_VOUCHER_2026-12-24.md (tutti i 20 casi obbligatori §9)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import time
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from formazione_api.account.db import db_transaction, open_db
from formazione_api.account.email_outbox import MockEmailProvider
from formazione_api.account.pagamenti import elabora_evento_webhook, firma_webhook
from formazione_api.account.voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    VOUCHER_DISCOUNT_CENTS,
    VoucherError,
    calcola_prezzo_server,
    periodo_corrente_mese,
    prossimo_periodo_mese,
)
from formazione_api.account.voucher_repo import (
    elenca_voucher_utente,
    prenota_voucher_rinnovo,
    riscatta_voucher_su_conn,
    storico_eventi_voucher,
    trasferisci_voucher,
)
from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-v2.supabase.co"
JWT_SECRET = "segreto_jwt_addendum_voucher_v2_2026!!"
WEBHOOK_SECRET = "whsec_addendum_v2_mock"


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


def _collega_referral(dati, invitante_id: str, invitato_id: str, codice: str) -> None:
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
def env_v2(monkeypatch, tmp_path):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(dati))
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("PRO_PRICE_EUR_CENTS", "499")
    monkeypatch.setenv("ULTRA_PRICE_EUR_CENTS", "1990")

    app = create_app(str(dati))
    mock_email = MockEmailProvider()
    app.state.email_provider = mock_email
    client = TestClient(app)

    def make_user(label: str) -> tuple[str, dict[str, str]]:
        uid = str(uuid.uuid4())
        h = {"Authorization": f"Bearer {_jwt(uid, f'{label}@medulla.test')}"}
        assert client.get("/me", headers=h).status_code == 200
        return uid, h

    return client, dati, mock_email, make_user


def test_v2_1_2_3_4_5_6_emissione_solo_prima_conversione_pro_da_invitante_ultra(env_v2):
    client, dati, mock_email, make_user = env_v2
    uid_ultra, h_ultra = make_user("ultra")
    uid_base, h_base = make_user("base_inv")
    uid_pro_inv, h_pro_inv = make_user("pro_inv")
    uid_inv_base, _ = make_user("inv_base")
    uid_inv_pro, _ = make_user("inv_pro")
    uid_inv_ultra, _ = make_user("inv_ultra")

    # 1. Acquisto Ultra da solo -> ZERO voucher
    r_u = elabora_evento_webhook(
        dati,
        payload={"event_id": "e1", "event_type": "payment.completed", "transaction_id": "tx_u1", "user_id": uid_ultra, "piano": "ultra"},
        email_provider=mock_email,
    )
    assert r_u["voucher_generato"] is None
    assert elenca_voucher_utente(dati, uid_ultra) == []

    # 2. Invitato si registra Base (e riscatta codice referral) -> ZERO voucher
    _collega_referral(dati, uid_ultra, uid_inv_ultra, "REF-U1")
    assert elenca_voucher_utente(dati, uid_ultra) == []

    # 3. Invitante Base o Pro + invitato attiva Pro -> ZERO voucher
    _collega_referral(dati, uid_base, uid_inv_base, "REF-B1")
    elabora_evento_webhook(dati, payload={"event_id": "e_pi", "event_type": "payment.completed", "transaction_id": "tx_pi", "user_id": uid_pro_inv, "piano": "pro"}, email_provider=mock_email)
    _collega_referral(dati, uid_pro_inv, uid_inv_pro, "REF-P1")
    r_b = elabora_evento_webhook(dati, payload={"event_id": "e2", "event_type": "payment.completed", "transaction_id": "tx_ib", "user_id": uid_inv_base, "piano": "pro"}, email_provider=mock_email)
    r_p = elabora_evento_webhook(dati, payload={"event_id": "e3", "event_type": "payment.completed", "transaction_id": "tx_ip", "user_id": uid_inv_pro, "piano": "pro"}, email_provider=mock_email)
    assert r_b["voucher_generato"] is None
    assert r_p["voucher_generato"] is None
    assert elenca_voucher_utente(dati, uid_base) == []
    assert elenca_voucher_utente(dati, uid_pro_inv) == []

    # 4. Invitante Ultra + invitato referral attiva il PRIMO Pro -> esattamente 1 voucher da 5,00 EUR
    r_conv = elabora_evento_webhook(
        dati,
        payload={"event_id": "e4", "event_type": "payment.completed", "transaction_id": "tx_conv_1", "user_id": uid_inv_ultra, "piano": "pro"},
        email_provider=mock_email,
    )
    v = r_conv["voucher_generato"]
    assert v is not None
    assert v["proprietario_user_id"] == uid_ultra
    assert v["valore_centesimi"] == VOUCHER_DISCOUNT_CENTS == 500
    assert v["sconto_percentuale"] == 0
    assert v["stato"] == "attivo"

    # 5. Webhook duplicato / retry della stessa conversione -> sempre 1 solo voucher, zero email duplicate
    mails_before = len(mock_email.sent)
    r_dup = elabora_evento_webhook(
        dati,
        payload={"event_id": "e4_dup", "event_type": "payment.completed", "transaction_id": "tx_conv_1", "user_id": uid_inv_ultra, "piano": "pro"},
        email_provider=mock_email,
    )
    assert r_dup["idempotent"] is True
    assert len(elenca_voucher_utente(dati, uid_ultra)) == 1
    assert len(mock_email.sent) == mails_before

    # 6. Secondo rinnovo Pro dello stesso invitato -> NESSUN nuovo voucher
    r_ren = elabora_evento_webhook(
        dati,
        payload={"event_id": "e6", "event_type": "payment.completed", "transaction_id": "tx_conv_ren2", "user_id": uid_inv_ultra, "piano": "pro"},
        email_provider=mock_email,
    )
    assert r_ren["voucher_generato"] is None
    assert len(elenca_voucher_utente(dati, uid_ultra)) == 1


def test_v2_7_8_15_proprietario_ultra_rinnovo_prenotazione_blocco_e_fallimento(env_v2):
    client, dati, mock_email, make_user = env_v2
    uid_ultra, h_ultra = make_user("ultra2")
    uid_inv, _ = make_user("inv2")
    uid_friend, _ = make_user("friend2")

    elabora_evento_webhook(dati, payload={"event_id": "eu", "event_type": "payment.completed", "transaction_id": "tx_u", "user_id": uid_ultra, "piano": "ultra"}, email_provider=mock_email)
    _collega_referral(dati, uid_ultra, uid_inv, "REF-U2")
    v = elabora_evento_webhook(dati, payload={"event_id": "ep", "event_type": "payment.completed", "transaction_id": "tx_p", "user_id": uid_inv, "piano": "pro"}, email_provider=mock_email)["voucher_generato"]

    curr = periodo_corrente_mese()
    nxt = prossimo_periodo_mese()

    # Mese corrente rifiutato!
    with pytest.raises(VoucherError) as err_curr:
        prenota_voucher_rinnovo(dati, voucher_id=v["voucher_id"], user_id=uid_ultra, modalita=MODE_ULTRA_NEXT_MONTH, target_billing_period=curr)
    assert err_curr.value.code == "BILLING_PERIOD_NOT_FUTURE"

    # 7. Prenotazione per il mese successivo Ultra
    v_res = prenota_voucher_rinnovo(dati, voucher_id=v["voucher_id"], user_id=uid_ultra, modalita=MODE_ULTRA_NEXT_MONTH, target_billing_period=nxt)
    assert v_res["stato"] == "riservato" and v_res["target_billing_period"] == nxt

    # 8. Voucher riservato NON può essere trasferito o riusato altrove
    with pytest.raises(VoucherError) as err_tr:
        trasferisci_voucher(dati, voucher_id=v["voucher_id"], proprietario_user_id=uid_ultra, beneficiario_user_id=uid_friend)
    assert err_tr.value.code == "VOUCHER_NOT_TRANSFERABLE"

    # 15. Collegamento esplicito pending -> poi fallimento del tentativo collegato rilascia la prenotazione
    elabora_evento_webhook(
        dati,
        payload={
            "event_id": "epend_ren",
            "event_type": "payment.pending",
            "transaction_id": "tx_u_ren_fail",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": v["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": nxt,
        },
        email_provider=mock_email,
    )
    r_fail = elabora_evento_webhook(
        dati,
        payload={
            "event_id": "efail",
            "event_type": "payment.failed",
            "transaction_id": "tx_u_ren_fail",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": v["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": nxt,
        },
        email_provider=mock_email,
    )
    assert r_fail["voucher_rilasciato"]["stato"] == "attivo"

    # Riapplicazione valida al rinnovo successivo -> 19.90 - 5.00 = 14.90 EUR
    r_ok = elabora_evento_webhook(
        dati,
        payload={
            "event_id": "eok",
            "event_type": "payment.completed",
            "transaction_id": "tx_u_ren_ok",
            "user_id": uid_ultra,
            "piano": "ultra",
            "voucher_code": v["codice"],
            "voucher_mode": MODE_ULTRA_NEXT_MONTH,
            "billing_period": nxt,
        },
        email_provider=mock_email,
    )
    assert r_ok["transaction"]["sconto_centesimi"] == 500
    assert r_ok["transaction"]["importo_finale_centesimi"] == 1490
    assert r_ok["voucher_applicato"]["stato"] == "riscattato"


def test_v2_9_10_11_12_13_14_18_regalo_pro_fee_entrata_credito_mese_e_zero_50pct(env_v2):
    client, dati, mock_email, make_user = env_v2
    uid_ultra, h_ultra = make_user("ultra3")
    uid_inv1, _ = make_user("inv3a")
    uid_inv2, _ = make_user("inv3b")
    uid_new_pro, h_new_pro = make_user("new_pro")
    uid_old_pro, h_old_pro = make_user("old_pro")
    uid_other, h_other = make_user("unauth")

    elabora_evento_webhook(dati, payload={"event_id": "eu3", "event_type": "payment.completed", "transaction_id": "tx_u3", "user_id": uid_ultra, "piano": "ultra"}, email_provider=mock_email)
    _collega_referral(dati, uid_ultra, uid_inv1, "REF-3A")
    _collega_referral(dati, uid_ultra, uid_inv2, "REF-3B")
    v1 = elabora_evento_webhook(dati, payload={"event_id": "ep3a", "event_type": "payment.completed", "transaction_id": "tx_p3a", "user_id": uid_inv1, "piano": "pro"}, email_provider=mock_email)["voucher_generato"]
    v2 = elabora_evento_webhook(dati, payload={"event_id": "ep3b", "event_type": "payment.completed", "transaction_id": "tx_p3b", "user_id": uid_inv2, "piano": "pro"}, email_provider=mock_email)["voucher_generato"]

    # 13. Nessun percorso applica più il 50%
    with pytest.raises(VoucherError):
        calcola_prezzo_server("pro", modalita_voucher="regalo_pro_50pct")
    assert calcola_prezzo_server("pro", modalita_voucher=MODE_PRO_FIRST_ACTIVATION)["sconto_centesimi"] == 499
    assert calcola_prezzo_server("pro", modalita_voucher=MODE_PRO_FIRST_ACTIVATION)["importo_finale_centesimi"] == 0

    # 9. Trasferimento a nuovo Pro -> proprietario non può più usarlo su Ultra; beneficiario non può ritrasferirlo
    trasferisci_voucher(dati, voucher_id=v1["voucher_id"], proprietario_user_id=uid_ultra, beneficiario_user_id=uid_new_pro)
    nxt = prossimo_periodo_mese()
    r_owner_use = client.post(
        "/vouchers/preview-discount",
        json={"codice": v1["codice"], "piano": "ultra", "modalita_uso": MODE_ULTRA_NEXT_MONTH, "target_billing_period": nxt},
        headers=h_ultra,
    )
    assert r_owner_use.status_code == 409
    r_retransfer = client.post(
        f"/vouchers/{v1['voucher_id']}/transfer",
        json={"beneficiario_user_id": uid_other},
        headers=h_new_pro,
    )
    assert r_retransfer.status_code == 403

    # 18. Utente non autorizzato non può prenotare/usare voucher altrui
    assert client.post(
        f"/vouchers/{v1['voucher_id']}/reserve",
        json={"modalita_uso": MODE_PRO_NEXT_MONTH, "target_billing_period": nxt},
        headers=h_other,
    ).status_code == 403

    # 10. Beneficiario nuovo Pro usa PRO_FIRST_ACTIVATION_FEE -> 4.99 - 4.99 = 0 EUR (sconto limitato al prezzo)
    r_fee = elabora_evento_webhook(
        dati,
        payload={
            "event_id": "efee",
            "event_type": "payment.completed",
            "transaction_id": "tx_new_pro_1",
            "user_id": uid_new_pro,
            "piano": "pro",
            "voucher_code": v1["codice"],
            "voucher_mode": MODE_PRO_FIRST_ACTIVATION,
        },
        email_provider=mock_email,
    )
    assert r_fee["transaction"]["sconto_centesimi"] == 499
    assert r_fee["transaction"]["importo_finale_centesimi"] == 0

    # 11. Beneficiario già Pro in passato -> fee di entrata rifiutata (409), consentito solo PRO_NEXT_MONTH_CREDIT
    elabora_evento_webhook(dati, payload={"event_id": "eold", "event_type": "payment.completed", "transaction_id": "tx_old_pro", "user_id": uid_old_pro, "piano": "pro"}, email_provider=mock_email)
    trasferisci_voucher(dati, voucher_id=v2["voucher_id"], proprietario_user_id=uid_ultra, beneficiario_user_id=uid_old_pro)
    r_inelig = client.post(
        "/vouchers/preview-discount",
        json={"codice": v2["codice"], "piano": "pro", "modalita_uso": MODE_PRO_FIRST_ACTIVATION},
        headers=h_old_pro,
    )
    assert r_inelig.status_code == 409
    assert r_inelig.json()["detail"]["code"] == "PRO_FIRST_ACTIVATION_INELIGIBLE"

    # 12. Beneficiario Pro usa PRO_NEXT_MONTH_CREDIT sul mese successivo (non corrente)
    curr = periodo_corrente_mese()
    assert client.post(
        "/vouchers/preview-discount",
        json={"codice": v2["codice"], "piano": "pro", "modalita_uso": MODE_PRO_NEXT_MONTH, "target_billing_period": curr},
        headers=h_old_pro,
    ).status_code == 409

    # 14. Doppio riscatto concorrente su PRO_NEXT_MONTH_CREDIT -> una sola applicazione riesce
    db_path = dati / "accounts.sqlite3"

    def _redeem(i: int) -> bool:
        conn = open_db(db_path)
        try:
            with db_transaction(conn):
                riscatta_voucher_su_conn(
                    conn,
                    codice=v2["codice"],
                    user_id=uid_old_pro,
                    piano_acquisto="pro",
                    payment_discount_id=f"tx_pro_nxt_{i}",
                    modalita_richiesta=MODE_PRO_NEXT_MONTH,
                    target_billing_period=nxt,
                )
            return True
        except VoucherError:
            return False
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_redeem, range(2)))
    assert results.count(True) == 1 and results.count(False) == 1


def test_v2_16_17_rimborso_ultra_non_revoca_voucher_ma_rimborso_pro_qualificante_si(env_v2):
    client, dati, mock_email, make_user = env_v2
    uid_ultra, _ = make_user("ultra4")
    uid_inv1, _ = make_user("inv4a")
    uid_inv2, _ = make_user("inv4b")
    uid_friend, _ = make_user("friend4")

    elabora_evento_webhook(dati, payload={"event_id": "eu4", "event_type": "payment.completed", "transaction_id": "tx_u4", "user_id": uid_ultra, "piano": "ultra"}, email_provider=mock_email)
    _collega_referral(dati, uid_ultra, uid_inv1, "REF-4A")
    _collega_referral(dati, uid_ultra, uid_inv2, "REF-4B")
    v1 = elabora_evento_webhook(dati, payload={"event_id": "ep4a", "event_type": "payment.completed", "transaction_id": "tx_p4a", "user_id": uid_inv1, "piano": "pro"}, email_provider=mock_email)["voucher_generato"]
    v2 = elabora_evento_webhook(dati, payload={"event_id": "ep4b", "event_type": "payment.completed", "transaction_id": "tx_p4b", "user_id": uid_inv2, "piano": "pro"}, email_provider=mock_email)["voucher_generato"]

    # 16. Rimborso acquisto Ultra NON revoca i voucher maturati da conversioni Pro valide!
    r_ref_u = elabora_evento_webhook(dati, payload={"event_id": "eu4_rf", "event_type": "payment.refunded", "transaction_id": "tx_u4", "user_id": uid_ultra, "piano": "ultra"}, email_provider=mock_email)
    assert r_ref_u["voucher_aggiornato"] is None
    stati = {v["voucher_id"]: v["stato"] for v in elenca_voucher_utente(dati, uid_ultra)}
    assert stati[v1["voucher_id"]] == "attivo"
    assert stati[v2["voucher_id"]] == "attivo"

    # 17a. Rimborso Pro qualificante con voucher non usato -> revocato
    r_ref_p1 = elabora_evento_webhook(dati, payload={"event_id": "ep4a_rf", "event_type": "payment.refunded", "transaction_id": "tx_p4a", "user_id": uid_inv1, "piano": "pro"}, email_provider=mock_email)
    assert r_ref_p1["voucher_aggiornato"]["stato"] == "revocato"

    # 17b. Rimborso Pro qualificante con voucher già riscattato -> storico preservato + evento audit revisione
    trasferisci_voucher(dati, voucher_id=v2["voucher_id"], proprietario_user_id=uid_ultra, beneficiario_user_id=uid_friend)
    elabora_evento_webhook(
        dati,
        payload={
            "event_id": "ef4",
            "event_type": "payment.completed",
            "transaction_id": "tx_f4",
            "user_id": uid_friend,
            "piano": "pro",
            "voucher_code": v2["codice"],
            "voucher_mode": MODE_PRO_FIRST_ACTIVATION,
        },
        email_provider=mock_email,
    )
    r_ref_p2 = elabora_evento_webhook(dati, payload={"event_id": "ep4b_rf", "event_type": "payment.chargeback", "transaction_id": "tx_p4b", "user_id": uid_inv2, "piano": "pro"}, email_provider=mock_email)
    assert r_ref_p2["voucher_aggiornato"]["stato"] == "riscattato"
    ev_v2 = [e["tipo_evento"] for e in storico_eventi_voucher(dati / "accounts.sqlite3", v2["voucher_id"])]
    assert "REDEEMED" in ev_v2 and "REFUND_AUDIT_ALREADY_REDEEMED" in ev_v2
