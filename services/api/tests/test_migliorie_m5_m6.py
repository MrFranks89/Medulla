"""Test automatici per M5 (Storage GC con dry-run/audit) e M6 (Cache LRU/TTL per materialize_path)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import time
import uuid

import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend
from formazione_api.storage_cache import LocalMaterializeCache
from formazione_api.storage_gc import esegui_gc_storage


# ---------------------------------------------------------------------------
# M5: Storage GC (orfani vecchi, recenti, referenziati, in uso, multi-utente)
# ---------------------------------------------------------------------------


def test_m5_gc_storage_dry_run_esecuzione_protezioni_e_multi_utente(tmp_path):
    now_ts = time.time()
    old_ts = now_ts - 7200  # 2 ore fa (> min_age 3600)
    recent_ts = now_ts - 60  # 1 minuto fa (< min_age 3600)

    id_ref = "a" * 32
    id_orphan_old = "b" * 32
    id_orphan_recent = "c" * 32
    id_in_use = "d" * 32

    # Utente A
    u_a = str(uuid.uuid4())
    dir_a = tmp_path / "utenti" / u_a
    dir_a.mkdir(parents=True)
    # 1. File referenziato (ha document.json) -> NON deve mai essere rimosso
    (dir_a / f"{id_ref}.document.json").write_text("{}", encoding="utf-8")
    p_ref = dir_a / f"{id_ref}.preview.p1.png"
    p_ref.write_bytes(b"PNG_REF")
    os.utime(p_ref, (old_ts, old_ts))

    # 2. File orfano vecchio (preview + tmp) -> DEVE essere rimosso
    p_old = dir_a / f"{id_orphan_old}.preview.p1.png"
    p_old.write_bytes(b"PNG_OLD_ORPHAN")
    os.utime(p_old, (old_ts, old_ts))
    p_tmp = dir_a / f"{id_orphan_old}.source.1234.tmp"
    p_tmp.write_bytes(b"TMP")
    os.utime(p_tmp, (old_ts, old_ts))

    # 3. File orfano recente -> protetto da min_age_seconds
    p_rec = dir_a / f"{id_orphan_recent}.preview.p1.png"
    p_rec.write_bytes(b"PNG_RECENT")
    os.utime(p_rec, (recent_ts, recent_ts))

    # 4. File legato a lease attivo -> protetto
    p_use = dir_a / f"{id_in_use}.preview.p1.png"
    p_use.write_bytes(b"PNG_IN_USE")
    os.utime(p_use, (old_ts, old_ts))
    conn = open_db(resolve_db_path(tmp_path))
    applica_migrazioni(conn)
    future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    with db_transaction(conn):
        conn.execute(
            """
            INSERT INTO generazione_lease (lease_key, owner_token, user_id, extraction_id, stato, creato_il, scade_il)
            VALUES ('extraction:u:d', 'tok', ?, ?, 'running', ?, ?)
            """,
            (u_a, id_in_use, future, future),
        )
    conn.close()

    # Dry-run: elenca solo i 2 candidati vecchi orfani, non cancella nulla
    dry = esegui_gc_storage(tmp_path, min_age_seconds=3600, dry_run=True, now_epoch=now_ts)
    assert dry["dry_run"] is True
    assert dry["candidate_count"] == 2
    assert dry["deleted_count"] == 0
    assert dry["total_bytes_reclaimable"] == len(b"PNG_OLD_ORPHAN") + len(b"TMP")
    assert p_old.exists() and p_tmp.exists()

    # Esecuzione reale: rimuove solo p_old e p_tmp, lascia intatti tutti gli altri
    exe = esegui_gc_storage(tmp_path, min_age_seconds=3600, dry_run=False, now_epoch=now_ts)
    assert exe["deleted_count"] == 2
    assert exe["reclaimed_bytes"] == len(b"PNG_OLD_ORPHAN") + len(b"TMP")
    assert not p_old.exists() and not p_tmp.exists()
    assert p_ref.exists() and p_rec.exists() and p_use.exists()


# ---------------------------------------------------------------------------
# M6: Cache LRU/TTL per materialize_path (hit, miss, TTL, eviction, invalidazione, isolamento)
# ---------------------------------------------------------------------------


def test_m6_cache_lru_ttl_eviction_invalidazione_e_isolamento_utente(tmp_path):
    class CountingBackend(InMemoryStorageBackend):
        def __init__(self):
            super().__init__()
            self.get_calls = 0

        def get_bytes(self, key: str) -> bytes:
            self.get_calls += 1
            return super().get_bytes(key)

    backend = CountingBackend()
    cache = LocalMaterializeCache(max_items=2, max_bytes=1024, ttl_seconds=60.0)
    root_store = Store(tmp_path, backend=backend, cache=cache)

    u_a = str(uuid.uuid4())
    u_b = str(uuid.uuid4())
    store_a = root_store.per_utente(u_a)
    store_b = root_store.per_utente(u_b)

    id1, id2, id3 = "1" * 32, "2" * 32, "3" * 32
    store_a.save_bytes(id1, "source", b"DATA_A_1")
    store_a.save_bytes(id2, "source", b"DATA_A_2")
    store_a.save_bytes(id3, "source", b"DATA_A_3")
    store_b.save_bytes(id1, "source", b"DATA_B_1")

    # 1. Miss -> Hit (nessuna seconda lettura remota)
    p1 = store_a.materialize_path(id1, "source")
    assert p1.read_bytes() == b"DATA_A_1"
    calls_after_miss = backend.get_calls
    p1_hit = store_a.materialize_path(id1, "source")
    assert p1_hit == p1 and backend.get_calls == calls_after_miss

    # 2. Isolamento utente: stesso identifier id1 per utente B legge i dati di B, mai di A!
    pb = store_b.materialize_path(id1, "source")
    assert pb.read_bytes() == b"DATA_B_1"
    assert pb != p1

    # 3. Eviction LRU (max_items=2): aggiungendo id2 viene evitto il meno recente
    store_a.materialize_path(id2, "source")
    assert cache.stats()["items"] <= 2

    # 4. Invalidazione su eliminazione: risorsa rimossa non è più servibile dalla cache!
    store_a.delete_resource(id2)
    with pytest.raises(FileNotFoundError):
        store_a.materialize_path(id2, "source")

    # 5. TTL scaduto + concorrenza
    short_cache = LocalMaterializeCache(max_items=10, ttl_seconds=0.05)
    t_path = tmp_path / "ttl_test.bin"
    short_cache.put(user_id=u_a, identifier=id1, suffix="source", version="v1", data=b"X", target_path=t_path, now=100.0)
    assert short_cache.get(user_id=u_a, identifier=id1, suffix="source", version="v1", now=100.02) == t_path
    assert short_cache.get(user_id=u_a, identifier=id1, suffix="source", version="v1", now=100.2) is None

    def _concurrent_put(i: int) -> bytes:
        p = short_cache.put(
            user_id=u_a,
            identifier=id3,
            suffix="source",
            version=f"v{i}",
            data=f"PAYLOAD_{i}".encode(),
            target_path=tmp_path / f"conc_{i}.bin",
        )
        return p.read_bytes()

    with ThreadPoolExecutor(max_workers=4) as pool:
        outs = list(pool.map(_concurrent_put, range(4)))
    assert len(outs) == 4
