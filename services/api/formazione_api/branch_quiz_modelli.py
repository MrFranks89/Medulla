"""Modelli Pydantic e serializzazione per ruolo (admin vs pubblico) dei quiz di ramo."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .spesa_generazione import SpesaRifiuto


class CrossValidation(BaseModel):
    enabled: bool
    provider: str | None = None


class BranchQuizEstimate(BaseModel):
    blockIds: list[str]
    estimatedInputTokens: int
    estimatedOutputTokens: int
    expectedCostUsd: str
    maxCostUsd: str
    fitsBudget: bool
    remainingBudgetUsd: str
    warnings: list[str]
    crossValidation: CrossValidation


class BranchQuizEstimatePublic(BaseModel):
    blockIds: list[str]
    fitsBudget: bool
    warnings: list[str]


class BranchQuizSource(BaseModel):
    blockId: str
    ref: str | None = None


class BranchQuizValidation(BaseModel):
    passed: int
    discarded: int


class BranchQuizResponsePublic(BaseModel):
    quizId: str
    extractionId: str
    idempotencyKey: str
    branchId: str
    nodeId: str | None = None
    treeHash: str
    attempt: int
    questionCount: int
    questions: list[dict]
    sources: list[BranchQuizSource]
    validation: BranchQuizValidation | None = None
    warnings: list[str]
    createdAt: str
    cached: bool = False
    stale: bool = False


class BranchQuizResponse(BaseModel):
    quizId: str
    extractionId: str
    idempotencyKey: str
    branchId: str
    nodeId: str | None = None
    treeHash: str
    attempt: int
    questionCount: int
    questions: list[dict]
    sources: list[BranchQuizSource]
    validation: BranchQuizValidation | None = None
    costUsd: str
    warnings: list[str]
    createdAt: str
    crossValidation: CrossValidation = Field(
        default_factory=lambda: CrossValidation(enabled=False, provider=None)
    )
    cached: bool = False
    stale: bool = False


class BranchQuizPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    branchId: str = Field(min_length=1)
    nodeId: str | None = None
    treeHash: str | None = None
    questionCount: StrictInt = Field(default=3, ge=3, le=6)


class BranchQuizRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    branchId: str = Field(min_length=1)
    nodeId: str | None = None
    treeHash: str = Field(min_length=1)
    questionCount: StrictInt = Field(default=3, ge=3, le=6)
    idempotencyKey: str | None = None


def spesa_rifiuto_quiz_http(rifiuto: SpesaRifiuto, *, is_admin: bool) -> HTTPException:
    if is_admin:
        detail: dict[str, Any] = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        return HTTPException(rifiuto.status, detail)
    return HTTPException(
        rifiuto.status,
        {
            'code': rifiuto.code,
            'message': 'La generazione del quiz non è al momento disponibile. Riprova più tardi.',
        },
    )


def serializza_stima_quiz(payload: dict[str, Any], *, is_admin: bool) -> dict[str, Any]:
    if is_admin:
        return BranchQuizEstimate(**payload).model_dump()
    return BranchQuizEstimatePublic(
        blockIds=payload['blockIds'],
        fitsBudget=payload['fitsBudget'],
        warnings=payload['warnings'],
    ).model_dump()


def serializza_risposta_quiz(record: dict[str, Any], *, is_admin: bool) -> dict[str, Any]:
    if is_admin:
        return BranchQuizResponse(**record).model_dump()
    return BranchQuizResponsePublic(
        quizId=record['quizId'],
        extractionId=record['extractionId'],
        idempotencyKey=record['idempotencyKey'],
        branchId=record['branchId'],
        nodeId=record.get('nodeId'),
        treeHash=record['treeHash'],
        attempt=record['attempt'],
        questionCount=record['questionCount'],
        questions=record['questions'],
        sources=record.get('sources', []),
        validation=record.get('validation'),
        warnings=record.get('warnings', []),
        createdAt=record['createdAt'],
        cached=bool(record.get('cached', False)),
        stale=bool(record.get('stale', False)),
    ).model_dump()
