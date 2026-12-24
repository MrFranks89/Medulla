"""Backend pluggable di persistenza oggetti: filesystem locale (VPS) e Supabase Storage (Render)."""
from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

import httpx


class StorageBackendError(RuntimeError):
    """Errore operativo del backend di persistenza oggetti."""


class StorageBackend(Protocol):
    """Contratto minimo per persistenza binaria/JSON duratura e portabile."""

    name: str
    is_remote: bool

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> bool: ...
    def list_keys(self, prefix: str) -> list[str]: ...


def _valida_chiave(key: str) -> str:
    norm = key.strip().lstrip("/")
    if not norm or ".." in norm.split("/") or "\\" in norm:
        raise ValueError(f"Chiave storage non valida: {key!r}")
    return norm


class LocalStorageBackend:
    """Persistenza atomica su filesystem persistente (sviluppo locale e futuro VPS)."""

    name = "local"
    is_remote = False

    def __init__(self, base_dir: Path | str):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        norm = _valida_chiave(key)
        target = (self.base_dir / norm).resolve()
        root = self.base_dir.resolve()
        if root not in target.parents and target != root:
            raise ValueError(f"Percorso fuori radice storage: {key!r}")
        return target

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve(key)
        if not target.exists():
            raise FileNotFoundError(key)
        return target.read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).exists()

    def delete(self, key: str) -> bool:
        target = self._resolve(key)
        if not target.exists():
            return False
        target.unlink(missing_ok=True)
        return True

    def list_keys(self, prefix: str) -> list[str]:
        norm = prefix.strip().lstrip("/")
        root = self.base_dir.resolve()
        out: list[str] = []
        if not root.exists():
            return out
        for path in root.rglob("*"):
            if path.is_file() and not path.name.endswith(".tmp"):
                rel = path.relative_to(root).as_posix()
                if not norm or rel.startswith(norm):
                    out.append(rel)
        return sorted(out)


class InMemoryStorageBackend:
    """Backend remoto simulato in memoria per test di riavvio senza rete."""

    name = "memory"
    is_remote = True

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._objects: dict[str, tuple[bytes, str]] = {}

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        norm = _valida_chiave(key)
        with self._lock:
            self._objects[norm] = (bytes(data), content_type)

    def get_bytes(self, key: str) -> bytes:
        norm = _valida_chiave(key)
        with self._lock:
            if norm not in self._objects:
                raise FileNotFoundError(norm)
            return self._objects[norm][0]

    def exists(self, key: str) -> bool:
        norm = _valida_chiave(key)
        with self._lock:
            return norm in self._objects

    def delete(self, key: str) -> bool:
        norm = _valida_chiave(key)
        with self._lock:
            return self._objects.pop(norm, None) is not None

    def list_keys(self, prefix: str) -> list[str]:
        norm = prefix.strip().lstrip("/")
        with self._lock:
            return sorted(k for k in self._objects if not norm or k.startswith(norm))


class SupabaseStorageBackend:
    """Persistenza duratura su Supabase Storage REST API per Render."""

    name = "supabase"
    is_remote = True

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "medulla-storage",
        client: Any = None,
        timeout: float = 30.0,
    ):
        self.base_url = supabase_url.strip().rstrip("/")
        self.service_role_key = service_role_key.strip()
        self.bucket = bucket.strip()
        if not self.base_url or not self.service_role_key or not self.bucket:
            raise StorageBackendError(
                "Configurazione Supabase Storage incompleta: verificare "
                "SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY e SUPABASE_STORAGE_BUCKET."
            )
        self._client = client or httpx.Client(timeout=timeout)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }
        if extra:
            h.update(extra)
        return h

    def _object_url(self, key: str) -> str:
        encoded = quote(_valida_chiave(key), safe="/")
        return f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded}"

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        resp = self._client.post(
            self._object_url(key),
            content=data,
            headers=self._headers({"Content-Type": content_type, "x-upsert": "true"}),
        )
        if resp.status_code not in (200, 201):
            raise StorageBackendError(f"Scrittura Supabase Storage fallita (HTTP {resp.status_code}).")

    def get_bytes(self, key: str) -> bytes:
        resp = self._client.get(self._object_url(key), headers=self._headers())
        if resp.status_code in (400, 404):
            raise FileNotFoundError(key)
        if resp.status_code != 200:
            raise StorageBackendError(f"Lettura Supabase Storage fallita (HTTP {resp.status_code}).")
        return bytes(resp.content)

    def exists(self, key: str) -> bool:
        try:
            self.get_bytes(key)
            return True
        except FileNotFoundError:
            return False

    def delete(self, key: str) -> bool:
        resp = self._client.delete(self._object_url(key), headers=self._headers())
        if resp.status_code in (400, 404):
            return False
        if resp.status_code not in (200, 204):
            raise StorageBackendError(f"Eliminazione Supabase Storage fallita (HTTP {resp.status_code}).")
        return True

    def list_keys(self, prefix: str) -> list[str]:
        norm = prefix.strip().strip("/")
        url = f"{self.base_url}/storage/v1/object/list/{self.bucket}"
        resp = self._client.post(
            url,
            json={"prefix": norm, "limit": 1000, "offset": 0},
            headers=self._headers({"Content-Type": "application/json"}),
        )
        if resp.status_code != 200:
            raise StorageBackendError(f"Elenco Supabase Storage fallito (HTTP {resp.status_code}).")
        items = resp.json()
        if not isinstance(items, list):
            return []
        keys: list[str] = []
        for item in items:
            name = item.get("name") if isinstance(item, dict) else None
            if name:
                keys.append(f"{norm}/{name}" if norm else name)
        return sorted(keys)


def create_storage_backend(base_dir: Path | str) -> StorageBackend:
    """Crea il backend storage configurato da STORAGE_BACKEND ('local' | 'supabase')."""
    mode = os.getenv("STORAGE_BACKEND", "local").strip().lower() or "local"
    if mode == "local":
        return LocalStorageBackend(base_dir)
    if mode == "supabase":
        return SupabaseStorageBackend(
            supabase_url=os.getenv("SUPABASE_URL", ""),
            service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""),
            bucket=os.getenv("SUPABASE_STORAGE_BUCKET", "medulla-storage"),
        )
    raise StorageBackendError(f"STORAGE_BACKEND non valido: {mode!r}. Ammessi: 'local', 'supabase'.")
