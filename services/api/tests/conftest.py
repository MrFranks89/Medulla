"""Impostazioni comuni e guardia anti-rete / anti-chiavi reali dei test del server.

Il file .env del server (services/api/.env) può contenere le chiavi vere dell'operatore: i test non
devono mai leggerlo né scriverlo, né ereditare chiavi reali `*_API_KEY` dall'ambiente host, né
aprire connessioni di rete verso destinazioni esterne (non loopback).
"""
from __future__ import annotations

import ipaddress
import os
import socket
import tempfile
from pathlib import Path
from typing import Any

import pytest

os.environ['FORMAZIONE_ENV_FILE'] = str(Path(tempfile.gettempdir()) / 'formazione-test' / 'env-dei-test-inesistente')
os.environ.setdefault('AUTH_REQUIRED', 'false')

# Variabili sensibili o di provider reale da neutralizzare all'avvio e prima di ogni test.
_PROVIDER_ENV_KEYS = (
    'GENERATION_PROVIDER',
    'VALIDATION_PROVIDER',
    'OPENAI_BASE_URL',
    'GENERATION_MODEL',
    'VALIDATION_MODEL',
    'TRANSCRIPTION_PROVIDER',
    'EMAIL_PROVIDER',
    'RESEND_API_KEY',
    'SMTP_HOST',
    'SMTP_PASSWORD',
    'SUPABASE_SERVICE_ROLE_KEY',
)


def _strip_real_provider_env() -> None:
    """Rimuove le variabili `*_API_KEY` e di provider reale ereditate dall'ambiente di sistema."""
    for key in list(os.environ.keys()):
        upper = key.upper()
        if upper.endswith('_API_KEY') or upper in _PROVIDER_ENV_KEYS:
            os.environ.pop(key, None)


_strip_real_provider_env()


class ExternalNetworkBlockedError(RuntimeError):
    """Sollevata dalla guardia anti-rete quando un test tenta di contattare un host esterno."""


def _is_loopback_host(host: Any) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        try:
            host = host.decode('ascii', errors='ignore')
        except Exception:
            return False
    h = str(host).strip().lower()
    if h in ('', 'localhost', '127.0.0.1', '::1', '0.0.0.0'):
        return True
    if h.startswith('127.'):
        return True
    try:
        ip = ipaddress.ip_address(h.strip('[]'))
        return ip.is_loopback
    except ValueError:
        return False


def _extract_host(address: Any) -> Any:
    if isinstance(address, tuple) and address:
        return address[0]
    return address


_ORIG_SOCKET_CONNECT = socket.socket.connect
_ORIG_SOCKET_CONNECT_EX = socket.socket.connect_ex
_ORIG_CREATE_CONNECTION = socket.create_connection
_ORIG_GETADDRINFO = socket.getaddrinfo


def _guarded_connect(self: socket.socket, address: Any):
    if getattr(self, 'family', None) in (socket.AF_INET, socket.AF_INET6):
        host = _extract_host(address)
        if not _is_loopback_host(host):
            raise ExternalNetworkBlockedError(
                f"GUARDIA ANTI-RETE TEST: connessione esterna bloccata verso {address!r}."
            )
    return _ORIG_SOCKET_CONNECT(self, address)


def _guarded_connect_ex(self: socket.socket, address: Any):
    if getattr(self, 'family', None) in (socket.AF_INET, socket.AF_INET6):
        host = _extract_host(address)
        if not _is_loopback_host(host):
            raise ExternalNetworkBlockedError(
                f"GUARDIA ANTI-RETE TEST: connessione esterna bloccata verso {address!r}."
            )
    return _ORIG_SOCKET_CONNECT_EX(self, address)


def _guarded_create_connection(address: tuple[Any, Any], *args: Any, **kwargs: Any):
    host = _extract_host(address)
    if not _is_loopback_host(host):
        raise ExternalNetworkBlockedError(
            f"GUARDIA ANTI-RETE TEST: create_connection esterna bloccata verso {address!r}."
        )
    return _ORIG_CREATE_CONNECTION(address, *args, **kwargs)


def _guarded_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any):
    if not _is_loopback_host(host):
        raise ExternalNetworkBlockedError(
            f"GUARDIA ANTI-RETE TEST: risoluzione DNS/rete esterna bloccata verso {host!r}:{port!r}."
        )
    return _ORIG_GETADDRINFO(host, port, *args, **kwargs)


# Attiva la guardia anti-rete a livello di processo per l'intera sessione pytest.
socket.socket.connect = _guarded_connect  # type: ignore[assignment]
socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[assignment]
socket.create_connection = _guarded_create_connection  # type: ignore[assignment]
socket.getaddrinfo = _guarded_getaddrinfo  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def _guardia_env_senza_chiavi_reali(monkeypatch: pytest.MonkeyPatch):
    """Neutralizza per ogni test le eventuali chiavi *_API_KEY o provider reali ereditati."""
    for key in list(os.environ.keys()):
        upper = key.upper()
        if upper.endswith('_API_KEY') or upper in _PROVIDER_ENV_KEYS:
            monkeypatch.delenv(key, raising=False)
    yield
