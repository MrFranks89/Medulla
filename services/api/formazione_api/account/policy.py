"""Policy centralizzata piani Base / Pro / Ultra, regola pagine Base, mese solare Europe/Rome e guardie admin."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel

from .config import get_default_piano, is_admin_email, is_auth_required

PianoCommerciale = Literal["base", "pro", "ultra"]
ROME_TZ = ZoneInfo("Europe/Rome")


class PlanPermissions(BaseModel):
    mappa_concettuale: bool
    ripasso_dinamico_sfida: bool
    ripetizione_voce: bool
    duelli_creazione: bool
    quiz_illimitati: bool
    pubblicita: bool
    documento_completo: bool


class PlanPolicy(BaseModel):
    piano: PianoCommerciale
    is_admin: bool = False
    prezzo_tipo: Literal["free", "paid"]
    corsi_al_mese: int | None
    limite_quiz_mensile: int | None
    limite_quiz_confermato: bool
    upload_consuma_corso: bool
    soglia_pagine_riduzione: int | None
    percentuale_pagine_oltre_soglia: int
    permessi: PlanPermissions


class PlanPageLimitExceeded(Exception):
    """Sollevata quando il piano Base supera il numero massimo di pagine consentite."""

    def __init__(self, *, total_pages: int, selected_pages: int, max_allowed_pages: int, piano: str):
        self.total_pages = total_pages
        self.selected_pages = selected_pages
        self.max_allowed_pages = max_allowed_pages
        self.piano = piano
        super().__init__(
            f"Con il piano Base questo documento ({total_pages} pagine) consente al massimo "
            f"{max_allowed_pages} pagine per corso; ne hai selezionate {selected_pages}."
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "code": "PLAN_PAGE_LIMIT_EXCEEDED",
            "message": str(self),
            "piano": self.piano,
            "totalPages": self.total_pages,
            "selectedPages": self.selected_pages,
            "maxAllowedPages": self.max_allowed_pages,
        }


def get_base_quiz_limit() -> tuple[int, bool]:
    """Limite quiz mensili per il piano Base (configurabile da BASE_QUIZ_LIMIT)."""
    raw = os.getenv("BASE_QUIZ_LIMIT", "").strip()
    if raw:
        try:
            val = int(raw)
            if val >= 1:
                return val, True
        except ValueError:
            pass
    # Valore di configurazione predefinito; da confermare dal Committente prima del lancio.
    return 10, False


def get_base_monthly_courses() -> int:
    raw = os.getenv("BASE_MONTHLY_COURSES", "").strip()
    if raw:
        try:
            val = int(raw)
            if val >= 0:
                return val
        except ValueError:
            pass
    return 1


def get_pro_monthly_courses() -> int:
    raw = os.getenv("PRO_MONTHLY_COURSES", "").strip()
    if raw:
        try:
            val = int(raw)
            if val >= 0:
                return val
        except ValueError:
            pass
    return 2


def normalizza_piano(raw: str | None) -> PianoCommerciale:
    val = (raw or "").strip().lower()
    if val in ("base", "pro", "ultra"):
        return val  # type: ignore[return-value]
    return "base"


def is_admin_utente(utente: Any) -> bool:
    """Autorizzazione amministratore verificata esclusivamente lato server (ADMIN_EMAILS o ruoli_admin DB)."""
    if utente is None:
        return not is_auth_required()
    email = getattr(utente, "email", None)
    if is_admin_email(email):
        return True
    if getattr(utente, "is_admin_ruolo", False) is True:
        return True
    if not is_auth_required() and getattr(utente, "user_id", None) == "local":
        return True
    return False


def piano_effettivo_utente(utente: Any) -> PianoCommerciale:
    raw = getattr(utente, "piano", None) if utente is not None else None
    if raw:
        return normalizza_piano(raw)
    return normalizza_piano(get_default_piano())


def policy_piano(piano: str | None, *, is_admin: bool = False) -> PlanPolicy:
    """Restituisce la policy autorevole per il piano indicato (matrice C1 approvata)."""
    p = normalizza_piano(piano)
    if is_admin:
        return PlanPolicy(
            piano=p,
            is_admin=True,
            prezzo_tipo="free" if p == "base" else "paid",
            corsi_al_mese=None,
            limite_quiz_mensile=None,
            limite_quiz_confermato=True,
            upload_consuma_corso=False,
            soglia_pagine_riduzione=None,
            percentuale_pagine_oltre_soglia=100,
            permessi=PlanPermissions(
                mappa_concettuale=True,
                ripasso_dinamico_sfida=True,
                ripetizione_voce=True,
                duelli_creazione=True,
                quiz_illimitati=True,
                pubblicita=False,
                documento_completo=True,
            ),
        )
    if p == "ultra":
        return PlanPolicy(
            piano="ultra",
            prezzo_tipo="paid",
            corsi_al_mese=None,
            limite_quiz_mensile=None,
            limite_quiz_confermato=True,
            upload_consuma_corso=False,
            soglia_pagine_riduzione=None,
            percentuale_pagine_oltre_soglia=100,
            permessi=PlanPermissions(
                mappa_concettuale=True,
                ripasso_dinamico_sfida=True,
                ripetizione_voce=True,
                duelli_creazione=True,
                quiz_illimitati=True,
                pubblicita=False,
                documento_completo=True,
            ),
        )
    if p == "pro":
        return PlanPolicy(
            piano="pro",
            prezzo_tipo="paid",
            corsi_al_mese=get_pro_monthly_courses(),
            limite_quiz_mensile=None,
            limite_quiz_confermato=True,
            upload_consuma_corso=False,
            soglia_pagine_riduzione=None,
            percentuale_pagine_oltre_soglia=100,
            permessi=PlanPermissions(
                mappa_concettuale=True,
                ripasso_dinamico_sfida=False,
                ripetizione_voce=False,
                duelli_creazione=True,
                quiz_illimitati=True,
                pubblicita=False,
                documento_completo=True,
            ),
        )
    quiz_limit, quiz_confirmed = get_base_quiz_limit()
    return PlanPolicy(
        piano="base",
        prezzo_tipo="free",
        corsi_al_mese=get_base_monthly_courses(),
        limite_quiz_mensile=quiz_limit,
        limite_quiz_confermato=quiz_confirmed,
        upload_consuma_corso=True,
        soglia_pagine_riduzione=30,
        percentuale_pagine_oltre_soglia=50,
        permessi=PlanPermissions(
            mappa_concettuale=False,
            ripasso_dinamico_sfida=False,
            ripetizione_voce=False,
            duelli_creazione=False,
            quiz_illimitati=False,
            pubblicita=True,
            documento_completo=False,
        ),
    )


def policy_per_utente(utente: Any) -> PlanPolicy:
    return policy_piano(piano_effettivo_utente(utente), is_admin=is_admin_utente(utente))


def calcola_pagine_ammesse(piano: str | None, totale_pagine: int, *, is_admin: bool = False) -> int:
    """Regola pagine Base (C2): N < 30 -> N; N >= 30 -> floor(N / 2). Pro/Ultra/Admin: N."""
    if isinstance(totale_pagine, bool) or not isinstance(totale_pagine, int) or totale_pagine <= 0:
        raise ValueError("Il numero totale di pagine deve essere un intero positivo (>= 1).")
    if is_admin:
        return totale_pagine
    p = normalizza_piano(piano)
    if p != "base":
        return totale_pagine
    return totale_pagine if totale_pagine < 30 else (totale_pagine // 2)


def valida_pagine_piano(
    utente: Any,
    *,
    totale_pagine: int | None,
    pagine_selezionate: int | None,
) -> int | None:
    """Applica lato server la regola pagine del piano (C2). Ritorna il tetto ammesso."""
    if not is_auth_required() or totale_pagine is None:
        return totale_pagine
    admin = is_admin_utente(utente)
    piano = piano_effettivo_utente(utente)
    max_ammesse = calcola_pagine_ammesse(piano, totale_pagine, is_admin=admin)
    if pagine_selezionate is not None and pagine_selezionate > max_ammesse:
        raise PlanPageLimitExceeded(
            total_pages=totale_pagine,
            selected_pages=pagine_selezionate,
            max_allowed_pages=max_ammesse,
            piano=piano,
        )
    return max_ammesse


def periodo_mensile_rome(now_utc: datetime | None = None) -> tuple[str, datetime, datetime]:
    """Calcola mese solare Europe/Rome (rinnovo alle 00:00 del 1° del mese) con timestamp in UTC."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    rome_now = now.astimezone(ROME_TZ)
    start_rome = datetime(rome_now.year, rome_now.month, 1, 0, 0, 0, tzinfo=ROME_TZ)
    if rome_now.month == 12:
        next_rome = datetime(rome_now.year + 1, 1, 1, 0, 0, 0, tzinfo=ROME_TZ)
    else:
        next_rome = datetime(rome_now.year, rome_now.month + 1, 1, 0, 0, 0, tzinfo=ROME_TZ)
    key = f"{rome_now.year:04d}-{rome_now.month:02d}"
    return key, start_rome.astimezone(timezone.utc), next_rome.astimezone(timezone.utc)


