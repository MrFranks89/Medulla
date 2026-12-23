"""Test Ordine 24 Blocco B: avviso nativo immagini/figure emesso solo se le pagine selezionate
contengono davvero contenuto visivo (nessun falso negativo, nessuna soppressione avvisi reali)."""
from __future__ import annotations

import json
import sys
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from formazione_api.extractors import native_extract
from formazione_api.ocr_automatico import AVVISO_NATIVO_IMMAGINI
from test_api import client, extraction, upload  # noqa: F401


def _img_reader(pixel: int = 120) -> ImageReader:
    buf = BytesIO()
    im = Image.new('L', (pixel, pixel), 200)
    for y in range(10, pixel - 10, 10):
        im.paste(0, (10, y, pixel - 10, y + 2))
    im.save(buf, 'PNG')
    buf.seek(0)
    return ImageReader(buf)


def _pdf_solo_testo(pages: int = 2) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for p in range(1, pages + 1):
        for r in range(12):
            c.drawString(72, 780 - r * 18, f'Pagina {p} riga {r}: testo digitale puro senza figure.')
        c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_immagine_su_pagina(img_page: int = 2, total_pages: int = 2) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for p in range(1, total_pages + 1):
        for r in range(12):
            c.drawString(72, 780 - r * 18, f'Pagina {p} riga {r}: testo digitale esteso.')
        if p == img_page:
            c.drawImage(_img_reader(120), 72, 300, 160, 160)
        c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_vettoriale() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for r in range(12):
        c.drawString(72, 780 - r * 18, f'Pagina 1 riga {r}: testo accompagnato da figura vettoriale.')
    c.rect(72, 300, 180, 100, stroke=1, fill=0)
    c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_immagine_in_form_xobject() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for r in range(12):
        c.drawString(72, 780 - r * 18, f'Pagina 1 riga {r}: testo con figura in Form XObject.')
    c.beginForm('fig')
    c.drawImage(_img_reader(100), 0, 0, 120, 120)
    c.endForm()
    c.saveState()
    c.translate(72, 300)
    c.doForm('fig')
    c.restoreState()
    c.showPage()
    c.save()
    return buf.getvalue()


def test_b_pdf_solo_testo_senza_avviso_generale(tmp_path):
    path = tmp_path / 'testo.pdf'
    path.write_bytes(_pdf_solo_testo(2))
    blocks, warnings, status = native_extract(path, 'pdf', 1, 2)
    assert len(blocks) == 2
    assert not any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in warnings)
    assert warnings == []
    assert status == 'ready'


def test_b_pdf_con_immagine_su_pagina_selezionata_mostra_avviso(tmp_path):
    path = tmp_path / 'img.pdf'
    path.write_bytes(_pdf_immagine_su_pagina(img_page=2, total_pages=3))

    # Selezione che include pagina 2 -> avviso presente
    _b1, w1, s1 = native_extract(path, 'pdf', 2, 3)
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in w1)
    assert s1 == 'needs_review'

    # Selezione che esclude pagina 2 -> nessun avviso
    _b2, w2, s2 = native_extract(path, 'pdf', 1, 1)
    assert not any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in w2)
    assert s2 == 'ready'


def test_b_pdf_con_figura_vettoriale_o_form_xobject_mostra_avviso(tmp_path):
    p_vec = tmp_path / 'vec.pdf'
    p_vec.write_bytes(_pdf_vettoriale())
    _b, w_vec, s_vec = native_extract(p_vec, 'pdf', 1, 1)
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in w_vec)
    assert s_vec == 'needs_review'

    p_form = tmp_path / 'form.pdf'
    p_form.write_bytes(_pdf_immagine_in_form_xobject())
    _b, w_form, s_form = native_extract(p_form, 'pdf', 1, 1)
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in w_form)
    assert s_form == 'needs_review'


def test_b_pages_esplicito_ignora_pagine_escluse(client):  # noqa: F811
    doc = upload(client, 'misto.pdf', _pdf_immagine_su_pagina(img_page=2, total_pages=3))
    r_only_text = extraction(client, doc, {'mode': 'ranges', 'intervals': [{'fromPage': 1, 'toPage': 1}, {'fromPage': 3, 'toPage': 3}]})
    assert r_only_text.status_code == 201
    assert not any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in r_only_text.json()['warnings'])
    assert r_only_text.json()['status'] == 'ready'

    r_with_img = extraction(client, doc, {'mode': 'range', 'fromPage': 2, 'toPage': 2})
    assert r_with_img.status_code == 201
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in r_with_img.json()['warnings'])
    assert r_with_img.json()['status'] == 'needs_review'


def test_b_errore_rilevazione_mantiene_avviso_prudente(tmp_path, monkeypatch):
    from formazione_api import extractors

    path = tmp_path / 'err.pdf'
    path.write_bytes(_pdf_solo_testo(1))

    def boom(_page):
        raise RuntimeError('ispezione fallita')

    monkeypatch.setattr(extractors, '_has_visual_content', boom)
    _b, warnings, status = native_extract(path, 'pdf', 1, 1)
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in warnings)
    assert status == 'needs_review'


def test_b_scansione_senza_testo_mantiene_avviso_scansione_e_visivo(tmp_path):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.drawImage(_img_reader(600), 70, 120, 450, 640)
    c.showPage()
    c.save()
    path = tmp_path / 'scan.pdf'
    path.write_bytes(buf.getvalue())
    _b, warnings, status = native_extract(path, 'pdf', 1, 1)
    assert any('probabile scansione: richiede OCR' in w for w in warnings)
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in warnings)
    assert status == 'needs_review'


def test_b_rotta_ocr_attivo_vs_spento_nessun_leak(client, monkeypatch, tmp_path):  # noqa: F811
    doc = upload(client, 'img.pdf', _pdf_immagine_su_pagina(img_page=1, total_pages=1))

    monkeypatch.delenv('OCR_AUTO_DEFAULT', raising=False)
    res_off = extraction(client, doc, {'mode': 'all'}, 'native')
    assert res_off.status_code == 201
    assert any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in res_off.json()['warnings'])
    assert 'DOCLING_ARTIFACTS_PATH' not in json.dumps(res_off.json())

    monkeypatch.setenv('OCR_AUTO_DEFAULT', '1')
    monkeypatch.setitem(sys.modules, 'docling', SimpleNamespace())
    monkeypatch.setenv('DOCLING_ARTIFACTS_PATH', str(tmp_path))
    res_on = extraction(client, doc, {'mode': 'all'}, 'native')
    assert res_on.status_code == 201
    assert not any(w.startswith(AVVISO_NATIVO_IMMAGINI) for w in res_on.json()['warnings'])
    assert 'DOCLING_ARTIFACTS_PATH' not in json.dumps(res_on.json())
    assert str(tmp_path) not in json.dumps(res_on.json())
