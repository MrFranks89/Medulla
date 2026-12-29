"""Endpoint FastAPI per Voucher v2 (Ultra->Pro 5,00 EUR fissi), webhook pagamenti mock e outbox admin."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .auth import utente_corrente
from .config import is_auth_required
from .db import db_transaction, open_db, resolve_db_path
from .voucher_riscatto import elenca_anomalie_voucher_su_conn
from .email_outbox import elenca_outbox_email
from .modelli import Utente
from .pagamenti import BillingWebhookError, elabora_evento_webhook, verifica_firma_webhook
from .policy import richiedi_admin
from .voucher_repo import (
    VoucherError,
    elenca_voucher_utente,
    prenota_voucher_rinnovo,
    rilascia_prenotazione_voucher,
    riscatta_voucher_su_conn,
    trasferisci_voucher,
    valida_voucher_per_acquisto,
)

router = APIRouter(tags=["commerciale"])
public_router = APIRouter(tags=["billing-webhook"])


class TransferVoucherRequest(BaseModel):
    beneficiario_user_id: str | None = Field(default=None, min_length=1, max_length=64)
    beneficiario_email: str | None = Field(default=None, min_length=3, max_length=255)


class ReserveVoucherRequest(BaseModel):
    modalita_uso: str = Field(pattern="^(ULTRA_NEXT_MONTH_CREDIT|PRO_NEXT_MONTH_CREDIT)$")
    target_billing_period: str = Field(min_length=7, max_length=7)


class PreviewDiscountRequest(BaseModel):
    codice: str = Field(min_length=4, max_length=64)
    piano: str = Field(pattern="^(pro|ultra)$")
    modalita_uso: str | None = Field(default=None, max_length=48)
    target_billing_period: str | None = Field(default=None, max_length=16)


class RedeemVoucherRequest(BaseModel):
    codice: str = Field(min_length=4, max_length=64)
    piano: str = Field(pattern="^(pro|ultra)$")
    payment_discount_id: str = Field(min_length=1, max_length=128)
    modalita_uso: str | None = Field(default=None, max_length=48)
    target_billing_period: str | None = Field(default=None, max_length=16)


def _base_dir(request: Request):
    store = getattr(request.app.state, "store", None)
    return store.base_root if store else None


def _richiedi_auth(utente: Utente) -> None:
    if not is_auth_required() or utente.user_id == "local":
        raise HTTPException(
            status_code=409,
            detail={"code": "AUTH_REQUIRED_FOR_FEATURE", "message": "Autenticazione richiesta per i voucher."},
        )


@router.get("/vouchers/me")
def get_my_vouchers(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Elenca i voucher dell'account (propri e ricevuti) con stato e opzioni consentite."""
    _richiedi_auth(utente)
    return {"vouchers": elenca_voucher_utente(_base_dir(request), utente.user_id)}


