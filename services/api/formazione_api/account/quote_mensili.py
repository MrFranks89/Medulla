"""Gestione quote mensili commerciali (Europe/Rome) separate dagli slot tecnici (A2, C3, C5)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel

from .config import get_tetto_corsi_extra, is_auth_required
from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .policy import is_admin_utente, periodo_mensile_rome, policy_per_utente


class QuotaMensileStato(BaseModel):
    periodo_mese: str
    rinnovo_il: str
    corsi_usati_mese: int
    limite_mensile_base: int | None
    corsi_extra_referral: int
    limite_mensile_effettivo: int | None
    corsi_residui_mese: int | None
    materiali_attivi: int
    quiz_usati_mese: int
    limite_quiz_mensile: int | None
    upload_consuma_corso: bool
    cancellazione_non_ripristina_quota: bool = True


class MonthlyQuotaReached(Exception):
    """Sollevata quando la quota mensile commerciale è esaurita."""

    def __init__(self, stato: QuotaMensileStato, piano: str, referral_disponibile: bool):
        self.stato = stato
        self.piano = piano
        self.referral_disponibile = referral_disponibile
        super().__init__(
            f"Hai esaurito i corsi disponibili per questo mese ({stato.corsi_usati_mese} su "
            f"{stato.limite_mensile_effettivo}). Prossimo rinnovo: {stato.rinnovo_il}."
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "code": "COURSE_LIMIT_REACHED",
            "message": str(self),
            "limite_base": self.stato.limite_mensile_base or 0,
            "corsi_extra_referral": self.stato.corsi_extra_referral,
            "limite_effettivo": self.stato.limite_mensile_effettivo or 0,
            "corsi_usati": self.stato.corsi_usati_mese,
            "piano": self.piano,
            "referral_disponibile": self.referral_disponibile,
            "periodo_mese": self.stato.periodo_mese,
            "rinnovo_il": self.stato.rinnovo_il,
        }


def _apri_e_assicura(db_target: Path | str | None):
    conn = open_db(resolve_db_path(db_target))
    try:
        conn.execute("SELECT 1 FROM quote_mensili LIMIT 1").fetchone()
    except DB_OPERATIONAL_ERRORS:
        applica_migrazioni(conn)
    return conn


def _calcola_stato_su_conn(
    conn: Any,
    utente: Any,
    now_utc: datetime | None = None,
) -> QuotaMensileStato:
    periodo, _, prossimo_rinnovo = periodo_mensile_rome(now_utc)
    pol = policy_per_utente(utente)
    user_id = getattr(utente, "user_id", "local")
    extra_ref = int(getattr(utente, "corsi_extra_referral", 0) or 0)

    r_mese = conn.execute(
        "SELECT COUNT(*) AS c FROM quote_mensili WHERE user_id = ? AND periodo_mese = ?",
        (user_id, periodo),
    ).fetchone()
    usati_mese = int(r_mese["c"]) if r_mese else 0

    r_mat = conn.execute(
        "SELECT COUNT(DISTINCT resource_id) AS c FROM storage_oggetti WHERE user_id = ? AND suffix = 'document.json'",
        (user_id,),
    ).fetchone()
    materiali_attivi = int(r_mat["c"]) if r_mat else 0

    r_quiz = conn.execute(
        "SELECT quiz_usati FROM quiz_utilizzo_mensile WHERE user_id = ? AND periodo_mese = ?",
        (user_id, periodo),
    ).fetchone()
    quiz_usati = int(r_quiz["quiz_usati"]) if r_quiz else 0

    override_limite = getattr(utente, "limite_corsi", None)
    if pol.is_admin or pol.corsi_al_mese is None:
        limite_base = None
    elif override_limite is not None:
        limite_base = int(override_limite)
    else:
        limite_base = pol.corsi_al_mese

    if limite_base is None:
        limite_effettivo = None
        residui = None
    else:
        limite_effettivo = limite_base + extra_ref
        residui = max(0, limite_effettivo - usati_mese)

    return QuotaMensileStato(
        periodo_mese=periodo,
        rinnovo_il=prossimo_rinnovo.isoformat(),
        corsi_usati_mese=usati_mese,
        limite_mensile_base=limite_base,
        corsi_extra_referral=extra_ref,
        limite_mensile_effettivo=limite_effettivo,
        corsi_residui_mese=residui,
        materiali_attivi=materiali_attivi,
        quiz_usati_mese=quiz_usati,
        limite_quiz_mensile=pol.limite_quiz_mensile,
        upload_consuma_corso=pol.upload_consuma_corso,
    )


def ottieni_quota_mensile(
    db_target: Path | str | None,
    utente: Any,
    now_utc: datetime | None = None,
) -> QuotaMensileStato:
    """Restituisce lo stato autorevole della quota mensile commerciale per l'utente."""
    conn = _apri_e_assicura(db_target)
    try:
        return _calcola_stato_su_conn(conn, utente, now_utc=now_utc)
    finally:
        conn.close()


