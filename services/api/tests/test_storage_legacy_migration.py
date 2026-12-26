"""Test completi Parte A: inventario read-only, backup verificato e migrazione idempotente legacy."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from formazione_api.account.db import inizializza_db, open_db, resolve_db_path
from formazione_api.main import create_app
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend, SupabaseStorageBackend
from formazione_api.storage_index import registra_oggetto
from formazione_api.storage_legacy_migration import (
    build_legacy_inventory,
    create_verified_backup,
    migrate_legacy_storage,
    verify_backup_manifest,
)

SUPABASE_URL = "https://legacy-mig.medulla.test"
JWT_SECRET = "segreto-jwt-legacy-migration-32-chars!!"
USER_A = "aaaaaaaa-1111-4111-8111-111111111111"
USER_B = "bbbbbbbb-2222-4222-8222-222222222222"


def _jwt(uid: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def _seed_legacy_files(root: Path) -> dict[str, str]:
    """Popola file locali legacy realistici per account A e B (doc, estrazione, bozza, corso, gamification)."""
    doc_a = "1" * 32
    ext_a = "2" * 32
    doc_b = "3" * 32

    dir_a = root / "utenti" / USER_A
    dir_b = root / "utenti" / USER_B
    dir_a.mkdir(parents=True, exist_ok=True)
    dir_b.mkdir(parents=True, exist_ok=True)

    (dir_a / f"{doc_a}.source").write_bytes(b"TESTO SEGRETO UTENTE A NON DEVE APPARIRE NEI LOG")
    (dir_a / f"{doc_a}.document.json").write_text(
        json.dumps({"id": doc_a, "name": "manuale_a.txt", "kind": "text", "pageCount": 1}),
        encoding="utf-8",
    )
    (dir_a / f"{ext_a}.extraction.json").write_text(
        json.dumps({"id": ext_a, "documentId": doc_a, "status": "ready", "blocks": [{"id": "b1", "text": "A"}]}),
        encoding="utf-8",
    )
    (dir_a / f"{ext_a}.course.json").write_text(
        json.dumps({"id": ext_a, "extractionId": ext_a, "status": "published", "course": {"title": "Corso A"}}),
        encoding="utf-8",
    )
    (dir_a / f"{ext_a}.gamification.json").write_text(
        json.dumps({"schemaVersion": 1, "extractionId": ext_a, "xp": 120, "livello": 2}),
        encoding="utf-8",
    )

    (dir_b / f"{doc_b}.source").write_bytes(b"CONTENUTO UTENTE B")
    (dir_b / f"{doc_b}.document.json").write_text(
        json.dumps({"id": doc_b, "name": "manuale_b.txt", "kind": "text", "pageCount": 1}),
        encoding="utf-8",
    )
    return {"doc_a": doc_a, "ext_a": ext_a, "doc_b": doc_b}


def test_a1_inventario_read_only_classificazioni_anomalie_e_zero_contenuti(tmp_path: Path):
    data_dir = tmp_path / "render_data"
    data_dir.mkdir()
    inizializza_db(resolve_db_path(data_dir))
    ids = _seed_legacy_files(data_dir)

    # Aggiungi un file anomalo e un JSON illeggibile
    (data_dir / "utenti" / USER_A / "nome_inatteso.bin").write_bytes(b"xyz")
    bad_id = "9" * 32
    (data_dir / "utenti" / USER_A / f"{bad_id}.document.json").write_text("{json rotto", encoding="utf-8")

    # Simula un oggetto MATCH, un CONFLICT e un REMOTE_ONLY in storage_oggetti
    doc_b_bytes = (data_dir / "utenti" / USER_B / f"{ids['doc_b']}.source").read_bytes()
    registra_oggetto(
        data_dir,
        object_key=f"users/{USER_B}/{ids['doc_b']}.source",
        user_id=USER_B,
        resource_id=ids["doc_b"],
        suffix="source",
        size_bytes=len(doc_b_bytes),
        sha256=hashlib.sha256(doc_b_bytes).hexdigest(),
    )
    registra_oggetto(
        data_dir,
        object_key=f"users/{USER_B}/{ids['doc_b']}.document.json",
        user_id=USER_B,
        resource_id=ids["doc_b"],
        suffix="document.json",
        size_bytes=10,
        sha256="0" * 64,  # diverso -> CONFLICT
    )
    registra_oggetto(
        data_dir,
        object_key=f"users/{USER_B}/{'f' * 32}.source",
        user_id=USER_B,
        resource_id="f" * 32,
        suffix="source",
        size_bytes=5,
        sha256="1" * 64,  # solo remoto -> REMOTE_ONLY
    )

    inv = build_legacy_inventory(data_dir)
    assert inv["counts"]["MATCH"] == 1
    assert inv["counts"]["CONFLICT"] == 1
    assert inv["counts"]["REMOTE_ONLY"] == 1
    assert inv["counts"]["LOCAL_ONLY"] >= 5
    anom_types = {a["type"] for a in inv["anomalies"]}
    assert "unexpected_name" in anom_types
    assert "unreadable_json" in anom_types
    # Nessun contenuto del documento presente nell'inventario
    dumped = json.dumps(inv)
    assert "TESTO SEGRETO UTENTE A" not in dumped
    assert "CONTENUTO UTENTE B" not in dumped


def test_a2_a3_a4_backup_blocco_senza_backup_migrazione_idempotente_e_isolamento_ab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    data_dir = tmp_path / "render_data"
    backup_dir = tmp_path / "backup_esterno"
    data_dir.mkdir()
    inizializza_db(resolve_db_path(data_dir))
    ids = _seed_legacy_files(data_dir)
    remote = InMemoryStorageBackend()

    # 1. Senza backup -> BLOCKED e zero scritture
    blocked = migrate_legacy_storage(data_dir, backend=remote, backup_dir=None, dry_run=False, allow_non_supabase=True)
    assert blocked["status"] == "BLOCKED" and "BACKUP_NOT_VERIFIED" in blocked["reason"]
    assert len(remote._objects) == 0

    # 2. Dry-run -> PASS con elenco pianificato ma zero scritture
    dry = migrate_legacy_storage(data_dir, backend=remote, dry_run=True, allow_non_supabase=True)
    assert dry["status"] == "PASS" and dry["dry_run"] is True
    assert len(dry["planned_migrations"]) == 7
    assert len(remote._objects) == 0

    # 3. Backup verificato fuori da data_dir
    bkp = create_verified_backup(data_dir, backup_dir)
    assert bkp["verified"] is True and bkp["file_count"] == 7
    ok_bkp, _, _ = verify_backup_manifest(backup_dir)
    assert ok_bkp is True

    # Bucket Supabase diverso da medulla-storage -> BLOCKED
    bad_sb = SupabaseStorageBackend(supabase_url=SUPABASE_URL, service_role_key="k", bucket="altro-bucket")
    res_bad_bucket = migrate_legacy_storage(data_dir, backend=bad_sb, backup_dir=backup_dir, dry_run=False)
    assert res_bad_bucket["status"] == "BLOCKED" and "INVALID_BUCKET" in res_bad_bucket["reason"]

    # 4. Migrazione reale idempotente verso backend remoto simulato
    res1 = migrate_legacy_storage(data_dir, backend=remote, backup_dir=backup_dir, dry_run=False, allow_non_supabase=True)
    assert res1["status"] == "PASS"
    assert len(res1["migrated"]) == 7
    assert res1["conflicts"] == []

    # 5. Seconda esecuzione -> 100% idempotente (0 nuovi trasferimenti, 7 already_present)
    res2 = migrate_legacy_storage(data_dir, backend=remote, backup_dir=backup_dir, dry_run=False, allow_non_supabase=True)
    assert res2["status"] == "PASS"
    assert len(res2["migrated"]) == 0
    assert len(res2["already_present"]) == 7

    # 6. Originali locali e backup ancora presenti e integri
    assert (data_dir / "utenti" / USER_A / f"{ids['doc_a']}.source").exists()
    ok_after, _, _ = verify_backup_manifest(backup_dir)
    assert ok_after is True

    # 7. Verifica post-migrazione A/B via API: A legge i suoi, B riceve 404 sulle risorse di A
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(data_dir)
    app.state.store = Store(data_dir, backend=remote)
    client = TestClient(app)
    h_a = {"Authorization": f"Bearer {_jwt(USER_A, 'a@medulla.test')}"}
    h_b = {"Authorization": f"Bearer {_jwt(USER_B, 'b@medulla.test')}"}
    assert client.get("/me", headers=h_a).status_code == 200
    assert client.get("/me", headers=h_b).status_code == 200

    # A accede alla propria estrazione/gamification migrata; B riceve 404 su risorse di A
    assert app.state.store.per_utente(USER_A).read_bytes(ids["doc_a"], "source") == b"TESTO SEGRETO UTENTE A NON DEVE APPARIRE NEI LOG"
    assert app.state.store.per_utente(USER_B).read_bytes(ids["doc_b"], "source") == b"CONTENUTO UTENTE B"
    assert client.get(f"/documents/{ids['doc_a']}", headers=h_b).status_code == 404
    assert client.delete(f"/documents/{ids['doc_a']}", headers=h_b).status_code == 404


def test_a3_conflitto_non_viene_mai_sovrascritto(tmp_path: Path):
    data_dir = tmp_path / "render_conflict"
    backup_dir = tmp_path / "bkp_conflict"
    data_dir.mkdir()
    inizializza_db(resolve_db_path(data_dir))
    ids = _seed_legacy_files(data_dir)
    create_verified_backup(data_dir, backup_dir)

    remote = InMemoryStorageBackend()
    key = f"users/{USER_A}/{ids['doc_a']}.source"
    remote.put_bytes(key, b"VERSIONE REMOTA ESISTENTE")
    registra_oggetto(
        data_dir,
        object_key=key,
        user_id=USER_A,
        resource_id=ids["doc_a"],
        suffix="source",
        size_bytes=25,
        sha256=hashlib.sha256(b"VERSIONE REMOTA ESISTENTE").hexdigest(),
    )

    res = migrate_legacy_storage(data_dir, backend=remote, backup_dir=backup_dir, dry_run=False, allow_non_supabase=True)
    assert res["status"] == "BLOCKED" and res["reason"] == "CONFLICTS_DETECTED"
    assert key in res["conflicts"]
    assert remote.get_bytes(key) == b"VERSIONE REMOTA ESISTENTE"
