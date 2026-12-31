"""Repository inviti WhatsApp/Email (medulla_inviti) e aggancio automatico al signup (Parte C)."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse
from uuid import uuid4

from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .email_outbox import EmailProvider, _inserisci_outbox_idempotente, processa_outbox_email
from .referral_repo import applica_referral_automatico, assicura_codice_referral
from .repo_utenti import normalizza_email

logger = logging.getLogger("formazione_api.inviti")

DEFAULT_PUBLIC_APP_URL = "https://www.francas.it/provasito/formazione/medulla/app/"
DEFAULT_ALLOWED_APP_HOSTS = frozenset({"www.francas.it", "francas.it"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class InviteError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _allowed_public_app_hosts() -> set[str]:
    hosts = set(DEFAULT_ALLOWED_APP_HOSTS)
    extra = os.getenv("APP_PUBLIC_URL_ALLOWLIST", "").strip()
    if extra:
        for item in extra.split(","):
            h = item.strip().lower()
            if h:
                hosts.add(h)
    return hosts


def get_public_app_url(override: str | None = None) -> str:
    """Restituisce l'URL HTTPS Medulla autorizzato (allowlist server-side; mai controllato dal client)."""
    raw = (override or os.getenv("APP_PUBLIC_URL") or DEFAULT_PUBLIC_APP_URL).strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or not host
        or host not in _allowed_public_app_hosts()
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return DEFAULT_PUBLIC_APP_URL
    path = parsed.path or "/"
    if not path.endswith("/"):
        path = f"{path}/"
    return f"https://{parsed.netloc}{path}"


def get_invite_expiry_days() -> int:
    try:
        return max(1, min(365, int(os.getenv("INVITE_EXPIRY_DAYS", "30").strip())))
    except ValueError:
        return 30


def get_invite_rate_limits() -> tuple[int, int]:
    """Limiti configurabili anti-spam per inviti email: (max_per_hour, max_per_day)."""
    try:
        per_h = max(1, int(os.getenv("INVITE_EMAIL_MAX_PER_HOUR", "10").strip()))
    except ValueError:
        per_h = 10
    try:
        per_d = max(per_h, int(os.getenv("INVITE_EMAIL_MAX_PER_DAY", "30").strip()))
    except ValueError:
        per_d = 30
    return per_h, per_d


def _email_canonica_anti_auto_invito(email: str) -> str:
    norm = normalizza_email(email)
    if "@" not in norm:
        return norm
    local, domain = norm.split("@", 1)
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def normalizza_email_invito(raw: str) -> str:
    norm = (raw or "").strip().lower()
    if not norm or len(norm) > 254 or not _EMAIL_RE.match(norm):
        raise InviteError("INVALID_EMAIL", "Inserisci un indirizzo email valido.", 422)
    return norm


def sanitizza_nome_invitante(nome_visualizzato: str | None) -> str:
    """Restituisce il nome visualizzato ripulito; mai esporre email come nome (fallback 'Un tuo amico')."""
    if not nome_visualizzato:
        return "Un tuo amico"
    pulito = " ".join(str(nome_visualizzato).replace("\r", " ").replace("\n", " ").split()).strip()
    if not pulito or "@" in pulito:
        return "Un tuo amico"
    return pulito[:60]


def costruisci_link_invito(
    codice_referral: str,
    invite_token: str,
    app_base_url: str | None = None,
    email_destinatario: str | None = None,
) -> str:
    base = get_public_app_url(app_base_url)
    params = {"ref": codice_referral, "invite": invite_token}
    if email_destinatario and email_destinatario.strip():
        params["email"] = email_destinatario.strip().lower()
    return f"{base}?{urlencode(params)}"


def costruisci_testo_invito(nome_visualizzato: str | None, link: str) -> tuple[str, str]:
    """Restituisce (oggetto_email, corpo_messaggio) senza promesse di voucher all'invitato."""
    nome = sanitizza_nome_invitante(nome_visualizzato)
    oggetto = f"{nome} ti invita a Medulla"
    corpo = f"{nome} ti invita a iscriverti a Medulla.\n\n{link}"
    return oggetto, corpo


def genera_token_invito() -> tuple[str, str]:
    token = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return token, token_hash


