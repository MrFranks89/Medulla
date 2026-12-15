"""Pool thread-safe di connessioni PostgreSQL (psycopg v3) con credenziali solo da env."""
from __future__ import annotations

import os
import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse


@dataclass(frozen=True)
class PostgresConfig:
    host: str
    port: int
    database: str
    user: str
    password: str
    sslmode: str = "require"
    pool_size: int = 5


def _parse_pool_size() -> int:
    raw = os.getenv("POSTGRES_POOL_SIZE", "5").strip() or "5"
    try:
        return max(1, int(raw))
    except ValueError as exc:
        raise RuntimeError(f"POSTGRES_POOL_SIZE non valida: {raw!r}") from exc


def read_postgres_config(database_override: str | None = None) -> PostgresConfig:
    """Legge la configurazione PostgreSQL solo da env (DATABASE_URL o POSTGRES_*)."""
    pool_size = _parse_pool_size()
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        parsed = urlparse(db_url)
        if parsed.scheme.lower() not in {"postgresql", "postgres"}:
            raise RuntimeError("DATABASE_URL non valida: schema atteso postgresql:// o postgres://.")
        host = (parsed.hostname or "").strip()
        if not host:
            raise RuntimeError("DATABASE_URL non valida: host mancante.")
        try:
            port = int(parsed.port or 5432)
        except ValueError as exc:
            raise RuntimeError("DATABASE_URL non valida: porta non numerica.") from exc
        database = (database_override or parsed.path.lstrip("/") or "postgres").strip()
        user = unquote(parsed.username or "postgres")
        password = unquote(parsed.password or "")
        qs = parse_qs(parsed.query)
        sslmode = (
            (qs.get("sslmode", [""])[0] or os.getenv("POSTGRES_SSLMODE", "require")).strip()
            or "require"
        )
        return PostgresConfig(
            host=host,
            port=port,
            database=database,
            user=user,
            password=password,
            sslmode=sslmode,
            pool_size=pool_size,
        )

    host = os.getenv("POSTGRES_HOST", "127.0.0.1").strip() or "127.0.0.1"
    raw_port = os.getenv("POSTGRES_PORT", "5432").strip() or "5432"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"POSTGRES_PORT non valida: {raw_port!r}") from exc
    db_env = os.getenv("POSTGRES_DB") or os.getenv("POSTGRES_DATABASE") or "postgres"
    database = (database_override or db_env).strip()
    user = os.getenv("POSTGRES_USER", "postgres").strip() or "postgres"
    password = os.getenv("POSTGRES_PASSWORD", "")
    sslmode = os.getenv("POSTGRES_SSLMODE", "require").strip() or "require"
    return PostgresConfig(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
        sslmode=sslmode,
        pool_size=pool_size,
    )


def _default_connector(cfg: PostgresConfig) -> Any:
    """Apre una nuova connessione fisica psycopg v3 (dict_row, autocommit, sslmode)."""
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "psycopg non installato: installare psycopg[binary] per usare DB_BACKEND=postgres."
        ) from exc

    return psycopg.connect(
        host=cfg.host,
        port=cfg.port,
        dbname=cfg.database,
        user=cfg.user,
        password=cfg.password,
        sslmode=cfg.sslmode,
        row_factory=dict_row,
        autocommit=True,
        connect_timeout=10,
        prepare_threshold=None,
    )


class PostgresConnectionPool:
    """Pool leggero e thread-safe sopra connessioni PostgreSQL (psycopg v3)."""

    def __init__(
        self,
        config: PostgresConfig,
        connector: Callable[[PostgresConfig], Any] | None = None,
    ):
        self.config = config
        self._connector = connector or _default_connector
        self._idle: queue.LifoQueue[Any] = queue.LifoQueue(maxsize=max(1, config.pool_size))

    def _connect(self) -> Any:
        try:
            return self._connector(self.config)
        except Exception as exc:
            raise RuntimeError(
                f"Connessione PostgreSQL fallita (host={self.config.host}, port={self.config.port}, "
                f"database={self.config.database}, user={self.config.user}, "
                f"sslmode={self.config.sslmode}): {exc.__class__.__name__}"
            ) from exc

    @staticmethod
    def _is_alive(raw: Any) -> bool:
        if getattr(raw, "closed", False):
            return False
        if hasattr(raw, "ping"):
            raw.ping()
            return True
        cur = raw.cursor()
        try:
            cur.execute("SELECT 1")
            cur.fetchone()
        finally:
            if hasattr(cur, "close"):
                cur.close()
        return True

    def acquire(self) -> Any:
        while True:
            try:
                raw = self._idle.get_nowait()
            except queue.Empty:
                return self._connect()
            try:
                if self._is_alive(raw):
                    return raw
            except Exception:
                pass
            try:
                raw.close()
            except Exception:
                pass

    def release(self, raw: Any, *, broken: bool = False) -> None:
        if broken or getattr(raw, "closed", False):
            try:
                raw.close()
            except Exception:
                pass
            return
        try:
            self._idle.put_nowait(raw)
        except queue.Full:
            try:
                raw.close()
            except Exception:
                pass

    def close_all(self) -> None:
        while True:
            try:
                raw = self._idle.get_nowait()
            except queue.Empty:
                break
            try:
                raw.close()
            except Exception:
                pass


_POOLS_LOCK = threading.Lock()
_POOLS: dict[tuple[str, int, str, str, str, int], PostgresConnectionPool] = {}


def get_postgres_pool(
    config: PostgresConfig | None = None,
    connector: Callable[[PostgresConfig], Any] | None = None,
) -> PostgresConnectionPool:
    """Restituisce (o crea) il pool per la configurazione PostgreSQL corrente."""
    cfg = config or read_postgres_config()
    if connector is not None:
        return PostgresConnectionPool(cfg, connector=connector)
    key = (cfg.host, cfg.port, cfg.database, cfg.user, cfg.sslmode, cfg.pool_size)
    with _POOLS_LOCK:
        pool = _POOLS.get(key)
        if pool is None:
            pool = PostgresConnectionPool(cfg)
            _POOLS[key] = pool
        return pool


def reset_postgres_pools() -> None:
    """Chiude e svuota tutti i pool PostgreSQL aperti (chiusura app o test)."""
    with _POOLS_LOCK:
        for pool in _POOLS.values():
            pool.close_all()
        _POOLS.clear()