def richiedi_admin(utente: Any) -> None:
    """Guardia server-side per endpoint tecnici/amministratore (Annotazioni 1 e 2)."""
    if not is_admin_utente(utente):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ADMIN_REQUIRED",
                "message": "Funzione riservata all'amministratore di sistema.",
            },
        )


_MESSAGGI_PERMESSO: dict[str, str] = {
    "mappa_concettuale": "La Mappa Concettuale è disponibile dal piano Pro.",
    "ripasso_dinamico_sfida": "Ripasso dinamico e sfida a tempo sono disponibili con il piano Ultra.",
    "ripetizione_voce": "La Ripetizione a voce è disponibile con il piano Ultra.",
    "duelli_creazione": "La creazione di duelli è disponibile dai piani Pro e Ultra.",
}


def richiedi_permesso(utente: Any, permesso: str) -> None:
    """Guardia server-side centralizzata per modulo funzionale (C4)."""
    if not is_auth_required():
        return
    pol = policy_per_utente(utente)
    consentito = bool(getattr(pol.permessi, permesso, False))
    if not consentito:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FEATURE_NOT_ENABLED",
                "feature": permesso,
                "piano": pol.piano,
                "message": _MESSAGGI_PERMESSO.get(
                    permesso,
                    f"La funzione '{permesso}' non è inclusa nel piano {pol.piano}.",
                ),
            },
        )
