"""Prezzi commerciali reali approvati dal committente il 24/12/2026."""
from formazione_api.account.voucher_regole import (
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
    MODE_ULTRA_NEXT_MONTH,
    calcola_prezzo_server,
)


def test_prezzi_realie_voucher_pro_zero_ultra_1490(monkeypatch):
    monkeypatch.delenv("PRO_PRICE_EUR_CENTS", raising=False)
    monkeypatch.delenv("ULTRA_PRICE_EUR_CENTS", raising=False)

    assert calcola_prezzo_server("pro")["importo_finale_centesimi"] == 499
    assert calcola_prezzo_server("ultra")["importo_finale_centesimi"] == 1990

    for modalita in (MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH):
        prezzo = calcola_prezzo_server("pro", modalita_voucher=modalita)
        assert prezzo["importo_listino_centesimi"] == 499
        assert prezzo["sconto_centesimi"] == 499
        assert prezzo["importo_finale_centesimi"] == 0

    ultra = calcola_prezzo_server("ultra", modalita_voucher=MODE_ULTRA_NEXT_MONTH)
    assert ultra["importo_listino_centesimi"] == 1990
    assert ultra["sconto_centesimi"] == 500
    assert ultra["importo_finale_centesimi"] == 1490
