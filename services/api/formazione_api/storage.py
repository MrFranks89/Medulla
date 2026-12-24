"""Store persistente per documenti, estrazioni, anteprime, bozze e corsi con isolamento per utente."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any
from uuid import uuid4

from .account.config import is_auth_required
from .account.percorsi import radice_utente
from .storage_backend import LocalStorageBackend, StorageBackend, create_storage_backend
from .storage_cache import LocalMaterializeCache
from .storage_index import (
    elenca_oggetti_utente,
    elimina_oggetto,
    elimina_risorsa_utente,
    elimina_tutti_oggetti_utente,
    ottieni_oggetto,
    registra_oggetto,
)

_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_SUFFIX_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class Store:
    def __init__(
        self,
        root: Path | str,
        user_id: str = "local",
        backend: StorageBackend | None = None,
        cache: LocalMaterializeCache | None = None,
    ):
        self.base_root = Path(root)
        self.user_id = user_id
        self.root = radice_utente(user_id, self.base_root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.backend: StorageBackend = backend or create_storage_backend(self.base_root)
        self.cache: LocalMaterializeCache = cache or LocalMaterializeCache()

    def per_utente(self, user_id: str) -> "Store":
        return Store(self.base_root, user_id=user_id, backend=self.backend, cache=self.cache)

    def new_id(self) -> str:
        return uuid4().hex

    def _validate(self, identifier: str, suffix: str) -> None:
        if not isinstance(identifier, str) or not _ID_RE.fullmatch(identifier):
            raise FileNotFoundError(identifier)
        if not isinstance(suffix, str) or not _SUFFIX_RE.fullmatch(suffix) or ".." in suffix:
            raise FileNotFoundError(suffix)

    def object_key(self, identifier: str, suffix: str) -> str:
        self._validate(identifier, suffix)
        if self.user_id == "local":
            return f"local/{identifier}.{suffix}"
        return f"users/{self.user_id}/{identifier}.{suffix}"

    def _index_enabled(self) -> bool:
        return self.backend.is_remote or is_auth_required()

    def path(self, identifier: str, suffix: str) -> Path:
        self._validate(identifier, suffix)
        return self.root / f"{identifier}.{suffix}"

    def _write_local_atomic(self, target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    def save_bytes(
        self,
        identifier: str,
        suffix: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        kind: str | None = None,
        document_id: str | None = None,
        nome_file: str | None = None,
    ) -> str:
        key = self.object_key(identifier, suffix)
        local_path = self.path(identifier, suffix)
        digest = hashlib.sha256(data).hexdigest()

        if self.backend.is_remote:
            self.backend.put_bytes(key, data, content_type=content_type)
            self.cache.invalidate(user_id=self.user_id, identifier=identifier, suffix=suffix)
        try:
            self._write_local_atomic(local_path, data)
            if self._index_enabled():
                registra_oggetto(
                    self.base_root,
                    object_key=key,
                    user_id=self.user_id,
                    resource_id=identifier,
                    suffix=suffix,
                    size_bytes=len(data),
                    sha256=digest,
                    kind=kind,
                    document_id=document_id,
                    nome_file=nome_file,
                )
        except Exception:
            # Compensazione atomica: evita blob o metadati orfani su scrittura parziale.
            if self.backend.is_remote:
                try:
                    self.backend.delete(key)
                except Exception:
                    pass
            local_path.unlink(missing_ok=True)
            raise
        return key

    def save(
        self,
        identifier: str,
        suffix: str,
        data: Any,
        *,
        kind: str | None = None,
        document_id: str | None = None,
        nome_file: str | None = None,
    ) -> str:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        inferred_kind = kind or (data.get("kind") if isinstance(data, dict) else None)
        inferred_doc = document_id or (data.get("documentId") if isinstance(data, dict) else None)
        inferred_name = nome_file or (data.get("name") if isinstance(data, dict) else None)
        return self.save_bytes(
            identifier,
            suffix,
            raw,
            content_type="application/json",
            kind=inferred_kind,
            document_id=inferred_doc,
            nome_file=inferred_name,
        )

    def _verifica_proprieta(self, key: str) -> None:
        if not self._index_enabled():
            return
        meta = ottieni_oggetto(self.base_root, object_key=key, user_id=self.user_id)
        if meta is None and self.backend.is_remote:
            raise FileNotFoundError(key)

    def read_bytes(self, identifier: str, suffix: str) -> bytes:
        key = self.object_key(identifier, suffix)
        local_path = self.path(identifier, suffix)
        if self.backend.is_remote:
            self._verifica_proprieta(key)
            if local_path.exists():
                return local_path.read_bytes()
            data = self.backend.get_bytes(key)
            self._write_local_atomic(local_path, data)
            return data
        if not local_path.exists():
            raise FileNotFoundError(str(local_path))
        return local_path.read_bytes()

    def materialize_path(self, identifier: str, suffix: str) -> Path:
        """Garantisce che il file esista localmente usando cache LRU/TTL isolata per utente/versione (M6)."""
        local_path = self.path(identifier, suffix)
        if not self.backend.is_remote:
            if not local_path.exists():
                self.read_bytes(identifier, suffix)
            return local_path

        key = self.object_key(identifier, suffix)
        meta = ottieni_oggetto(self.base_root, object_key=key, user_id=self.user_id)
        if meta is None:
            self.cache.invalidate(user_id=self.user_id, identifier=identifier, suffix=suffix)
            raise FileNotFoundError(key)
        version = str(meta.get("sha256") or "")
        cached = self.cache.get(
            user_id=self.user_id,
            identifier=identifier,
            suffix=suffix,
            version=version,
        )
        if cached is not None:
            return cached
        data = self.backend.get_bytes(key)
        return self.cache.put(
            user_id=self.user_id,
            identifier=identifier,
            suffix=suffix,
            version=version,
            data=data,
            target_path=local_path,
        )

    def exists(self, identifier: str, suffix: str) -> bool:
        try:
            key = self.object_key(identifier, suffix)
        except FileNotFoundError:
            return False
        if self.backend.is_remote:
            if ottieni_oggetto(self.base_root, object_key=key, user_id=self.user_id) is None:
                return False
            return self.path(identifier, suffix).exists() or self.backend.exists(key)
        return self.path(identifier, suffix).exists()

    def read(self, identifier: str, suffix: str) -> Any:
        return json.loads(self.read_bytes(identifier, suffix).decode("utf-8"))

    def load(self, identifier: str, suffix: str) -> Any | None:
        try:
            return self.read(identifier, suffix)
        except (FileNotFoundError, ValueError, OSError):
            return None

    def delete(self, identifier: str, suffix: str) -> bool:
        key = self.object_key(identifier, suffix)
        local_path = self.path(identifier, suffix)
        removed = False
        if self._index_enabled():
            removed = elimina_oggetto(self.base_root, object_key=key, user_id=self.user_id) or removed
        if self.backend.is_remote:
            self.cache.invalidate(user_id=self.user_id, identifier=identifier, suffix=suffix)
            removed = self.backend.delete(key) or removed
        if local_path.exists():
            local_path.unlink(missing_ok=True)
            removed = True
        return removed

    def delete_resource(self, identifier: str) -> list[str]:
        """Rimuove tutti gli oggetti locali, remoti e metadati legati a `identifier` per l'utente."""
        self._validate(identifier, "source")
        keys_removed: list[str] = []
        if self._index_enabled():
            keys_removed = elimina_risorsa_utente(
                self.base_root,
                resource_id=identifier,
                user_id=self.user_id,
            )
        if self.backend.is_remote:
            self.cache.invalidate(user_id=self.user_id, identifier=identifier)
            for key in keys_removed:
                self.backend.delete(key)
            prefix = f"local/{identifier}." if self.user_id == "local" else f"users/{self.user_id}/{identifier}."
            for key in self.backend.list_keys(prefix):
                if key not in keys_removed:
                    self.backend.delete(key)
                    keys_removed.append(key)
        for f in self.root.glob(f"{identifier}.*"):
            f.unlink(missing_ok=True)
        return keys_removed

    def list_resources(self, suffix: str) -> list[str]:
        """Elenca gli ID risorsa posseduti dall'utente con un dato suffisso (es. 'document.json')."""
        ids: list[str] = []
        seen: set[str] = set()
        if self._index_enabled():
            for row in elenca_oggetti_utente(self.base_root, user_id=self.user_id, suffix=suffix):
                rid = row["resource_id"]
                if rid not in seen:
                    seen.add(rid)
                    ids.append(rid)
        if not self.backend.is_remote and self.root.exists():
            for f in sorted(self.root.glob(f"*.{suffix}"), key=lambda p: p.stat().st_mtime, reverse=True):
                rid = f.name[: -(len(suffix) + 1)]
                if _ID_RE.fullmatch(rid) and rid not in seen:
                    seen.add(rid)
                    ids.append(rid)
        return ids

    def delete_all_user_data(self) -> None:
        """Elimina tutti i dati dell'utente corrente (metadati, backend remoto e cartella locale)."""
        if self._index_enabled():
            keys = elimina_tutti_oggetti_utente(self.base_root, user_id=self.user_id)
            if self.backend.is_remote:
                for key in keys:
                    self.backend.delete(key)
        if self.root.exists() and self.root != self.base_root:
            shutil.rmtree(self.root, ignore_errors=True)


def get_user_store(request: Any, utente: Any = None) -> Store:
    store: Store = getattr(getattr(request, "app", None), "state", request).store
    if utente is None:
        utente = getattr(getattr(request, "state", None), "utente", None)
    if is_auth_required() and utente and getattr(utente, "user_id", None) != "local":
        return store.per_utente(utente.user_id)
    return store
