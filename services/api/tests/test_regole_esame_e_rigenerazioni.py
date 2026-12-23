"""Test per il Blocco E (Ordine 15, E.1 ed E.2).

E.1: Regole d'esame. Dal 3 dicembre 2026 (richiesta del committente): domande normali (practice)
alla fine di ogni paragrafo e domande bloccanti (gate) alla fine di ogni capitolo — o gruppo di
paragrafi dello stesso capitolo — e comunque nell'ultimo modulo.
E.2: Salvataggio corsi in accounts.sqlite3 e contatore rigenerazioni (default 3 con blocco a esaurimento).
"""
import pytest
from types import SimpleNamespace

from formazione_api.account.corsi import (
    salva_corso_utente, puo_rigenerare, consuma_rigenerazione, elenco_corsi_utente, DEFAULT_MAX_RIGENERAZIONI
)
from formazione_api.account.db import inizializza_db
from formazione_api.generation.pipeline import generate
from test_generation import FakeProvider, extraction
from bozze_di_prova import bozza


def test_e1_bloccante_solo_alla_fine_dell_unico_capitolo():
    """Senza sezioni tutto il documento è un capitolo: moduli intermedi practice, ultimo gate."""
    blocks = [
        {'id': f'b{i}', 'page': i, 'label': f'P.{i}', 'text': f'Testo blocco {i}. Paragrafo {i}.'}
        for i in range(1, 5)
    ]
    ext = {'id': 'ext-multi', 'documentId': 'doc-multi', 'status': 'ready', 'warnings': [], 'blocks': blocks}
    res = generate(ext, FakeProvider(), max_chars=35)
    mods = res['course']['modules']
    assert len(mods) >= 3
    # Tutti i moduli intermedi: practice (domande normali di fine paragrafo)
    for mod in mods[:-1]:
        assert mod['exam']['mode'] == 'practice'
    # L'ultimo modulo (fine del capitolo): gate (domande bloccanti)
    assert mods[-1]['exam']['mode'] == 'gate'


def test_e1_bloccante_alla_fine_di_ogni_capitolo():
    """Con le sezioni dell'estrattore: gate alla fine di ogni capitolo, practice dentro il capitolo."""
    # Testi lunghi esattamente max_chars: un blocco riempie un chunk intero, un modulo per blocco.
    blocks = [
        {'id': 'b1', 'page': 1, 'label': 'P.1', 'text': 'X' * 40, 'section': 'Capitolo 1'},
        {'id': 'b2', 'page': 2, 'label': 'P.2', 'text': 'X' * 40, 'section': 'Capitolo 1'},
        {'id': 'b3', 'page': 3, 'label': 'P.3', 'text': 'X' * 40, 'section': 'Capitolo 2'},
        {'id': 'b4', 'page': 4, 'label': 'P.4', 'text': 'X' * 40, 'section': 'Capitolo 2'},
    ]
    ext = {'id': 'ext-cap', 'documentId': 'doc-cap', 'status': 'ready', 'warnings': [], 'blocks': blocks}
    res = generate(ext, FakeProvider(), max_chars=40)
    mods = res['course']['modules']
    assert len(mods) == 4
    assert [m['exam']['mode'] for m in mods] == ['practice', 'gate', 'practice', 'gate']


def test_e1_sbarramento_esplicito():
    """Se lo sbarramento è selezionato esplicitamente con soglia valida (>= 60% del pool), i moduli sono gate."""
    ext = extraction()
    res = generate(ext, FakeProvider(), passing_score_gate=5)
    mod = res['course']['modules'][0]
    assert mod['exam']['mode'] == 'gate'
    assert mod['exam']['passingScore'] == 5


def test_e2_salvataggio_e_contatore_rigenerazioni(tmp_path):
    """Verifica il salvataggio dei corsi e il limite di 3 rigenerazioni."""
    db_file = tmp_path / "accounts.sqlite3"
    inizializza_db(db_file)
    uid = "utente-test-1"
    cid = "corso-123"

    # Inizialmente puo rigenerare (0 usate)
    ammesso, usate, massime = puo_rigenerare(db_file, uid, cid)
    assert ammesso is True
    assert usate == 0
    assert massime == DEFAULT_MAX_RIGENERAZIONI

    # Registra corso
    salva_corso_utente(db_file, uid, cid)
    corsi = elenco_corsi_utente(db_file, uid)
    assert len(corsi) == 1
    assert corsi[0]['extractionId'] == cid
    assert corsi[0]['rigenerazioniUsate'] == 0
    assert corsi[0]['rigenerazioniRimanenti'] == 3

    # Consuma 1, 2, 3 rigenerazioni
    ok1, u1, _ = consuma_rigenerazione(db_file, uid, cid)
    assert ok1 is True and u1 == 1

    ok2, u2, _ = consuma_rigenerazione(db_file, uid, cid)
    assert ok2 is True and u2 == 2

    ok3, u3, _ = consuma_rigenerazione(db_file, uid, cid)
    assert ok3 is True and u3 == 3

    # Al 4° tentativo deve fallire
    ammesso, usate, _ = puo_rigenerare(db_file, uid, cid)
    assert ammesso is False
    assert usate == 3

    ok4, u4, _ = consuma_rigenerazione(db_file, uid, cid)
    assert ok4 is False
    assert u4 == 3
