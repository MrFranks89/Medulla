"""Cache locale LRU/TTL thread-safe per materialize_path con isolamento utente e scrittura atomica (M6)."""
from __future__ import annotations

from collections import OrderedDict
import os
from pathlib import Path
import threading
import time
import uuid
from dataclasses import dataclass


@dataclass
class _CacheEntry:
    path: Path
    size_bytes: int
    expires_at: float
    user_id: str
    identifier: str
    suffix: str


class LocalMaterializeCache:
    """Cache locale limitata (numero elementi, byte totali, dimensione singola e TTL) con eviction LRU."""

    def __init__(
        self,
        *,
        max_items: int = 128,
        max_bytes: int = 100 * 1024 * 1024,
        max_file_bytes: int = 25 * 1024 * 1024,
        ttl_seconds: float = 1800.0,
    ):
        self.max_items = max(1, int(max_items))
        self.max_bytes = max(1, int(max_bytes))
        self.max_file_bytes = max(1, int(max_file_bytes))
        self.ttl_seconds = max(0.01, float(ttl_seconds))
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[str, str, str, str], _CacheEntry] = OrderedDict()
        self._total_bytes = 0

    def _evict_entry(self, key: tuple[str, str, str, str], *, unlink_file: bool = True) -> None:
        entry = self._entries.pop(key, None)
        if entry is None:
            return
        self._total_bytes = max(0, self._total_bytes - entry.size_bytes)
        if unlink_file:
            try:
                entry.path.unlink(missing_ok=True)
            except OSError:
                pass

    def _purge_expired(self, now: float) -> None:
        expired = [k for k, e in self._entries.items() if e.expires_at <= now]
        for k in expired:
            self._evict_entry(k, unlink_file=True)

    def get(
        self,
        *,
        user_id: str,
        identifier: str,
        suffix: str,
        version: str = "",
        now: float | None = None,
    ) -> Path | None:
        ts = time.monotonic() if now is None else float(now)
        key = (user_id, identifier, suffix, version)
        with self._lock:
            self._purge_expired(ts)
            entry = self._entries.get(key)
            if entry is None:
                return None
            if not entry.path.exists():
                self._evict_entry(key, unlink_file=False)
                return None
            self._entries.move_to_end(key)
            return entry.path

    def put(
        self,
        *,
        user_id: str,
        identifier: str,
        suffix: str,
        version: str,
        data: bytes,
        target_path: Path,
        now: float | None = None,
    ) -> Path:
        """Scrive atomicamente i byte sul disco (zero letture parziali) e registra in cache LRU/TTL."""
        ts = time.monotonic() if now is None else float(now)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = target_path.with_name(f"{target_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, target_path)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

        size = len(data)
        if size > self.max_file_bytes:
            # File troppo grande per la cache permanente: non entra in LRU.
            return target_path

        key = (user_id, identifier, suffix, version)
        with self._lock:
            self._purge_expired(ts)
            if key in self._entries:
                self._evict_entry(key, unlink_file=False)
            # Invalida eventuali versioni precedenti della stessa risorsa per lo stesso utente.
            stale = [
                k for k in self._entries
                if k[0] == user_id and k[1] == identifier and k[2] == suffix and k[3] != version
            ]
            for sk in stale:
                self._evict_entry(sk, unlink_file=False)

            while self._entries and (
                len(self._entries) >= self.max_items or self._total_bytes + size > self.max_bytes
            ):
                oldest_key = next(iter(self._entries))
                self._evict_entry(oldest_key, unlink_file=True)

            self._entries[key] = _CacheEntry(
                path=target_path,
                size_bytes=size,
                expires_at=ts + self.ttl_seconds,
                user_id=user_id,
                identifier=identifier,
                suffix=suffix,
            )
            self._total_bytes += size
        return target_path

    def invalidate(
        self,
        *,
        user_id: str,
        identifier: str | None = None,
        suffix: str | None = None,
    ) -> int:
        with self._lock:
            keys = [
                k for k in self._entries
                if k[0] == user_id
                and (identifier is None or k[1] == identifier)
                and (suffix is None or k[2] == suffix)
            ]
            for k in keys:
                self._evict_entry(k, unlink_file=True)
            return len(keys)

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"items": len(self._entries), "total_bytes": self._total_bytes}