def consuma_quota_mensile_con_esito(
    db_target: Path | str | None,
    utente: Any,
    *,
    resource_id: str,
    tipo_evento: str,
    now_utc: datetime | None = None,
) -> tuple[QuotaMensileStato, bool]:
    """Consuma in modo atomico e idempotente 1 corso; ritorna (stato, nuova_consumazione)."""
    if not is_auth_required() or utente is None or getattr(utente, "user_id", "local") == "local":
        return ottieni_quota_mensile(db_target, utente, now_utc=now_utc), False

    pol = policy_per_utente(utente)
    periodo, _, _ = periodo_mensile_rome(now_utc)
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    user_id = utente.user_id

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            gia = conn.execute(
                "SELECT 1 FROM quote_mensili WHERE user_id = ? AND periodo_mese = ? AND resource_id = ?",
                (user_id, periodo, resource_id),
            ).fetchone()
            if gia:
                return _calcola_stato_su_conn(conn, utente, now_utc=now_utc), False

            stato = _calcola_stato_su_conn(conn, utente, now_utc=now_utc)
            if stato.limite_mensile_effettivo is not None and stato.corsi_usati_mese >= stato.limite_mensile_effettivo:
                tetto = get_tetto_corsi_extra()
                ref_disp = (pol.piano == "base") and (stato.corsi_extra_referral < tetto)
                raise MonthlyQuotaReached(stato, pol.piano, ref_disp)

            conn.execute(
                """
                INSERT INTO quote_mensili (user_id, periodo_mese, resource_id, tipo_evento, creato_il)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, periodo, resource_id, tipo_evento, now_iso),
            )
            return _calcola_stato_su_conn(conn, utente, now_utc=now_utc), True
    finally:
        conn.close()


def consuma_quota_mensile(
    db_target: Path | str | None,
    utente: Any,
    *,
    resource_id: str,
    tipo_evento: str,
    now_utc: datetime | None = None,
) -> QuotaMensileStato:
    """Consuma in modo atomico e idempotente 1 corso della quota mensile (C3, C5)."""
    stato, _ = consuma_quota_mensile_con_esito(
        db_target,
        utente,
        resource_id=resource_id,
        tipo_evento=tipo_evento,
        now_utc=now_utc,
    )
    return stato


def annulla_quota_upload_fallito(
    db_target: Path | str | None,
    utente: Any,
    *,
    resource_id: str,
    now_utc: datetime | None = None,
) -> None:
    """Compensa SOLO un upload fallito tecnicamente prima della conferma (mai su eliminazione utente)."""
    if not is_auth_required() or utente is None or getattr(utente, "user_id", "local") == "local":
        return
    periodo, _, _ = periodo_mensile_rome(now_utc)
    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            conn.execute(
                "DELETE FROM quote_mensili WHERE user_id = ? AND periodo_mese = ? AND resource_id = ?",
                (utente.user_id, periodo, resource_id),
            )
    finally:
        conn.close()


def consuma_quiz_piano(
    db_target: Path | str | None,
    utente: Any,
    *,
    quantita: int = 1,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Verifica e registra l'utilizzo quiz per piano Base (C1/C4). Pro/Ultra/Admin illimitati."""
    pol = policy_per_utente(utente)
    periodo, _, prossimo_rinnovo = periodo_mensile_rome(now_utc)
    if not is_auth_required() or is_admin_utente(utente) or pol.permessi.quiz_illimitati:
        return {
            "consentito": True,
            "illimitati": True,
            "quizUsati": 0,
            "limiteQuiz": None,
            "rinnovoIl": prossimo_rinnovo.isoformat(),
        }

    limite = pol.limite_quiz_mensile or 0
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    user_id = utente.user_id

    conn = _apri_e_assicura(db_target)
    try:
        with db_transaction(conn):
            row = conn.execute(
                "SELECT quiz_usati FROM quiz_utilizzo_mensile WHERE user_id = ? AND periodo_mese = ?",
                (user_id, periodo),
            ).fetchone()
            usati = int(row["quiz_usati"]) if row else 0
            if usati + quantita > limite:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "QUIZ_LIMIT_REACHED",
                        "message": f"Hai raggiunto il limite di {limite} quiz mensili del piano Base.",
                        "piano": pol.piano,
                        "quizUsati": usati,
                        "limiteQuiz": limite,
                        "rinnovoIl": prossimo_rinnovo.isoformat(),
                    },
                )
            nuovi = usati + quantita
            conn.execute(
                """
                INSERT OR REPLACE INTO quiz_utilizzo_mensile (user_id, periodo_mese, quiz_usati, aggiornato_il)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, periodo, nuovi, now_iso),
            )
            return {
                "consentito": True,
                "illimitati": False,
                "quizUsati": nuovi,
                "limiteQuiz": limite,
                "rinnovoIl": prossimo_rinnovo.isoformat(),
            }
    finally:
        conn.close()
