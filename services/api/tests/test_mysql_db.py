"""Test M-05: strato dati MySQL, migrazioni medulla_*, traduzione SQL e test di integrazione @pytest.mark.mysql."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from formazione_api.account.config import valida_config_avvio
from formazione_api.account.corsi import (
    consuma_rigenerazione,
    elenco_corsi_utente,
    elimina_corso_utente,
    puo_rigenerare,
    salva_corso_utente,
)
from formazione_api.account.db import get_db_engine, inizializza_db, open_db
from formazione_api.account.db_mysql import (
    MYSQL_MIGRAZIONI,
    format_mysql_datetime,
    read_mysql_config,
    to_iso_string,
    translate_sql_for_mysql,
)


def test_db_engine_default_sqlite_e_validazione(monkeypatch):
    monkeypatch.delenv("DB_ENGINE", raising=False)
    assert get_db_engine() == "sqlite"

    monkeypatch.setenv("DB_ENGINE", "mysql")
    assert get_db_engine() == "mysql"

    monkeypatch.setenv("DB_ENGINE", "postgres")
    assert get_db_engine() == "postgres"

    monkeypatch.setenv("DB_ENGINE", "oracle")
    with pytest.raises(RuntimeError, match="DB_BACKEND non valido"):
        get_db_engine()


def test_valida_config_avvio_mysql_fallisce_senza_esporre_password(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("DB_ENGINE", "mysql")
    monkeypatch.setenv("MYSQL_HOST", "127.0.0.1")
    monkeypatch.setenv("MYSQL_PORT", "1")
    monkeypatch.setenv("MYSQL_DATABASE", "medulla_test_unreachable")
    monkeypatch.setenv("MYSQL_USER", "medulla_user")
    monkeypatch.setenv("MYSQL_PASSWORD", "SUPER_SECRET_PASSWORD_999")

    with pytest.raises(RuntimeError) as exc_info:
        valida_config_avvio()

    msg = str(exc_info.value)
    assert "127.0.0.1" in msg
    assert "1" in msg
    assert "medulla_test_unreachable" in msg
    assert "SUPER_SECRET_PASSWORD_999" not in msg


def test_mysql_ddl_usa_innodb_utf8mb4_prefisso_medulla_e_pk_composta():
    all_sql = "\n".join(stmt for _, _, stmts in MYSQL_MIGRAZIONI for stmt in stmts)
    assert "medulla_corsi_utente" in all_sql
    assert "PRIMARY KEY (user_id, course_id)" in all_sql
    assert "medulla_utenti_eliminati" in all_sql
    assert "medulla_rigenerazioni_corsi" in all_sql
    assert "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4" in all_sql
    assert "AUTO_INCREMENT" in all_sql
    assert "DATETIME" in all_sql
    assert "VARCHAR(64)" in all_sql
    assert "M_Anag" not in all_sql
    assert "M_corsi" not in all_sql
    assert "sconto_percentuale INT NOT NULL DEFAULT 50" not in all_sql
    assert "DEFAULT 50," not in all_sql
    assert [v for v, _, _ in MYSQL_MIGRAZIONI] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]


def test_translate_sql_for_mysql():
    q1 = translate_sql_for_mysql(
        "INSERT OR IGNORE INTO rigenerazioni_corsi (extraction_id, user_id) VALUES (?, ?)"
    )
    assert "INSERT IGNORE INTO medulla_rigenerazioni_corsi" in q1
    assert q1.count("%s") == 2
    assert "?" not in q1

    q2 = translate_sql_for_mysql(
        "SELECT extraction_id FROM corsi_utente WHERE extraction_id = ? AND user_id = ?"
    )
    assert "medulla_corsi_utente" in q2
    assert "course_id" in q2
    assert "extraction_id" not in q2

    q3 = translate_sql_for_mysql(
        "SELECT cu.extraction_id FROM corsi_utente cu LEFT JOIN rigenerazioni_corsi rc ON cu.extraction_id = rc.extraction_id WHERE cu.user_id = ?"
    )
    assert "cu.course_id" in q3
    assert "rc.extraction_id" in q3
    assert "medulla_corsi_utente cu" in q3
    assert "medulla_rigenerazioni_corsi rc" in q3


def test_datetime_conversion_mysql():
    assert format_mysql_datetime("2026-12-03T10:15:30+00:00") == "2026-12-03 10:15:30"
    assert format_mysql_datetime("2026-12-03T10:15:30Z") == "2026-12-03 10:15:30"
    dt = datetime(2026, 12, 3, 10, 15, 30)
    assert to_iso_string(dt) == "2026-12-03T10:15:30+00:00"


@pytest.mark.mysql
def test_mysql_integrazione_migrazioni_corsi_e_rigenerazioni(monkeypatch):
    test_db = os.getenv("MYSQL_TEST_DATABASE", "").strip()
    if not test_db:
        pytest.skip("MYSQL_TEST_DATABASE non impostata")

    monkeypatch.setenv("DB_ENGINE", "mysql")
    monkeypatch.setenv("MYSQL_DATABASE", test_db)

    # Pulizia tabelle medulla_* per testare le migrazioni da zero
    conn = open_db()
    try:
        conn.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tbl in (
            "medulla_duelli_giocate",
            "medulla_duelli",
            "medulla_accessi_recenti",
            "medulla_email_viste",
            "medulla_referral_log",
            "medulla_referral_accrediti",
            "medulla_utenti_eliminati",
            "medulla_rigenerazioni_corsi",
            "medulla_corsi_utente",
            "medulla_utenti",
            "medulla_schema_version",
        ):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
        conn.execute("SET FOREIGN_KEY_CHECKS = 1")
    finally:
        conn.close()

    # Migrazioni da zero
    inizializza_db()

    uid = "utente-mysql-test-1"
    salva_corso_utente(None, uid, "corso-1", piano="base", tipo="corso")
    salva_corso_utente(None, uid, "corso-2", piano="base", tipo="corso")
    salva_corso_utente(None, uid, "estrazione-1", piano="base", tipo="estrazione")

    # Due corsi convivono per lo stesso utente, l'estrazione non compare nell'elenco
    elenco = elenco_corsi_utente(None, uid)
    ids = {c["extractionId"] for c in elenco}
    assert ids == {"corso-1", "corso-2"}

    # Conteggio rigenerazioni sull'estrazione
    assert puo_rigenerare(None, uid, "estrazione-1") == (True, 0, 3)
    assert consuma_rigenerazione(None, uid, "estrazione-1") == (True, 1, 3)
    assert puo_rigenerare(None, uid, "estrazione-1") == (True, 1, 3)

    # Eliminazione di un corso lascia intatto l'altro
    assert elimina_corso_utente(None, uid, "corso-1") is True
    assert elimina_corso_utente(None, uid, "corso-1") is False
    elenco_dopo = elenco_corsi_utente(None, uid)
    assert [c["extractionId"] for c in elenco_dopo] == ["corso-2"]
