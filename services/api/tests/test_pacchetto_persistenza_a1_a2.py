"""Test A1 e A2: persistenza dopo riavvio, isolamento multi-account, compensazione atomica e materiali."""
from __future__ import annotations

import shutil
import time
from io import BytesIO

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from formazione_api.main import create_app
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend, SupabaseStorageBackend
from formazione_api.storage_index import elenca_oggetti_utente, migra_oggetti_locali

SEGRETO = "segreto_jwt_persistenza_molto_lungo_32b!"
SUPABASE_URL = "https://medulla-test.supabase.co"
USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"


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
        SEGRETO,
        algorithm="HS256",
    )


def _fake_png() -> bytes:
    img = Image.new("RGB", (32, 32), color=(40, 120, 200))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def env_persistenza(monkeypatch, tmp_path):
    cache_dir = tmp_path / "ephemeral_cache"
    cache_dir.mkdir()
    db_file = tmp_path / "persistent_db" / "accounts.sqlite3"
    db_file.parent.mkdir()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SEGRETO)
    monkeypatch.setenv("FORMAZIONE_DATA_DIR", str(cache_dir))
    return cache_dir, db_file


def test_persistenza_completa_dopo_riavvio_e_isolamento_due_account(env_persistenza, monkeypatch):
    cache_dir, db_file = env_persistenza
    remote_backend = InMemoryStorageBackend()

    # Il DB resta persistente su PostgreSQL/Supabase mentre la cache locale su Render è effimera
    monkeypatch.setattr("formazione_api.storage_index.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.account.auth.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.routes.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.routes_account.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.account.quote_mensili.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.account.corsi.resolve_db_path", lambda _=None: db_file)
    monkeypatch.setattr("formazione_api.main.resolve_db_path", lambda _=None: db_file)

    def _build_app():
        app = create_app(str(cache_dir))
        app.state.store = Store(cache_dir, backend=remote_backend)
        return app

    app1 = _build_app()
    c1 = TestClient(app1)
    h_a = {"Authorization": f"Bearer {_jwt(USER_A, 'alice@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(USER_B, 'bob@medulla.test')}"}

    # 1. Utente A carica un documento e una foto, genera anteprima ed estrae
    r_up = c1.post("/documents", files={"file": ("appunti.txt", b"Testo didattico completo e valido per corso.")}, headers=h_a)
    assert r_up.status_code == 201, r_up.text
    doc_id = r_up.json()["id"]

    r_ext = c1.post(f"/documents/{doc_id}/extract", json={"selection": {"mode": "all"}}, headers=h_a)
    assert r_ext.status_code == 201, r_ext.text
    ext_id = r_ext.json()["id"]

    r_est_before = c1.get(f"/extractions/{ext_id}/generation-estimate", headers=h_a)
    assert r_est_before.status_code == 200

    # Salva anche anteprima PNG su documento immagine per un secondo utente (o stesso con limite override)
    app1.state.store.per_utente(USER_A).save_bytes(doc_id, "preview.p1.png", _fake_png(), content_type="image/png", document_id=doc_id)

    # 2. Simula riavvio Render: cancella COMPLETAMENTE il filesystem locale effimero!
    shutil.rmtree(cache_dir)
    cache_dir.mkdir()

    # 3. Nuova istanza dell'app sullo stesso backend remoto + DB persistente
    app2 = _build_app()
    c2 = TestClient(app2)

    # Documento, estrazione, preventivo e materiali di A sono ANCORA disponibili dopo riavvio!
    assert c2.get(f"/documents/{doc_id}", headers=h_a).status_code == 200
    assert c2.get(f"/extractions/{ext_id}", headers=h_a).status_code == 200
    assert c2.get(f"/extractions/{ext_id}/generation-estimate", headers=h_a).status_code == 200
    mats_a = c2.get("/account/materials", headers=h_a).json()["materials"]
    assert any(m["documentId"] == doc_id and m["extractionId"] == ext_id and m["status"] == "extracted" for m in mats_a)

    # 4. Isolamento: Utente B NON può accedere agli oggetti di A neppure conoscendone gli ID
    assert c2.get(f"/documents/{doc_id}", headers=h_b).status_code == 404
    assert c2.get(f"/extractions/{ext_id}", headers=h_b).status_code == 404
    assert c2.get(f"/extractions/{ext_id}/generation-estimate", headers=h_b).status_code == 404
    assert c2.delete(f"/documents/{doc_id}", headers=h_b).status_code == 404
    assert c2.get("/account/materials", headers=h_b).json()["materials"] == []

    # 5. Eliminazione da parte di A rimuove gli oggetti ma NON azzera la quota mensile commerciale (C5)
    r_del = c2.delete(f"/documents/{doc_id}", headers=h_a)
    assert r_del.status_code == 204
    assert c2.get(f"/documents/{doc_id}", headers=h_a).status_code == 404
    assert c2.get(f"/extractions/{ext_id}", headers=h_a).status_code == 404
    assert c2.get("/account/materials", headers=h_a).json()["materials"] == []

    me_after = c2.get("/me", headers=h_a).json()
    assert me_after["corsi_usati"] == 1
    assert me_after["quota_mensile"]["corsi_usati_mese"] == 1
    assert me_after["quota_mensile"]["materiali_attivi"] == 0


