"""Adattatori email configurabili (M4): Noop, Mock, SMTP e Resend HTTP dietro EmailProvider."""
from __future__ import annotations

from email.message import EmailMessage
import logging
import os
import smtplib
from typing import Any, Callable

import httpx

from .email_outbox import EmailProvider, MockEmailProvider, NoopEmailProvider

logger = logging.getLogger("formazione_api.email")


class PermanentEmailError(RuntimeError):
    """Errore permanente (es. 4xx non-429 o configurazione destinatario invalida): non ritentare."""


def _timeout_seconds() -> float:
    raw = os.getenv("EMAIL_TIMEOUT_SECONDS", "15").strip()
    try:
        val = float(raw)
        return max(1.0, min(60.0, val))
    except ValueError:
        return 15.0


class SmtpEmailProvider:
    """Adattatore SMTP reale configurabile (con factory iniettabile nei test senza rete)."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str = "",
        password: str = "",
        from_email: str,
        use_starttls: bool = True,
        use_ssl: bool = False,
        timeout: float = 15.0,
        smtp_factory: Callable[..., Any] | None = None,
    ):
        if not host.strip() or not from_email.strip():
            raise PermanentEmailError("Configurazione SMTP incompleta (SMTP_HOST e EMAIL_FROM obbligatori).")
        self.host = host.strip()
        self.port = int(port)
        self.username = username.strip()
        self.password = password
        self.from_email = from_email.strip()
        self.use_starttls = use_starttls
        self.use_ssl = use_ssl
        self.timeout = timeout
        self._smtp_factory = smtp_factory

    def send(self, *, to_email: str, subject: str, body_text: str, body_html: str | None = None) -> None:
        dest = (to_email or "").strip()
        if "@" not in dest:
            raise PermanentEmailError("Indirizzo email destinatario non valido.")
        msg = EmailMessage()
        msg["From"] = self.from_email
        msg["To"] = dest
        msg["Subject"] = subject
        msg.set_content(body_text)
        if body_html:
            msg.add_alternative(body_html, subtype="html")

        factory = self._smtp_factory or (smtplib.SMTP_SSL if self.use_ssl else smtplib.SMTP)
        try:
            with factory(self.host, self.port, timeout=self.timeout) as server:
                if self.use_starttls and not self.use_ssl and hasattr(server, "starttls"):
                    server.starttls()
                if self.username and self.password:
                    server.login(self.username, self.password)
                server.send_message(msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise PermanentEmailError("Autenticazione SMTP rifiutata.") from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise PermanentEmailError("Destinatario rifiutato dal server SMTP.") from exc
        except (TimeoutError, smtplib.SMTPException, OSError) as exc:
            raise RuntimeError(f"Errore temporaneo SMTP ({type(exc).__name__}).") from exc


class ResendEmailProvider:
    """Adattatore HTTP Resend (con httpx.Client iniettabile nei test senza rete)."""

    API_URL = "https://api.resend.com/emails"

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        timeout: float = 15.0,
        http_client: httpx.Client | None = None,
    ):
        if not api_key.strip() or not from_email.strip():
            raise PermanentEmailError("Configurazione Resend incompleta (RESEND_API_KEY e EMAIL_FROM obbligatori).")
        self.api_key = api_key.strip()
        self.from_email = from_email.strip()
        self.timeout = timeout
        self._http_client = http_client

    def send(self, *, to_email: str, subject: str, body_text: str, body_html: str | None = None) -> None:
        dest = (to_email or "").strip()
        if "@" not in dest:
            raise PermanentEmailError("Indirizzo email destinatario non valido.")
        payload: dict[str, Any] = {"from": self.from_email, "to": [dest], "subject": subject, "text": body_text}
        if body_html:
            payload["html"] = body_html
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        owns_client = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self.timeout)
        try:
            resp = client.post(self.API_URL, json=payload, headers=headers)
        except (httpx.TimeoutException, httpx.HTTPError) as exc:
            raise RuntimeError(f"Errore di rete Resend ({type(exc).__name__}).") from exc
        finally:
            if owns_client:
                client.close()

        if 200 <= resp.status_code < 300:
            return
        if resp.status_code in (400, 401, 403, 404, 422):
            raise PermanentEmailError(f"Resend rifiuto permanente HTTP {resp.status_code}.")
        raise RuntimeError(f"Resend errore temporaneo HTTP {resp.status_code}.")


def create_email_provider() -> EmailProvider:
    """Factory basata su EMAIL_PROVIDER (default sicuro: noop; opzioni: noop, mock, smtp, resend)."""
    kind = os.getenv("EMAIL_PROVIDER", "noop").strip().lower()
    if kind in ("", "noop"):
        return NoopEmailProvider()
    if kind == "mock":
        return MockEmailProvider()
    from_email = os.getenv("EMAIL_FROM", "").strip()
    timeout = _timeout_seconds()
    if kind == "smtp":
        port_raw = os.getenv("SMTP_PORT", "587").strip()
        port = int(port_raw) if port_raw.isdigit() else 587
        return SmtpEmailProvider(
            host=os.getenv("SMTP_HOST", ""),
            port=port,
            username=os.getenv("SMTP_USER", ""),
            password=os.getenv("SMTP_PASSWORD", ""),
            from_email=from_email,
            use_starttls=os.getenv("SMTP_STARTTLS", "true").strip().lower() not in ("0", "false", "no"),
            use_ssl=os.getenv("SMTP_SSL", "false").strip().lower() in ("1", "true", "yes"),
            timeout=timeout,
        )
    if kind == "resend":
        return ResendEmailProvider(
            api_key=os.getenv("RESEND_API_KEY", ""),
            from_email=from_email,
            timeout=timeout,
        )
    raise ValueError(f"EMAIL_PROVIDER non supportato: {kind!r} (ammessi: noop, mock, smtp, resend).")
