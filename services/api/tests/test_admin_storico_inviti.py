"""Test TDD storico inviti nella console amministrativa (1 gennaio 2027).

Verifica:
- invito registered con accredito (invito + accredito separati);
- invito registered senza accredito con referral_log EMAIL_GIA_REGISTRATA (caso reale marmoa.jvb@gmail.com);
- inviti pending, expired e cancelled nello storico corretto;
- inviti inviati/ricevuti non invertiti;
- assenza totale di token_hash dalla risposta API;
- assenza di duplicazione con piu righe referral_log per lo stesso invito/utente;
- traduzione PostgreSQL adapter/mapping su medulla_inviti, medulla_referral_accrediti, medulla_referral_log.
"""
from __future__ import annotations

import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.db_postgres import PostgresConnectionAdapter, translate_sql_for_postgres
from formazione_api.main import create_app

JWT_SECRET = "segreto-storico-inviti-admin-2027-32ch!!"
SUPABASE_URL = "https://admin-inviti.medulla.test"
ADMIN_UID = "50000000-0000-4000-8000-000000000001"
INVITER_UID = "6f42c81e-d531-4db6-8177-e8317c97d460"
INVITEE_REFUSED_UID = "929ba6b4-9f23-4936-a0e3-63aa58760941"
INVITEE_CREDITED_UID = "50000000-0000-4000-8000-000000000004"


def _headers(uid: str, email: str) -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            "is_anonymous": False,
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _contiene_chiave_vietata(obj, chiave: str = "token_hash") -> bool:
    if isinstance(obj, dict):
        if chiave in obj:
            return True
        return any(_contiene_chiave_vietata(v, chiave) for v in obj.values())
    if isinstance(obj, list):
        return any(_contiene_chiave_vietata(v, chiave) for v in obj)
    return False


