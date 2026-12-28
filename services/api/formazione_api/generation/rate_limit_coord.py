"""Coordinatore comune rate limit 429/TPM, Retry-After, backoff esponenziale e jitter (Parte C)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import math
import os
import random
import time
from typing import Any, Callable, TypeVar

from .errors import GenerationError

logger = logging.getLogger("formazione_api.ai_rate_limit")
T = TypeVar("T")

USER_FRIENDLY_429_MESSAGE = (
    "Il servizio AI è temporaneamente occupato. "
    "I progressi sono salvati; puoi riprendere senza ricominciare."
)


def max_rate_limit_retries() -> int:
    try:
        return max(0, min(10, int(os.getenv("AI_MAX_RATE_LIMIT_RETRIES", "3").strip())))
    except ValueError:
        return 3


def max_inline_wait_seconds() -> float:
    try:
        return max(0.0, min(120.0, float(os.getenv("AI_MAX_INLINE_WAIT_SECONDS", "5").strip())))
    except ValueError:
        return 5.0


def backoff_bounds() -> tuple[float, float]:
    try:
        base = max(0.1, float(os.getenv("AI_BACKOFF_BASE_SECONDS", "2.0").strip()))
    except ValueError:
        base = 2.0
    try:
        cap = max(base, float(os.getenv("AI_BACKOFF_MAX_SECONDS", "20.0").strip()))
    except ValueError:
        cap = 20.0
    return base, cap


def is_rate_limit_error(error: BaseException) -> bool:
    """Riconosce in modo uniforme errori HTTP 429 / rate limit del provider."""
    if isinstance(error, GenerationError):
        if error.code == "rate_limit_cooldown":
            return True
        causa = error.causa if isinstance(error.causa, dict) else {}
        if causa.get("statoHttp") == 429 or causa.get("tipo") == "rate_limit":
            return True
        if error.retry_after_seconds is not None:
            return True
    if getattr(error, "status_code", None) == 429:
        return True
    txt = str(error).lower()
    return "429" in txt or "rate limit" in txt or "tokens per minute" in txt


def estrai_retry_after_secondi(error: BaseException, *, clock_fn: Callable[[], float] | None = None) -> float | None:
    """Estrae i secondi di attesa da Retry-After / retry_after_seconds / resume_at."""
    now_ts = clock_fn() if clock_fn else time.time()
    if isinstance(error, GenerationError):
        if error.retry_after_seconds is not None and error.retry_after_seconds > 0:
            return float(error.retry_after_seconds)
        if error.resume_at:
            try:
                dt = datetime.fromisoformat(str(error.resume_at).replace("Z", "+00:00"))
                delta = dt.timestamp() - now_ts
                if delta > 0:
                    return float(delta)
            except ValueError:
                pass
        causa = error.causa if isinstance(error.causa, dict) else {}
        for key in ("retryAfterSeconds", "retry_after_seconds", "retryAfter"):
            raw = causa.get(key)
            if raw is not None:
                try:
                    val = float(raw)
                    if val > 0:
                        return val
                except (TypeError, ValueError):
                    pass
    raw_attr = getattr(error, "retry_after_seconds", None)
    if raw_attr is not None:
        try:
            val = float(raw_attr)
            if val > 0:
                return val
        except (TypeError, ValueError):
            pass
    return None


def calcola_attesa_secondi(
    attempt: int,
    retry_after: float | None,
    *,
    jitter_fn: Callable[[float, float], float] | None = None,
) -> float:
    """Rispetta Retry-After se noto; altrimenti backoff esponenziale con jitter e tetto massimo."""
    if retry_after is not None and retry_after > 0:
        return float(retry_after)
    base, cap = backoff_bounds()
    exp_wait = min(cap, base * (2 ** max(0, attempt)))
    jf = jitter_fn or random.uniform
    jitter = max(0.0, float(jf(0.0, min(1.0, base * 0.5))))
    return min(cap, exp_wait + jitter)


def _resume_iso(wait_seconds: float, clock_fn: Callable[[], float] | None) -> str:
    now_ts = clock_fn() if clock_fn else time.time()
    dt = datetime.fromtimestamp(now_ts + max(1.0, wait_seconds), tz=timezone.utc)
    return dt.isoformat()


def _solleva_cooldown(
    error: BaseException,
    wait_int: int,
    resume_at: str,
) -> GenerationError:
    if isinstance(error, GenerationError):
        if error.retry_after_seconds is None:
            error.retry_after_seconds = wait_int
        if not error.resume_at:
            error.resume_at = resume_at
        return error
    return GenerationError(
        "provider_rate_limit",
        USER_FRIENDLY_429_MESSAGE,
        causa={"statoHttp": 429, "tipo": "rate_limit"},
        retry_after_seconds=wait_int,
        resume_at=resume_at,
    )


def attendi_prima_di_dimezzare(
    error: BaseException,
    *,
    chunk_id: str,
    dimezzamento: int,
    max_inline_wait_s: float | None = None,
    on_waiting_retry: Callable[[int, str], None] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    clock_fn: Callable[[], float] | None = None,
    jitter_fn: Callable[[float, float], float] | None = None,
) -> float:
    """Attende la finestra Retry-After o backoff prima di lanciare i sotto-blocchi dopo 429/TPM."""
    if not is_rate_limit_error(error):
        return 0.0
    retry_after = estrai_retry_after_secondi(error, clock_fn=clock_fn)
    wait_s = calcola_attesa_secondi(dimezzamento, retry_after, jitter_fn=jitter_fn)
    wait_int = max(1, int(math.ceil(wait_s)))
    resume_at = _resume_iso(wait_s, clock_fn)
    inline_cap = max_inline_wait_seconds() if max_inline_wait_s is None else float(max_inline_wait_s)

    logger.info(
        "ai_rate_limit_split_wait chunk=%s split=%d wait_s=%.2f inline_cap=%.2f",
        chunk_id,
        dimezzamento,
        wait_s,
        inline_cap,
    )
    if wait_s > inline_cap:
        raise _solleva_cooldown(error, wait_int, resume_at) from error

    if on_waiting_retry is not None:
        on_waiting_retry(wait_int, resume_at)
    (sleep_fn or time.sleep)(wait_s)
    return wait_s


def esegui_con_coordinamento_rate_limit(
    call_fn: Callable[[], T],
    *,
    chunk_id: str,
    max_retries: int | None = None,
    max_inline_wait_s: float | None = None,
    on_waiting_retry: Callable[[int, str], None] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    clock_fn: Callable[[], float] | None = None,
    jitter_fn: Callable[[float, float], float] | None = None,
) -> T:
    """Esegue una chiamata AI coordinando Retry-After / backoff con jitter e limite tentativi."""
    retries = max_rate_limit_retries() if max_retries is None else max(0, int(max_retries))
    inline_cap = max_inline_wait_seconds() if max_inline_wait_s is None else float(max_inline_wait_s)
    sleeper = sleep_fn or time.sleep

    attempt = 0
    while True:
        try:
            return call_fn()
        except BaseException as error:
            if not is_rate_limit_error(error):
                raise
            retry_after = estrai_retry_after_secondi(error, clock_fn=clock_fn)
            wait_s = calcola_attesa_secondi(attempt, retry_after, jitter_fn=jitter_fn)
            wait_int = max(1, int(math.ceil(wait_s)))
            resume_at = _resume_iso(wait_s, clock_fn)

            if attempt >= retries or wait_s > inline_cap:
                logger.warning(
                    "ai_rate_limit_exhausted chunk=%s attempt=%d/%d wait_s=%.2f outcome=rate_limit_cooldown",
                    chunk_id,
                    attempt,
                    retries,
                    wait_s,
                )
                raise _solleva_cooldown(error, wait_int, resume_at) from error

            logger.info(
                "ai_rate_limit_wait chunk=%s attempt=%d/%d wait_s=%.2f state=waiting_retry",
                chunk_id,
                attempt + 1,
                retries,
                wait_s,
            )
            if on_waiting_retry is not None:
                on_waiting_retry(wait_int, resume_at)
            sleeper(wait_s)
            attempt += 1
