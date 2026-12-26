"""Client server-side per la rimozione definitiva account su Supabase Auth (service-role)."""
from __future__ import annotations

import os
from typing import Protocol
from urllib.parse import quote

import httpx

from .config import get_supabase_url


class SupabaseAuthAdminError(RuntimeError):
    """Errore sanificato durante operazione amministrativa su Supabase Auth (mai espone chiavi)."""

    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class SupabaseAuthAdminClient(Protocol):
    def delete_user(self, user_id: str) -> None: ...


class HttpSupabaseAuthAdminClient:
    """Elimina un account su Supabase Auth usando SUPABASE_SERVICE_ROLE_KEY solo lato server."""

    def __init__(self, *, timeout_seconds: float = 15.0):
        self._timeout = timeout_seconds

    def delete_user(self, user_id: str) -> None:
        base_url = get_supabase_url().rstrip("/")
        service_key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not base_url or not service_key:
            raise SupabaseAuthAdminError(
                "AUTH_ADMIN_NOT_CONFIGURED",
                "Configurazione server Supabase Auth admin mancante (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY).",
                503,
            )
        endpoint = f"{base_url}/auth/v1/admin/users/{quote(user_id, safe='')}"
        headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
        }
        try:
            resp = httpx.delete(endpoint, headers=headers, timeout=self._timeout)
        except Exception:
            raise SupabaseAuthAdminError(
                "AUTH_DELETE_NETWORK_ERROR",
                "Errore di rete durante la rimozione dell'account su Supabase Auth.",
                502,
            ) from None

        # 200/204 = eliminato, 404 = già eliminato (idempotente)
        if resp.status_code in (200, 204, 404):
            return
        raise SupabaseAuthAdminError(
            "AUTH_DELETE_FAILED",
            f"Supabase Auth ha rifiutato la rimozione dell'account (HTTP {resp.status_code}).",
            502,
        )


def create_supabase_auth_admin_client() -> SupabaseAuthAdminClient:
    return HttpSupabaseAuthAdminClient()
