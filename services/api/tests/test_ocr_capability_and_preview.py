"""Test Blocco B: capability OCR, nessun leak path/env, avvisi nativi e isolamento anteprime."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from formazione_api.docling_adapter import OCR_UNAVAILABLE_MESSAGE, docling_disponibile
from formazione_api.ocr_automatico import AVVISO_NATIVO_IMMAGINI, ocr_automatico_attivo, ocr_capabilities
from test_api import client, extraction, pdf_bytes, upload


def test_capability_modelli_assenti_senza_leak(client, monkeypatch, caplog):
    monkeypatch.delenv('DOCLING_ARTIFACTS_PATH', raising=False)
    monkeypatch.setattr(
        'formazione_api.docling_adapter.DEFAULT_DOCLING_PATH',
        Path('/percorso_inesistente_modelli_a'),
    )
    monkeypatch.setattr(
        'formazione_api.docling_adapter.USER_DOCLING_PATH',
        Path('/percorso_inesistente_modelli_b'),
    )

    assert docling_disponibile() is False
    assert ocr_capabilities() == {'ocrAvailable': False, 'ocrAutoDefault': False}

    conf = client.get('/auth/config')
    assert conf.status_code == 200
    conf_json = conf.json()
    assert conf_json['ocrAvailable'] is False
    assert conf_json['ocrAutoDefault'] is False
    assert 'DOCLING_ARTIFACTS_PATH' not in json.dumps(conf_json)
    assert 'percorso_inesistente' not in json.dumps(conf_json)

    health = client.get('/health')
    assert health.status_code == 200
    assert health.json()['ocrAvailable'] is False
    assert health.json()['ocrAutoDefault'] is False

    doc = upload(client, 'manual.pdf', pdf_bytes())
    res = extraction(client, doc, {'mode': 'all'}, 'docling')
    assert res.status_code == 503
    assert res.json()['detail'] == OCR_UNAVAILABLE_MESSAGE
    assert 'DOCLING_ARTIFACTS_PATH' not in res.text
    assert 'percorso_inesistente' not in res.text


def test_capability_path_configurato_non_valido_non_espone_path(client, monkeypatch, tmp_path):
    bad_path = tmp_path / 'segreto_interno_modelli'
    monkeypatch.setenv('DOCLING_ARTIFACTS_PATH', str(bad_path))
    monkeypatch.setenv('OCR_AUTO_DEFAULT', '1')

    assert docling_disponibile() is False
    assert ocr_automatico_attivo() is False

    doc = upload(client, 'manual.pdf', pdf_bytes())
    res = extraction(client, doc, {'mode': 'all'}, 'docling')
    assert res.status_code == 503
    assert res.json()['detail'] == OCR_UNAVAILABLE_MESSAGE
    assert 'DOCLING_ARTIFACTS_PATH' not in res.text
    assert 'segreto_interno_modelli' not in res.text


def test_capability_disponibile_e_ocr_auto_attivo_vs_spento(client, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, 'docling', SimpleNamespace())
    monkeypatch.setenv('DOCLING_ARTIFACTS_PATH', str(tmp_path))

    monkeypatch.delenv('OCR_AUTO_DEFAULT', raising=False)
    assert docling_disponibile() is True
    assert ocr_automatico_attivo() is False
    conf_off = client.get('/auth/config').json()
    assert conf_off['ocrAvailable'] is True
    assert conf_off['ocrAutoDefault'] is False

    monkeypatch.setenv('OCR_AUTO_DEFAULT', '1')
    assert ocr_automatico_attivo() is True
    conf_on = client.get('/auth/config').json()
    assert conf_on['ocrAvailable'] is True
    assert conf_on['ocrAutoDefault'] is True
    assert str(tmp_path) not in json.dumps(conf_on)


def test_avviso_nativo_conservato_senza_ocr_auto_e_filtrato_con_ocr_auto(client, monkeypatch, tmp_path):
    from io import BytesIO
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for r in range(12):
        c.drawString(72, 780 - r * 18, f'Testo digitale riga {r} con figura.')
    img = BytesIO()
    Image.new('RGB', (120, 120), 'gray').save(img, 'PNG')
    img.seek(0)
    c.drawImage(ImageReader(img), 72, 300, 120, 120)
    c.showPage()
    c.save()

    doc = upload(client, 'manual.pdf', buf.getvalue())

    # OCR auto spento: l'avviso nativo veritiero resta presente
    monkeypatch.delenv('OCR_AUTO_DEFAULT', raising=False)
    res_off = extraction(client, doc, {'mode': 'all'}, 'native')
    assert res_off.status_code == 201
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in res_off.json()['warnings'])

    # OCR auto attivo ma modelli assenti: l'avviso nativo resta presente (stato onesto)
    monkeypatch.setenv('OCR_AUTO_DEFAULT', '1')
    monkeypatch.setenv('DOCLING_ARTIFACTS_PATH', str(tmp_path / 'assente'))
    res_missing = extraction(client, doc, {'mode': 'all'}, 'native')
    assert res_missing.status_code == 201
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in res_missing.json()['warnings'])

    # OCR auto attivo con pacchetto e modelli presenti: filtro previsto mantenuto su PDF digitale
    monkeypatch.setitem(sys.modules, 'docling', SimpleNamespace())
    monkeypatch.setenv('DOCLING_ARTIFACTS_PATH', str(tmp_path))
    res_on = extraction(client, doc, {'mode': 'all'}, 'native')
    assert res_on.status_code == 201
    assert not any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in res_on.json()['warnings'])


def test_preview_non_fa_fallback_pubblico_senza_token(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from formazione_api.main import create_app

    monkeypatch.setenv('AUTH_REQUIRED', 'true')
    monkeypatch.setenv('SUPABASE_URL', 'https://progetto-test.supabase.co')
    monkeypatch.setenv('SUPABASE_JWT_SECRET', 'segreto_jwt_super_sicuro_per_i_test_12345')
    monkeypatch.setenv('FORMAZIONE_DATA_DIR', str(tmp_path))

    app = create_app(str(tmp_path))
    c = TestClient(app)
    res = c.get('/documents/00000000000000000000000000000000/pages/1/preview')
    assert res.status_code == 401
