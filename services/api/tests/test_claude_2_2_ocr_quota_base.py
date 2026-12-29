"""Prove TDD per il punto 2.2 (Rapporto Claude 29/12/2026):
senza OCR, immagini e PDF di sole scansioni vengono rifiutati prima di consumare quota;
se l'estrazione fallisce per causa server, la quota Base viene ripristinata;
dopo un'estrazione riuscita, eliminare il documento NON restituisce la quota.
"""
from __future__ import annotations

from io import BytesIO
import time
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
import jwt
from PIL import Image
from reportlab.pdfgen import canvas

from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-2-2.supabase.co"
JWT_SECRET = "segreto_jwt_claude_2_2_ocr_quota_2026!!"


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


def _jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (40, 40), "white").save(buf, format="JPEG")
    return buf.getvalue()


def _scanned_only_pdf_bytes() -> bytes:
    """PDF composto solo da una pagina con immagine (zero testo digitale selezionabile)."""
    from reportlab.lib.utils import ImageReader

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    img = BytesIO()
    Image.new("RGB", (200, 200), "gray").save(img, format="PNG")
    img.seek(0)
    c.drawImage(ImageReader(img), 50, 200, 450, 500)
    c.showPage()
    c.save()
    return buf.getvalue()


def _digital_pdf_bytes() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.drawString(72, 740, "Capitolo 1 - Introduzione al diritto amministrativo italiano e principi generali.")
    c.drawString(72, 710, "Questo testo digitale nativo permette l'estrazione senza OCR.")
    c.showPage()
    c.save()
    return buf.getvalue()


def _setup_base_user(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(str(tmp_path))
    client = TestClient(app)
    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, f'base.{uid[:6]}@medulla.test')}"}
    r = client.get("/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["piano_effettivo"] == "base"
    assert r.json()["quota_mensile"]["corsi_usati_mese"] == 0
    return app, client, uid, headers


def test_2_2_senza_ocr_immagine_e_pdf_solo_scansioni_rifiutati_senza_consumare_quota_base(tmp_path, monkeypatch):
    _, client, _, headers = _setup_base_user(tmp_path, monkeypatch)
    monkeypatch.setattr("formazione_api.ocr_automatico.docling_disponibile", lambda: False)

    # 1) Foto rifiutata prima di scalare la quota
    r_img = client.post(
        "/documents",
        files={"file": ("appunti.jpg", _jpeg_bytes(), "image/jpeg")},
        headers=headers,
    )
    assert r_img.status_code == 503, r_img.text
    me_after_img = client.get("/me", headers=headers).json()
    assert me_after_img["quota_mensile"]["corsi_usati_mese"] == 0

    # 2) PDF di sole scansioni rifiutato prima di scalare la quota
    r_scan = client.post(
        "/documents",
        files={"file": ("scansione.pdf", _scanned_only_pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert r_scan.status_code == 503, r_scan.text
    me_after_scan = client.get("/me", headers=headers).json()
    assert me_after_scan["quota_mensile"]["corsi_usati_mese"] == 0


def test_2_2_errore_server_in_estrazione_ripristina_quota_base_ma_dopo_successo_delete_non_restituisce(tmp_path, monkeypatch):
    _, client, _, headers = _setup_base_user(tmp_path, monkeypatch)
    monkeypatch.setattr("formazione_api.ocr_automatico.docling_disponibile", lambda: True)

    # 1) Upload foto accetta e consuma 1/1; poi docling_extract fallisce con RuntimeError (503) -> quota ripristinata a 0/1!
    r_up = client.post(
        "/documents",
        files={"file": ("foto.jpg", _jpeg_bytes(), "image/jpeg")},
        headers=headers,
    )
    assert r_up.status_code == 201, r_up.text
    doc_img_id = r_up.json()["id"]
    assert client.get("/me", headers=headers).json()["quota_mensile"]["corsi_usati_mese"] == 1

    with patch("formazione_api.docling_adapter.docling_extract", side_effect=RuntimeError("OCR temporaneamente offline")):
        r_ext_fail = client.post(
            f"/documents/{doc_img_id}/extract",
            json={"selection": {"mode": "all"}, "engine": "docling"},
            headers=headers,
        )
    assert r_ext_fail.status_code == 503
    assert client.get("/me", headers=headers).json()["quota_mensile"]["corsi_usati_mese"] == 0

    # 2) Ora l'utente Base può caricare un PDF digitale valido ed estrarlo (quota torna 1/1)
    r_pdf = client.post(
        "/documents",
        files={"file": ("dispensa.pdf", _digital_pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert r_pdf.status_code == 201, r_pdf.text
    doc_pdf_id = r_pdf.json()["id"]
    r_ext_ok = client.post(
        f"/documents/{doc_pdf_id}/extract",
        json={"selection": {"mode": "all"}, "engine": "native"},
        headers=headers,
    )
    assert r_ext_ok.status_code == 201, r_ext_ok.text
    assert client.get("/me", headers=headers).json()["quota_mensile"]["corsi_usati_mese"] == 1

    # 3) Nessuna scorciatoia: eliminare il documento dopo estrazione riuscita NON restituisce la quota!
    r_del = client.delete(f"/documents/{doc_pdf_id}", headers=headers)
    assert r_del.status_code == 204
    assert client.get("/me", headers=headers).json()["quota_mensile"]["corsi_usati_mese"] == 1