def test_compensazione_atomica_nessun_blob_orfano_su_errore_indice(tmp_path, monkeypatch):
    remote = InMemoryStorageBackend()
    store = Store(tmp_path, user_id=USER_A, backend=remote)
    res_id = store.new_id()

    def _boom(*args, **kwargs):
        raise RuntimeError("DB temporaneamente non disponibile")

    monkeypatch.setattr("formazione_api.storage.registra_oggetto", _boom)
    with pytest.raises(RuntimeError):
        store.save(res_id, "document.json", {"id": res_id, "name": "x.pdf"})

    # Compensazione verificata: nessun file orfano nel backend remoto né in locale
    assert remote.list_keys("") == []
    assert not store.path(res_id, "document.json").exists()


def test_migrazione_controllata_senza_cancellazione_file_locali(tmp_path):
    local_dir = tmp_path / "var"
    local_dir.mkdir()
    doc_id = "a" * 32
    src = local_dir / f"{doc_id}.document.json"
    src.write_text('{"id":"' + doc_id + '","name":"legacy.pdf"}', encoding="utf-8")

    remote = InMemoryStorageBackend()
    dry = migra_oggetti_locali(local_dir, local_dir / "accounts.sqlite3", remote, user_id="local", dry_run=True)
    assert dry["found"] == 1 and dry["migrated"] == 0
    assert remote.list_keys("") == []

    res = migra_oggetti_locali(local_dir, local_dir / "accounts.sqlite3", remote, user_id="local", dry_run=False)
    assert res["migrated"] == 1
    assert remote.exists(f"local/{doc_id}.document.json")
    assert src.exists()  # File originale MAI cancellato automaticamente
    assert len(elenca_oggetti_utente(local_dir / "accounts.sqlite3", user_id="local")) == 1


def test_supabase_storage_backend_con_http_mock():
    bucket_data: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        prefix = "/storage/v1/object/medulla-storage/"
        if request.method == "POST" and path.startswith(prefix):
            bucket_data[path[len(prefix):]] = request.content
            return httpx.Response(200, json={"Key": path[len(prefix):]})
        if request.method == "GET" and path.startswith(prefix):
            k = path[len(prefix):]
            if k not in bucket_data:
                return httpx.Response(404, json={"error": "not_found"})
            return httpx.Response(200, content=bucket_data[k])
        if request.method == "DELETE" and path.startswith(prefix):
            k = path[len(prefix):]
            if k not in bucket_data:
                return httpx.Response(404)
            bucket_data.pop(k, None)
            return httpx.Response(200)
        if request.method == "POST" and path == "/storage/v1/object/list/medulla-storage":
            return httpx.Response(200, json=[{"name": k.split("/")[-1]} for k in bucket_data])
        return httpx.Response(400)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    backend = SupabaseStorageBackend(
        supabase_url="https://example.supabase.co",
        service_role_key="mock-service-role-key",
        bucket="medulla-storage",
        client=client,
    )
    backend.put_bytes("users/u1/abc.document.json", b'{"ok":true}', content_type="application/json")
    assert backend.get_bytes("users/u1/abc.document.json") == b'{"ok":true}'
    assert backend.delete("users/u1/abc.document.json") is True
    with pytest.raises(FileNotFoundError):
        backend.get_bytes("users/u1/abc.document.json")
