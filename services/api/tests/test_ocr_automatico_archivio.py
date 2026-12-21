"""OCR predefinito e archivio OCR su Aruba (richiesta del committente del 21 dicembre 2026)."""
import pytest

from formazione_api.ocr_automatico import filtra_avvisi_nativi, ocr_automatico_attivo
from formazione_api.ocr_archivio import _nome_sicuro, archivia, attivo, configurazione


def test_ocr_automatico_spento_senza_env(monkeypatch):
    monkeypatch.delenv('OCR_AUTO_DEFAULT', raising=False)
    assert ocr_automatico_attivo() is False


def test_ocr_automatico_env_sola_non_basta_senza_docling(monkeypatch):
    """Senza i modelli docling importabili l'attivazione non ha effetto (stato onesto)."""
    monkeypatch.setenv('OCR_AUTO_DEFAULT', '1')
    import sys
    monkeypatch.setitem(sys.modules, 'docling', None)
    assert ocr_automatico_attivo() is False


def test_filtra_avvisi_nativi():
    warnings = [
        'Estrazione nativa: immagini e contenuto visivo non interpretati; verificare tabelle e figure.',
        'Pagina 3: pagina bianca, ignorata.',
    ]
    assert filtra_avvisi_nativi(warnings) == ['Pagina 3: pagina bianca, ignorata.']


def test_archivio_spento_senza_credenziali(monkeypatch):
    for nome in ('OCR_ARCHIVE_FTP_HOST', 'OCR_ARCHIVE_FTP_USER', 'OCR_ARCHIVE_FTP_PASSWORD',
                 'OCR_ARCHIVE_PATH', 'OCR_ARCHIVE_PUBLIC_URL'):
        monkeypatch.delenv(nome, raising=False)
    assert attivo() is False
    assert configurazione()['tls'] is True
    assert archivia(None, 'u1', 'd1', 'e1', 'libro.pdf', [{'text': 'ciao'}]) is None


def test_archivio_attivo_solo_con_tutto(monkeypatch):
    monkeypatch.setenv('OCR_ARCHIVE_FTP_HOST', 'ftp.francas.it')
    monkeypatch.setenv('OCR_ARCHIVE_FTP_USER', 'utente')
    monkeypatch.setenv('OCR_ARCHIVE_FTP_PASSWORD', 'segreta')
    monkeypatch.setenv('OCR_ARCHIVE_PATH', '/www.francas.it/provasito/formazione/medulla/OCR')
    assert attivo() is True


def test_nome_sicuro():
    assert _nome_sicuro('Manuale di storia.PDF') == 'Manuale_di_storia'
    assert _nome_sicuro('   ') == 'documento'
    assert len(_nome_sicuro('x' * 200 + '.pdf')) <= 80