@router.post("/vouchers/{voucher_id}/reserve")
def post_reserve_voucher(
    voucher_id: str,
    body: ReserveVoucherRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Prenota un voucher da 5,00 EUR per il prossimo periodo di fatturazione Ultra o Pro."""
    _richiedi_auth(utente)
    try:
        voucher = prenota_voucher_rinnovo(
            _base_dir(request),
            voucher_id=voucher_id,
            user_id=utente.user_id,
            modalita=body.modalita_uso,
            target_billing_period=body.target_billing_period,
        )
        return {"voucher": voucher}
    except VoucherError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err


@router.post("/vouchers/{voucher_id}/release")
def post_release_voucher(
    voucher_id: str,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Rilascia la prenotazione di un voucher non ancora applicato."""
    _richiedi_auth(utente)
    try:
        voucher = rilascia_prenotazione_voucher(
            _base_dir(request),
            voucher_id=voucher_id,
            user_id=utente.user_id,
        )
        return {"voucher": voucher}
    except VoucherError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err


@router.post("/vouchers/{voucher_id}/transfer")
def post_transfer_voucher(
    voucher_id: str,
    body: TransferVoucherRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Trasferisce un voucher Ultra attivo (5,00 EUR) a un beneficiario Pro."""
    _richiedi_auth(utente)
    base_dir = _base_dir(request)
    beneficiario_id = body.beneficiario_user_id
    if not beneficiario_id and body.beneficiario_email:
        conn = open_db(resolve_db_path(base_dir))
        try:
            row = conn.execute(
                "SELECT user_id FROM utenti WHERE LOWER(email) = ?",
                (body.beneficiario_email.strip().lower(),),
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=404,
                    detail={"code": "BENEFICIARY_NOT_FOUND", "message": "Account beneficiario non trovato."},
                )
            beneficiario_id = row["user_id"]
        finally:
            conn.close()
    if not beneficiario_id:
        raise HTTPException(
            status_code=422,
            detail={"code": "BENEFICIARY_REQUIRED", "message": "Indicare beneficiario_user_id oppure beneficiario_email."},
        )
    try:
        voucher = trasferisci_voucher(
            base_dir,
            voucher_id=voucher_id,
            proprietario_user_id=utente.user_id,
            beneficiario_user_id=beneficiario_id,
        )
        return {"voucher": voucher}
    except VoucherError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err


@router.post("/vouchers/preview-discount")
def post_preview_voucher_discount(
    body: PreviewDiscountRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Calcola lato server lo sconto fisso di 5,00 EUR per la modalità scelta."""
    _richiedi_auth(utente)
    conn = open_db(resolve_db_path(_base_dir(request)))
    try:
        voucher, modalita, prezzo = valida_voucher_per_acquisto(
            conn,
            codice=body.codice,
            user_id=utente.user_id,
            piano_acquisto=body.piano,
            modalita_richiesta=body.modalita_uso,
            target_billing_period=body.target_billing_period,
        )
        return {"voucher_id": voucher["voucher_id"], "modalita_uso": modalita, **prezzo}
    except VoucherError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err
    finally:
        conn.close()


@router.post("/vouchers/redeem")
def post_redeem_voucher(
    body: RedeemVoucherRequest,
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """P0-1: il consumo del voucher avviene solo tramite webhook payment.completed verificato."""
    _richiedi_auth(utente)
    raise HTTPException(
        status_code=403,
        detail={
            "code": "VOUCHER_REDEEM_REQUIRES_VERIFIED_PAYMENT",
            "message": "Il voucher viene riscattato esclusivamente alla conferma del pagamento verificato.",
        },
    )


@public_router.post("/billing/webhook")
async def post_billing_webhook(
    request: Request,
    x_billing_signature: str | None = Header(default=None, alias="X-Billing-Signature"),
) -> dict[str, Any]:
    """Webhook firmato e idempotente per eventi di pagamento Pro/Ultra (solo mock/gateway verificato)."""
    raw_body = await request.body()
    try:
        verifica_firma_webhook(raw_body, x_billing_signature)
    except BillingWebhookError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err

    try:
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload non JSON object")
    except Exception:
        raise HTTPException(422, detail={"code": "INVALID_JSON", "message": "Corpo webhook JSON non valido."}) from None

    email_provider = getattr(request.app.state, "email_provider", None)
    try:
        return await run_in_threadpool(
            elabora_evento_webhook,
            _base_dir(request),
            payload=payload,
            email_provider=email_provider,
        )
    except BillingWebhookError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err
    except VoucherError as err:
        raise HTTPException(err.status_code, detail={"code": err.code, "message": str(err)}) from err


@router.get("/admin/email-outbox")
def get_admin_email_outbox(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Monitoraggio coda email acquisti (riservato all'amministratore)."""
    richiedi_admin(utente)
    return {"items": elenca_outbox_email(_base_dir(request))}


@router.get("/admin/voucher-anomalies")
def get_admin_voucher_anomalies(
    request: Request,
    utente: Utente = Depends(utente_corrente),
) -> dict[str, Any]:
    """Elenco anomalie voucher/pagamenti che richiedono verifica amministratore (2.4)."""
    richiedi_admin(utente)
    conn = open_db(resolve_db_path(_base_dir(request)))
    try:
        return {"items": elenca_anomalie_voucher_su_conn(conn)}
    finally:
        conn.close()
