"""Configurazione del sottosistema account, autenticazione e limiti."""
from __future__ import annotations

import os


def is_auth_required() -> bool:
    """Verifica se l'autenticazione è obbligatoria (default False).
    Attivabile solo con esplicito opt-in: AUTH_REQUIRED=true|1|yes.
    """
    val = os.getenv("AUTH_REQUIRED", "false").strip().lower()
    return val in {"true", "1", "yes"}


def get_supabase_url() -> str:
    """Restituisce l'URL di Supabase."""
    return os.getenv("SUPABASE_URL", "").strip()


def get_supabase_jwt_secret() -> str | None:
    """Restituisce il segreto simmetrico HS256 per la verifica del JWT."""
    val = os.getenv("SUPABASE_JWT_SECRET", "").strip()
    return val if val else None


def get_supabase_jwks_url() -> str | None:
    """Restituisce l'URL per scaricare il JWKS per chiavi asimmetriche (RS256/ES256)."""
    val = os.getenv("SUPABASE_JWKS_URL", "").strip()
    return val if val else None


def get_default_piano() -> str:
    """Restituisce il piano funzioni di default da ambiente ('base', 'pro' o 'ultra')."""
    val = os.getenv("PIANO_FUNZIONI", "base").strip().lower()
    if val in {"base", "pro", "ultra"}:
        return val
    return "base"


def get_limite_corsi_default() -> int:
    """Restituisce il limite mensile di corsi base di default (default 1, Parte C1)."""
    try:
        return int(os.getenv("LIMITE_CORSI_DEFAULT", os.getenv("BASE_MONTHLY_COURSES", "1")))
    except ValueError:
        return 1


def get_tetto_corsi_extra() -> int:
    """Restituisce il tetto massimo di corsi extra accumulabili con referral (default 5)."""
    try:
        return int(os.getenv("TETTO_CORSI_EXTRA_REFERRAL", "5"))
    except ValueError:
        return 5


def get_referral_finestra_ore() -> int:
    """Restituisce la finestra in ore entro cui riscattare un codice referral (default 24)."""
    try:
        return int(os.getenv("REFERRAL_FINESTRA_ORE", "24"))
    except ValueError:
        return 24


def get_referral_salt() -> str:
    """Restituisce il salt crittografico per gli hash di IP e dispositivi."""
    return os.getenv("REFERRAL_SALT", "referral-default-salt").strip()


def is_trust_proxy() -> bool:
    """Indica se considerare gli header proxy come X-Forwarded-For per l'IP client."""
    val = os.getenv("TRUST_PROXY", "false").strip().lower()
    return val in {"true", "1", "yes"}


def get_admin_emails() -> frozenset[str]:
    """Email degli account amministratore (env ADMIN_EMAILS, separate da virgola).

    Gli admin non hanno limiti di corsi né di rigenerazioni («modalità root»).
    Le credenziali restano solo in Supabase: qui passa solo l'email, mai password.
    """
    raw = os.getenv("ADMIN_EMAILS", "").strip()
    return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())


def is_admin_email(email: str | None) -> bool:
    """True se l'email appartiene a un amministratore."""
    return bool(email) and email.strip().lower() in get_admin_emails()


def valida_config_avvio() -> None:
    """Fail-fast all'avvio: verifica configurazione DB (MySQL/Postgres) e Auth (se AUTH_REQUIRED=true)."""
    from .db import get_db_engine
    from .db_mysql import verifica_connessione_mysql
    from .db_postgres import verifica_connessione_postgres

    backend = get_db_engine()
    if backend == "mysql":
        verifica_connessione_mysql()
    elif backend == "postgres":
        verifica_connessione_postgres()

    if not is_auth_required():
        return

    url = get_supabase_url()
    if not url:
        raise RuntimeError("Configurazione Auth non valida: SUPABASE_URL mancante con AUTH_REQUIRED=true.")

    secret = get_supabase_jwt_secret()
    jwks_url = get_supabase_jwks_url()
    if not secret and not jwks_url:
        raise RuntimeError(
            "Configurazione Auth non valida: occorre definire SUPABASE_JWT_SECRET o SUPABASE_JWKS_URL con AUTH_REQUIRED=true."
        )
