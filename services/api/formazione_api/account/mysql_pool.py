"""Pool thread-safe di connessioni MySQL (PyMySQL) con credenziali solo da variabili d'ambiente."""
from __future__ import annotations

import os
import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class MySQLConfig:
    host: str
    port: int
    database: str
    user: str
    password: str
    pool_size: int = 5


def read_mysql_config(database_override: str | None = None) -> MySQLConfig:
    """Legge la configurazione MySQL esclusivamente dalle variabili d'ambiente.

    Supporta sia MYSQL_DB (Ordine 20) sia MYSQL_DATABASE (retrocompatibilità M-05).
    """
    host = os.getenv("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1"
    raw_port = os.getenv("MYSQL_PORT", "3306").strip() or "3306"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"MYSQL_PORT non valida: {raw_port!r}") from exc
    raw_pool = os.getenv("MYSQL_POOL_SIZE", "5").strip() or "5"
    try:
        pool_size = max(1, int(raw_pool))
    except ValueError as exc:
        raise RuntimeError(f"MYSQL_POOL_SIZE non valida: {raw_pool!r}") from exc
    db_env = os.getenv("MYSQL_DB") or os.getenv("MYSQL_DATABASE") or "medulla"
    database = (database_override or db_env).strip()
    user = os.getenv("MYSQL_USER", "medulla").strip()
    password = os.getenv("MYSQL_PASSWORD", "")
    return MySQLConfig(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
        pool_size=pool_size,
    )


def _default_connector(cfg: MySQLConfig) -> Any:
    """Apre una nuova connessione fisica PyMySQL (utf8mb4, DictCursor, autocommit)."""
    try:
        import pymysql
        from pymysql.cursors import DictCursor
    except ImportError as exc:
        raise RuntimeError(
            "PyMySQL non installato: installare PyMySQL per usare DB_BACKEND=mysql."
        ) from exc

    return pymysql.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=cfg.database,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=10,
    )


class MySQLConnectionPool:
    """Pool leggero e thread-safe sopra connessioni PyMySQL."""

    def __init__(
        self,
        config: MySQLConfig,
        connector: Callable[[MySQLConfig], Any] | None = None,
    ):
        self.config = config
        self._connector = connector or _default_connector
        self._idle: queue.LifoQueue[Any] = queue.LifoQueue(maxsize=max(1, config.pool_size))

    def _connect(self) -> Any:
        try:
            return self._connector(self.config)
        except Exception as exc:
            raise RuntimeError(
                f"Connessione MySQL fallita (host={self.config.host}, port={self.config.port}, "
                f"database={self.config.database}, user={self.config.user}): {exc.__class__.__name__}"
            ) from exc

    def acquire(self) -> Any:
        while True:
            try:
                raw = self._idle.get_nowait()
            except queue.Empty:
                return self._connect()
            try:
                if hasattr(raw, "ping"):
                    raw.ping(reconnect=True)
                return raw
            except Exception:
                try:
                    raw.close()
                except Exception:
                    pass

    def release(self, raw: Any, *, broken: bool = False) -> None:
        if broken:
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
_POOLS: dict[tuple[str, int, str, str, int], MySQLConnectionPool] = {}


def get_mysql_pool(
    config: MySQLConfig | None = None,
    connector: Callable[[MySQLConfig], Any] | None = None,
) -> MySQLConnectionPool:
    """Restituisce (o crea) il pool per la configurazione MySQL corrente."""
    cfg = config or read_mysql_config()
    if connector is not None:
        return MySQLConnectionPool(cfg, connector=connector)
    key = (cfg.host, cfg.port, cfg.database, cfg.user, cfg.pool_size)
    with _POOLS_LOCK:
        pool = _POOLS.get(key)
        if pool is None:
            pool = MySQLConnectionPool(cfg)
            _POOLS[key] = pool
        return pool


def reset_mysql_pools() -> None:
    """Chiude e svuota tutti i pool aperti (utile in chiusura o nei test)."""
    with _POOLS_LOCK:
        for pool in _POOLS.values():
            pool.close_all()
        _POOLS.clear()
