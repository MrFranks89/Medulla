"""Test automatici per M8 (paginazione stabile, ricerca, isolamento utente e aggiornamento dopo eliminazione)."""
from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
import jwt

from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-m8.supabase.co"
JWT_SECRET = "segreto_jwt_m8_materiali_paginati_2026!!"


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


def test_m8_paginazione_stabile_ricerca_isolamento_e_eliminazione(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(str(tmp_path))
    client = TestClient(app)

    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    h_a = {"Authorization": f"Bearer {_jwt(uid_a, 'a.m8@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(uid_b, 'b.m8@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200

    store_a = app.state.store.per_utente(uid_a)
    store_b = app.state.store.per_utente(uid_b)

    # 7 documenti per utente A (> 2 pagine con limit=3) + 2 documenti per utente B
    ids_a = []
    for i in range(1, 8):
        did = store_a.new_id()
        ids_a.append(did)
        store_a.save(
            did,
            "document.json",
            {"id": did, "name": f"Manuale_{i:02d}.pdf" if i % 2 else f"Appunti_{i:02d}.txt", "kind": "pdf" if i % 2 else "txt", "pageCount": i},
        )
    for i in range(2):
        did = store_b.new_id()
        store_b.save(did, "document.json", {"id": did, "name": f"PrivatoB_{i}.pdf", "kind": "pdf", "pageCount": 2})

    # 1. Paginazione su 3 pagine (limit=3): nessun duplicato, nessun elemento mancante
    p1 = client.get("/account/materials?limit=3&offset=0", headers=h_a).json()
    p2 = client.get("/account/materials?limit=3&offset=3", headers=h_a).json()
    p3 = client.get("/account/materials?limit=3&offset=6", headers=h_a).json()
    assert p1["total"] == 7 and p1["hasMore"] is True and len(p1["materials"]) == 3
    assert p2["hasMore"] is True and len(p2["materials"]) == 3
    assert p3["hasMore"] is False and len(p3["materials"]) == 1

    collected = [m["documentId"] for m in p1["materials"] + p2["materials"] + p3["materials"]]
    assert len(collected) == 7 and len(set(collected)) == 7
    assert set(collected) == set(ids_a)

    # 2. Ricerca per nome e stato vuoto
    r_q = client.get("/account/materials?q=Appunti", headers=h_a).json()
    assert r_q["total"] == 3 and all("Appunti" in m["name"] for m in r_q["materials"])
    r_empty = client.get("/account/materials?q=InesistenteXYZ", headers=h_a).json()
    assert r_empty["total"] == 0 and r_empty["materials"] == []

    # 3. Isolamento utente: utente B non vede i documenti di A e viceversa
    r_b = client.get("/account/materials?q=Manuale", headers=h_b).json()
    assert r_b["total"] == 0
    assert client.get("/account/materials", headers=h_b).json()["total"] == 2

    # 4. Aggiornamento coerente dopo eliminazione
    assert client.delete(f"/documents/{ids_a[0]}", headers=h_a).status_code == 204
    assert client.get("/account/materials?limit=3&offset=0", headers=h_a).json()["total"] == 6