@pytest.fixture
def env_storico_inviti(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("ADMIN_EMAILS", "admin@medulla.test")
    app = create_app(tmp_path)
    client = TestClient(app)

    h_admin = _headers(ADMIN_UID, "admin@medulla.test")
    for uid, email in (
        (ADMIN_UID, "admin@medulla.test"),
        (INVITER_UID, "invitante.ultra@medulla.test"),
        (INVITEE_REFUSED_UID, "marmoa.jvb@gmail.com"),
        (INVITEE_CREDITED_UID, "accreditato@medulla.test"),
    ):
        assert client.get("/me", headers=_headers(uid, email)).status_code == 200

    conn = open_db(resolve_db_path(tmp_path))
    try:
        with db_transaction(conn):
            conn.execute(
                "UPDATE utenti SET nome_visualizzato = 'Marco Invitante', piano = 'ultra' WHERE user_id = ?",
                (INVITER_UID,),
            )
            conn.execute(
                "UPDATE utenti SET nome_visualizzato = 'Marmoa Invitato' WHERE user_id = ?",
                (INVITEE_REFUSED_UID,),
            )
            conn.execute(
                "UPDATE utenti SET nome_visualizzato = 'Lucia Accreditata' WHERE user_id = ?",
                (INVITEE_CREDITED_UID,),
            )

            # 1) Invito registered SENZA accredito (EMAIL_GIA_REGISTRATA) + log multipli per test no-duplicazione
            conn.execute(
                """
                INSERT INTO inviti (
                    invito_id, invitante_user_id, email_invitata_norm, codice_referral, token_hash,
                    canale, stato, invitato_user_id, email_stato, email_dedup_key,
                    creato_il, scade_il, registrato_il
                ) VALUES (
                    'inv_ea7017ea57ab4aa48880', ?, 'marmoa.jvb@gmail.com', 'REF-ULTRA01', 'hash_segreto_1',
                    'email', 'registered', ?, 'sent', 'invite:inv_ea7017ea57ab4aa48880',
                    '2026-12-31T10:00:00+00:00', '2027-01-30T10:00:00+00:00', '2026-12-31T10:15:00+00:00'
                )
                """,
                (INVITER_UID, INVITEE_REFUSED_UID),
            )
            for ts, segnali in (
                ("2026-12-31T10:15:01+00:00", '["email_gia_vista"]'),
                ("2026-12-31T10:16:00+00:00", '["email_gia_vista","riprovo"]'),
            ):
                conn.execute(
                    """
                    INSERT INTO referral_log (invitato_user_id, invitante_user_id, codice, esito, segnali, creato_il)
                    VALUES (?, ?, 'REF-ULTRA01', 'EMAIL_GIA_REGISTRATA', ?, ?)
                    """,
                    (INVITEE_REFUSED_UID, INVITER_UID, segnali, ts),
                )

            # 2) Invito registered CON accredito + log multipli (ACCREDITATO + GIA_ACCREDITATO)
            conn.execute(
                """
                INSERT INTO inviti (
                    invito_id, invitante_user_id, email_invitata_norm, codice_referral, token_hash,
                    canale, stato, invitato_user_id, email_stato, email_dedup_key,
                    creato_il, scade_il, registrato_il
                ) VALUES (
                    'inv_accreditato_002', ?, 'accreditato@medulla.test', 'REF-ULTRA01', 'hash_segreto_2',
                    'email', 'registered', ?, 'sent', 'invite:inv_accreditato_002',
                    '2026-12-30T09:00:00+00:00', '2027-01-29T09:00:00+00:00', '2026-12-30T09:10:00+00:00'
                )
                """,
                (INVITER_UID, INVITEE_CREDITED_UID),
            )
            conn.execute(
                """
                INSERT INTO referral_accrediti (invitato_user_id, invitante_user_id, codice, creato_il)
                VALUES (?, ?, 'REF-ULTRA01', '2026-12-30T09:10:05+00:00')
                """,
                (INVITEE_CREDITED_UID, INVITER_UID),
            )
            conn.execute(
                """
                INSERT INTO referral_log (invitato_user_id, invitante_user_id, codice, esito, segnali, creato_il)
                VALUES (?, ?, 'REF-ULTRA01', 'ACCREDITATO', '[]', '2026-12-30T09:10:05+00:00')
                """,
                (INVITEE_CREDITED_UID, INVITER_UID),
            )
            conn.execute(
                """
                INSERT INTO referral_log (invitato_user_id, invitante_user_id, codice, esito, segnali, creato_il)
                VALUES (?, ?, 'REF-ULTRA01', 'GIA_ACCREDITATO', '[]', '2026-12-30T09:12:00+00:00')
                """,
                (INVITEE_CREDITED_UID, INVITER_UID),
            )

            # 3) Inviti pending, expired e cancelled
            for inv_id, mail, canale, stato, creato, scade in (
                ("inv_pending_003", "attesa@medulla.test", "email", "pending", "2026-12-31T12:00:00+00:00", "2027-01-30T12:00:00+00:00"),
                ("inv_expired_004", None, "whatsapp", "expired", "2026-11-01T08:00:00+00:00", "2026-12-01T08:00:00+00:00"),
                ("inv_cancelled_005", "annullato@medulla.test", "email", "cancelled", "2026-12-15T08:00:00+00:00", "2027-01-14T08:00:00+00:00"),
            ):
                conn.execute(
                    """
                    INSERT INTO inviti (
                        invito_id, invitante_user_id, email_invitata_norm, codice_referral, token_hash,
                        canale, stato, invitato_user_id, email_stato, email_dedup_key,
                        creato_il, scade_il, registrato_il
                    ) VALUES (?, ?, ?, 'REF-ULTRA01', ?, ?, ?, NULL, 'sent', NULL, ?, ?, NULL)
                    """,
                    (inv_id, INVITER_UID, mail, f"hash_{inv_id}", canale, stato, creato, scade),
                )
    finally:
        conn.close()

    return client, h_admin


def test_invito_registered_senza_accredito_email_gia_registrata_visibile_senza_duplicati(env_storico_inviti):
    client, h_admin = env_storico_inviti
    res = client.get(f"/admin/users/{INVITEE_REFUSED_UID}", headers=h_admin)
    assert res.status_code == 200, res.text
    data = res.json()

    # Nessun token_hash nella risposta API
    assert not _contiene_chiave_vietata(data, "token_hash")

    # Invitato: 0 inviti fatti, 1 invito ricevuto (NON 0, NON duplicato nonostante 2 righe referral_log)
    assert data["invites_sent"] == []
    assert len(data["invites_received"]) == 1
    inv = data["invites_received"][0]
    assert inv["invito_id"] == "inv_ea7017ea57ab4aa48880"
    assert inv["canale"] == "email"
    assert inv["stato"] == "registered"
    assert inv["email_invitata_norm"] == "marmoa.jvb@gmail.com"
    assert inv["codice_referral"] == "REF-ULTRA01"
    assert inv["invitante_user_id"] == INVITER_UID
    assert inv["invitato_user_id"] == INVITEE_REFUSED_UID
    assert inv["invitante_email"] == "invitante.ultra@medulla.test"
    assert inv["invitante_nome"] == "Marco Invitante"
    assert inv["registrato_il"] == "2026-12-31T10:15:00+00:00"
    assert inv["scade_il"] == "2027-01-30T10:00:00+00:00"
    # Esito referral separato e motivato, accredito assente
    assert inv["referral_accreditato"] is False
    assert inv["referral_esito"] == "EMAIL_GIA_REGISTRATA"
    assert data["referral_credits_received"] == []
    assert data["referral_credits_sent"] == []


def test_invitante_vede_tutti_gli_stati_ordinati_senza_inversione_e_con_accredito_separato(env_storico_inviti):
    client, h_admin = env_storico_inviti

    # Vista invitante: 5 inviti inviati (pending, registered refused, registered credited, cancelled, expired) e 0 ricevuti
    res_inv = client.get(f"/admin/users/{INVITER_UID}", headers=h_admin)
    assert res_inv.status_code == 200, res_inv.text
    inv_data = res_inv.json()
    assert not _contiene_chiave_vietata(inv_data, "token_hash")
    assert inv_data["invites_received"] == []
    ids_ordinati = [item["invito_id"] for item in inv_data["invites_sent"]]
    assert ids_ordinati == [
        "inv_pending_003",
        "inv_ea7017ea57ab4aa48880",
        "inv_accreditato_002",
        "inv_cancelled_005",
        "inv_expired_004",
    ]
    by_id = {item["invito_id"]: item for item in inv_data["invites_sent"]}

    # Registered con accredito: 1 riga invito + accredito separato
    assert by_id["inv_accreditato_002"]["stato"] == "registered"
    assert by_id["inv_accreditato_002"]["invitato_email"] == "accreditato@medulla.test"
    assert by_id["inv_accreditato_002"]["invitato_nome"] == "Lucia Accreditata"
    assert by_id["inv_accreditato_002"]["referral_accreditato"] is True
    assert by_id["inv_accreditato_002"]["referral_esito"] == "ACCREDITATO"
    assert len(inv_data["referral_credits_sent"]) == 1
    assert inv_data["referral_credits_sent"][0]["invitato_user_id"] == INVITEE_CREDITED_UID

    # Registered senza accredito
    assert by_id["inv_ea7017ea57ab4aa48880"]["stato"] == "registered"
    assert by_id["inv_ea7017ea57ab4aa48880"]["referral_accreditato"] is False
    assert by_id["inv_ea7017ea57ab4aa48880"]["referral_esito"] == "EMAIL_GIA_REGISTRATA"

    # Pending, expired, cancelled
    assert by_id["inv_pending_003"]["stato"] == "pending"
    assert by_id["inv_pending_003"]["invitato_email"] == "attesa@medulla.test"
    assert by_id["inv_pending_003"]["referral_esito"] is None
    assert by_id["inv_expired_004"]["stato"] == "expired"
    assert by_id["inv_expired_004"]["canale"] == "whatsapp"
    assert by_id["inv_cancelled_005"]["stato"] == "cancelled"

    # Vista invitato accreditato: 0 inviati, 1 ricevuto + 1 accredito ricevuto
    res_cred = client.get(f"/admin/users/{INVITEE_CREDITED_UID}", headers=h_admin)
    assert res_cred.status_code == 200
    cred_data = res_cred.json()
    assert not _contiene_chiave_vietata(cred_data, "token_hash")
    assert cred_data["invites_sent"] == []
    assert len(cred_data["invites_received"]) == 1
    assert cred_data["invites_received"][0]["invito_id"] == "inv_accreditato_002"
    assert cred_data["invites_received"][0]["referral_accreditato"] is True
    assert len(cred_data["referral_credits_received"]) == 1


def test_postgres_adapter_traduce_query_storico_inviti_su_tabelle_medulla():
    from formazione_api.account.admin_inviti_history import carica_storico_inviti_utente

    executed_sql: list[tuple[str, tuple]] = []

    class _FakeCursor:
        def __init__(self, rows):
            self._rows = rows

        def execute(self, sql, params=()):
            executed_sql.append((sql, tuple(params)))

        def fetchall(self):
            return list(self._rows)

    class _FakeRawConn:
        autocommit = True

        def cursor(self):
            return _FakeCursor([])

        def close(self):
            pass

    adapter = PostgresConnectionAdapter(_FakeRawConn())
    sent, recv, cred_sent, cred_recv = carica_storico_inviti_utente(adapter, INVITEE_REFUSED_UID, {})
    assert (sent, recv, cred_sent, cred_recv) == ([], [], [], [])

    sqls = [sql for sql, _ in executed_sql]
    assert any("FROM medulla_inviti" in s and "WHERE invitante_user_id = %s" in s for s in sqls)
    assert any("FROM medulla_inviti" in s and "WHERE invitato_user_id = %s" in s for s in sqls)
    assert any("FROM medulla_referral_accrediti" in s for s in sqls)
    assert any("FROM medulla_referral_log" in s for s in sqls)
    # Verifica esplicita: nessuna query seleziona token_hash ne usa SELECT * su medulla_inviti
    for s in sqls:
        assert "token_hash" not in s.lower()
        if "medulla_inviti" in s:
            assert "SELECT *" not in s.upper()
    assert "medulla_inviti" in translate_sql_for_postgres("SELECT invito_id FROM inviti WHERE invitato_user_id = ?")