def hash_token_invito(token: str | None) -> str | None:
    if not token or not isinstance(token, str):
        return None
    t = token.strip()
    if not t or len(t) > 128:
        return None
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT invito_id FROM inviti LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def prepara_invito_whatsapp(
    db_target: Path | str | None,
    *,
    invitante_user_id: str,
    nome_visualizzato: str | None,
    app_base_url: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Registra evento tecnico 'prepared' per WhatsApp (mai 'sent') e restituisce link e messaggio."""
    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    scade_iso = (now_dt + timedelta(days=get_invite_expiry_days())).isoformat()
    token, token_hash = genera_token_invito()
    invito_id = f"inv_{uuid4().hex[:20]}"

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            codice = assicura_codice_referral(conn, invitante_user_id)
            conn.execute(
                """
                INSERT INTO inviti (
                    invito_id, invitante_user_id, email_invitata_norm, codice_referral,
                    token_hash, canale, stato, invitato_user_id, email_stato,
                    email_dedup_key, creato_il, scade_il, registrato_il
                ) VALUES (?, ?, NULL, ?, ?, 'whatsapp', 'pending', NULL, 'not_applicable', NULL, ?, ?, NULL)
                """,
                (invito_id, invitante_user_id, codice, token_hash, now_iso, scade_iso),
            )
    finally:
        conn.close()

    link = costruisci_link_invito(codice, token, app_base_url)
    _, messaggio = costruisci_testo_invito(nome_visualizzato, link)
    return {
        "invito_id": invito_id, "codice": codice, "invite_token": token,
        "link": link, "messaggio": messaggio, "canale": "whatsapp", "stato": "prepared",
    }


def crea_e_invia_invito_email(
    db_target: Path | str | None,
    *,
    invitante_user_id: str,
    invitante_email: str | None,
    nome_visualizzato: str | None,
    email_destinatario: str,
    app_base_url: str | None = None,
    email_provider: EmailProvider | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Crea record invito in attesa, accoda in email_outbox e invia tramite provider reale/configurato."""
    dest_norm = normalizza_email_invito(email_destinatario)
    if invitante_email and _email_canonica_anti_auto_invito(invitante_email) == _email_canonica_anti_auto_invito(dest_norm):
        raise InviteError("SELF_INVITE_NOT_ALLOWED", "Non puoi inviare un invito al tuo stesso indirizzo email.", 422)

    now_dt = now_utc or datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    scade_iso = (now_dt + timedelta(days=get_invite_expiry_days())).isoformat()
    max_h, max_d = get_invite_rate_limits()
    since_1h = (now_dt - timedelta(hours=1)).isoformat()
    since_24h = (now_dt - timedelta(hours=24)).isoformat()

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            # Scade automaticamente eventuali inviti scaduti di questo invitante
            conn.execute(
                """
                UPDATE inviti SET stato = 'expired'
                WHERE invitante_user_id = ? AND stato = 'pending' AND scade_il <= ?
                """,
                (invitante_user_id, now_iso),
            )
            # Rate limit orario e giornaliero anti-spam
            cnt_h = conn.execute(
                """
                SELECT COUNT(*) AS tot FROM inviti
                WHERE invitante_user_id = ? AND canale = 'email' AND creato_il >= ?
                """,
                (invitante_user_id, since_1h),
            ).fetchone()
            if cnt_h and int(cnt_h["tot"]) >= max_h:
                raise InviteError(
                    "INVITE_RATE_LIMITED",
                    "Hai raggiunto il limite orario di inviti email. Riprova più tardi.",
                    429,
                )
            cnt_d = conn.execute(
                """
                SELECT COUNT(*) AS tot FROM inviti
                WHERE invitante_user_id = ? AND canale = 'email' AND creato_il >= ?
                """,
                (invitante_user_id, since_24h),
            ).fetchone()
            if cnt_d and int(cnt_d["tot"]) >= max_d:
                raise InviteError(
                    "INVITE_RATE_LIMITED",
                    "Hai raggiunto il limite giornaliero di inviti email. Riprova domani.",
                    429,
                )

            codice = assicura_codice_referral(conn, invitante_user_id)
            esistente = conn.execute(
                """
                SELECT * FROM inviti
                WHERE invitante_user_id = ? AND email_invitata_norm = ? AND stato = 'pending'
                LIMIT 1
                """,
                (invitante_user_id, dest_norm),
            ).fetchone()

            if esistente is not None:
                invito_id = str(esistente["invito_id"])
                dedup_key = str(esistente["email_dedup_key"] or f"invite:{invito_id}")
                out_row = conn.execute(
                    "SELECT stato, auto_dispatch FROM email_outbox WHERE dedup_key = ?",
                    (dedup_key,),
                ).fetchone()
                if out_row and out_row["stato"] == "sent":
                    return {"invito_id": invito_id, "stato": "pending", "email_stato": "sent", "duplicato": True}
                if out_row and out_row["stato"] in ("pending", "retry_wait") and int(out_row["auto_dispatch"] or 0) == 0:
                    conn.execute(
                        """
                        UPDATE email_outbox
                        SET auto_dispatch = 1, stato = 'pending', ultimo_errore = NULL, prossimo_tentativo_il = ?
                        WHERE dedup_key = ? AND tipo_destinatario = 'invitee'
                          AND stato IN ('pending', 'retry_wait') AND auto_dispatch = 0
                          AND (locked_until IS NULL OR locked_until <= ?)
                        """,
                        (now_iso, dedup_key, now_iso),
                    )
            else:
                token, token_hash = genera_token_invito()
                invito_id = f"inv_{uuid4().hex[:20]}"
                dedup_key = f"invite:{invito_id}"
                link = costruisci_link_invito(codice, token, app_base_url, email_destinatario=dest_norm)
                oggetto, corpo = costruisci_testo_invito(nome_visualizzato, link)
                conn.execute(
                    """
                    INSERT INTO inviti (
                        invito_id, invitante_user_id, email_invitata_norm, codice_referral,
                        token_hash, canale, stato, invitato_user_id, email_stato,
                        email_dedup_key, creato_il, scade_il, registrato_il
                    ) VALUES (?, ?, ?, ?, ?, 'email', 'pending', NULL, 'pending', ?, ?, ?, NULL)
                    """,
                    (invito_id, invitante_user_id, dest_norm, codice, token_hash, dedup_key, now_iso, scade_iso),
                )
                _inserisci_outbox_idempotente(
                    conn, dedup_key=dedup_key, transaction_id=invito_id, tipo_destinatario="invitee",
                    destinatario_email=dest_norm, oggetto=oggetto, corpo_testo=corpo, now_iso=now_iso,
                )
    finally:
        conn.close()

    # Dispatch mirato solo al nuovo invito: non reinvia mai vecchi pending della coda storica noop!
    processa_outbox_email(db_target, provider=email_provider, only_dedup_key=dedup_key, now_utc=now_dt)

    conn2 = _apri_e_assicura(db_target)
    try:
        out_after = conn2.execute(
            "SELECT stato, ultimo_errore FROM email_outbox WHERE dedup_key = ?",
            (dedup_key,),
        ).fetchone()
        stato_email = str(out_after["stato"]) if out_after else "pending"
        err_msg = str(out_after["ultimo_errore"] or "") if out_after else ""
        with db_transaction(conn2):
            conn2.execute("UPDATE inviti SET email_stato = ? WHERE invito_id = ?", (stato_email, invito_id))
    finally:
        conn2.close()

    if stato_email == "sent":
        return {"invito_id": invito_id, "stato": "pending", "email_stato": "sent", "duplicato": False}
    if "EMAIL_PROVIDER_NOT_CONFIGURED" in err_msg or "EMAIL_CONFIG_INCOMPLETE" in err_msg:
        raise InviteError("EMAIL_PROVIDER_NOT_CONFIGURED", "L'invio email non è attualmente attivo sul server. Puoi usare WhatsApp oppure riprovare più tardi.", 503)
    if stato_email == "retry_wait":
        raise InviteError("EMAIL_DELIVERY_TEMPORARY_ERROR", "Il servizio email è temporaneamente non disponibile. Riprova tra qualche minuto oppure usa WhatsApp.", 502)
    raise InviteError("EMAIL_DELIVERY_FAILED", "Non è stato possibile consegnare l'email di invito a questo indirizzo. Controlla l'indirizzo oppure usa WhatsApp.", 502)


def aggancia_invito_al_signup(
    conn: Any,
    *,
    user_id: str,
    email: str | None,
    referral_code: str | None = None,
    invite_token: str | None = None,
    device_hash: str | None = None,
    ip_hash: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any] | None:
    """Aggancia atomicamente al nuovo account un invito pendente valido e applica il referral."""
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    try:
        conn.execute("SELECT invito_id FROM inviti LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        if referral_code:
            applica_referral_automatico(conn, user_id, referral_code, device_hash, ip_hash)
        return None
    if conn.execute("SELECT 1 FROM referral_accrediti WHERE invitato_user_id = ?", (user_id,)).fetchone():
        return None
    email_norm = email.strip().lower() if (email and email.strip()) else None
    tok_hash = hash_token_invito(invite_token)
    conn.execute("UPDATE inviti SET stato = 'expired' WHERE stato = 'pending' AND scade_il <= ?", (now_iso,))
    scelto: dict[str, Any] | None = None
    if email_norm:
        if tok_hash:
            row_tok = conn.execute(
                "SELECT * FROM inviti WHERE token_hash = ? AND email_invitata_norm = ? AND stato = 'pending' AND scade_il > ? LIMIT 1",
                (tok_hash, email_norm, now_iso),
            ).fetchone()
            if row_tok and str(row_tok["invitante_user_id"]) != user_id:
                scelto = dict(row_tok)
        if scelto is None:
            row_recent = conn.execute(
                "SELECT * FROM inviti WHERE email_invitata_norm = ? AND stato = 'pending' AND scade_il > ? AND invitante_user_id != ? ORDER BY creato_il DESC, invito_id DESC LIMIT 1",
                (email_norm, now_iso, user_id),
            ).fetchone()
            if row_recent:
                scelto = dict(row_recent)
    if scelto is None and tok_hash:
        row_wa = conn.execute(
            "SELECT * FROM inviti WHERE token_hash = ? AND canale = 'whatsapp' AND email_invitata_norm IS NULL AND stato = 'pending' AND scade_il > ? AND invitante_user_id != ? LIMIT 1",
            (tok_hash, now_iso, user_id),
        ).fetchone()
        if row_wa:
            scelto = dict(row_wa)
    if scelto is not None:
        cur = conn.execute(
            "UPDATE inviti SET stato = 'registered', invitato_user_id = ?, registrato_il = ? WHERE invito_id = ? AND stato = 'pending'",
            (user_id, now_iso, scelto["invito_id"]),
        )
        if cur.rowcount == 1:
            applica_referral_automatico(conn, user_id, str(scelto["codice_referral"]), device_hash, ip_hash)
            return scelto
    if referral_code:
        applica_referral_automatico(conn, user_id, referral_code, device_hash, ip_hash)
    return None
