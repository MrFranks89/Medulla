"""Regole pure e configurazione prezzi/sconti Voucher v2 (Ultra -> Pro, 5,00 EUR fissi)."""
from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

VOUCHER_DISCOUNT_CENTS = 500  # Valore unico fisso: 5,00 EUR (500 centesimi)
MODE_ULTRA_NEXT_MONTH = "ULTRA_NEXT_MONTH_CREDIT"
MODE_PRO_FIRST_ACTIVATION = "PRO_FIRST_ACTIVATION_FEE"
MODE_PRO_NEXT_MONTH = "PRO_NEXT_MONTH_CREDIT"
VALID_VOUCHER_MODES = (
    MODE_ULTRA_NEXT_MONTH,
    MODE_PRO_FIRST_ACTIVATION,
    MODE_PRO_NEXT_MONTH,
)

_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PERIODO_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
ROME_TZ = ZoneInfo("Europe/Rome")


class VoucherError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def get_pro_price_cents() -> int:
    raw = os.getenv("PRO_PRICE_EUR_CENTS", "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return 499


def get_ultra_price_cents() -> int:
    raw = os.getenv("ULTRA_PRICE_EUR_CENTS", "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return 1990


def get_voucher_expiry_days() -> int | None:
    """Scadenza configurabile (default None: nessuna scadenza commerciale non approvata)."""
    raw = os.getenv("VOUCHER_EXPIRY_DAYS", "").strip()
    if not raw:
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def genera_codice_voucher() -> str:
    """Codice univoco non predicibile generato con CSPRNG (`secrets`)."""
    gruppi = ["".join(secrets.choice(_ALFABETO) for _ in range(4)) for _ in range(3)]
    return f"MED-{gruppi[0]}-{gruppi[1]}-{gruppi[2]}"


def periodo_corrente_mese(now_utc: datetime | None = None) -> str:
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(ROME_TZ)
    return f"{local.year:04d}-{local.month:02d}"


def prossimo_periodo_mese(now_utc: datetime | None = None) -> str:
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(ROME_TZ)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return f"{year:04d}-{month:02d}"


def valida_periodo_futuro(target_billing_period: str | None, now_utc: datetime | None = None) -> str:
    """Verifica che target_billing_period sia YYYY-MM strettamente futuro rispetto al mese corrente."""
    if not target_billing_period or not isinstance(target_billing_period, str):
        raise VoucherError(
            "BILLING_PERIOD_REQUIRED",
            "Specificare il periodo di fatturazione successivo (YYYY-MM).",
            422,
        )
    norm = target_billing_period.strip()
    if not _PERIODO_RE.match(norm):
        raise VoucherError(
            "INVALID_BILLING_PERIOD",
            "Formato periodo di fatturazione non valido (atteso YYYY-MM).",
            422,
        )
    corrente = periodo_corrente_mese(now_utc)
    if norm <= corrente:
        raise VoucherError(
            "BILLING_PERIOD_NOT_FUTURE",
            "Il credito mensile è applicabile solo a un periodo di fatturazione futuro, non al mese corrente o passato.",
            409,
        )
    return norm


def valida_periodo_incasso(
    target_billing_period: str | None,
    *,
    reserved_period: str | None = None,
    now_utc: datetime | None = None,
) -> str:
    """Valida il periodo al momento dell'incasso: accetta il mese prenotato anche se ormai corrente."""
    if not target_billing_period or not isinstance(target_billing_period, str):
        raise VoucherError(
            "BILLING_PERIOD_REQUIRED",
            "Specificare il periodo di fatturazione (YYYY-MM).",
            422,
        )
    norm = target_billing_period.strip()
    if not _PERIODO_RE.match(norm):
        raise VoucherError(
            "INVALID_BILLING_PERIOD",
            "Formato periodo di fatturazione non valido (atteso YYYY-MM).",
            422,
        )
    if reserved_period:
        if norm != reserved_period:
            raise VoucherError(
                "VOUCHER_PERIOD_MISMATCH",
                "Il voucher è riservato per un diverso periodo di fatturazione.",
                409,
            )
        return norm
    corrente = periodo_corrente_mese(now_utc)
    if norm < corrente:
        raise VoucherError(
            "BILLING_PERIOD_IN_PAST",
            "Il credito mensile non è applicabile a un periodo di fatturazione passato.",
            409,
        )
    return norm


def is_voucher_scaduto(row: dict[str, Any], now_dt: datetime) -> bool:
    scade = row.get("scade_il")
    if not scade:
        return False
    dt = datetime.fromisoformat(str(scade).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return now_dt >= dt


def calcola_prezzo_server(
    piano: str,
    *,
    modalita_voucher: str | None = None,
    periodo_mesi: int = 1,
) -> dict[str, Any]:
    """Calcolo server-side prezzo e sconto in centesimi EUR: valore fisso 5,00 EUR, mai negativo."""
    p = piano.strip().lower()
    if p not in ("pro", "ultra"):
        raise VoucherError("INVALID_PLAN", "Il piano acquistabile deve essere 'pro' oppure 'ultra'.", 422)
    mesi = max(1, int(periodo_mesi))
    mensile = get_pro_price_cents() if p == "pro" else get_ultra_price_cents()
    listino = mensile * mesi
    sconto = 0

    if modalita_voucher == MODE_ULTRA_NEXT_MONTH:
        if p != "ultra":
            raise VoucherError(
                "VOUCHER_PLAN_MISMATCH",
                "La modalità ULTRA_NEXT_MONTH_CREDIT si applica solo al piano Ultra.",
                422,
            )
        sconto = min(mensile, VOUCHER_DISCOUNT_CENTS)
    elif modalita_voucher in (MODE_PRO_FIRST_ACTIVATION, MODE_PRO_NEXT_MONTH):
        if p != "pro":
            raise VoucherError(
                "VOUCHER_PLAN_MISMATCH",
                "Le modalità Pro del voucher si applicano solo al piano Pro.",
                422,
            )
        sconto = min(mensile, VOUCHER_DISCOUNT_CENTS)
    elif modalita_voucher is not None:
        raise VoucherError("INVALID_VOUCHER_MODE", f"Modalità voucher non valida: {modalita_voucher}", 422)

    finale = max(0, listino - sconto)
    return {
        "piano": p,
        "periodo_mesi": mesi,
        "importo_listino_centesimi": listino,
        "sconto_centesimi": sconto,
        "importo_finale_centesimi": finale,
        "valuta": "EUR",
    }
