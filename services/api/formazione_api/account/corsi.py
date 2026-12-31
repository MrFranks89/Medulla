"""Gestione salvataggio corsi utente e contatore rigenerazioni (Ordine 15, Blocco E.2)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .db import DB_OPERATIONAL_ERRORS, applica_migrazioni, db_transaction, open_db, resolve_db_path
from .duelli_regole import filtra_domande_eleggibili

logger = logging.getLogger("formazione_api.account")


class CoursesStorageError(RuntimeError):
    """Errore controllato di accesso/lettura database corsi (mai mascherato come lista vuota)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code

# Costante unificata per piano, configurabile
MAX_RIGENERAZIONI_PER_PIANO: dict[str, int] = {
    'normale': 3,
    'base': 3,
    'pro': 3,
    'ultra': 3,
}
DEFAULT_MAX_RIGENERAZIONI: int = 3


def max_rigenerazioni_piano(piano: Optional[str]) -> int:
    """Restituisce il numero massimo di rigenerazioni ammesse per il piano specificato."""
    if not piano:
        return DEFAULT_MAX_RIGENERAZIONI
    return MAX_RIGENERAZIONI_PER_PIANO.get(piano.lower(), DEFAULT_MAX_RIGENERAZIONI)


def salva_corso_utente(
    db_target: Path | str | None,
    user_id: str,
    extraction_id: str,
    piano: Optional[str] = None,
    stato: str = 'attivo',
    tipo: str = 'corso',
    raise_on_error: bool = False,
) -> None:
    """Registra o aggiorna un corso o una riga di estrazione associata all'account utente."""
    tipo_valido = 'estrazione' if tipo == 'estrazione' else 'corso'
    try:
        db_path = resolve_db_path(db_target)
        conn = open_db(db_path)
    except Exception as exc:
        logger.exception(
            "salva_corso_utente: impossibile aprire il database (user_id=%s, extraction_id=%s)",
            user_id,
            extraction_id,
        )
        if raise_on_error:
            raise CoursesStorageError(
                "COURSES_INDEX_WRITE_ERROR",
                "Impossibile registrare il corso nell'indice account.",
            ) from exc
        return
    now = datetime.now(timezone.utc).isoformat()
    max_rig = max_rigenerazioni_piano(piano)

    def _esegui() -> None:
        with db_transaction(conn):
            cur = conn.execute(
                "SELECT extraction_id FROM corsi_utente WHERE extraction_id = ? AND user_id = ?",
                (extraction_id, user_id),
            )
            if cur.fetchone():
                conn.execute(
                    """
                    UPDATE corsi_utente
                    SET stato = ?, tipo = ?, aggiornato_il = ?
                    WHERE extraction_id = ? AND user_id = ?
                    """,
                    (stato, tipo_valido, now, extraction_id, user_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO corsi_utente (extraction_id, user_id, stato, tipo, creato_il, aggiornato_il)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (extraction_id, user_id, stato, tipo_valido, now, now),
                )
            conn.execute(
                """
                INSERT OR IGNORE INTO rigenerazioni_corsi (extraction_id, user_id, rigenerazioni_usate, max_rigenerazioni, creato_il, aggiornato_il)
                VALUES (?, ?, 0, ?, ?, ?)
                """,
                (extraction_id, user_id, max_rig, now, now),
            )

    try:
        try:
            _esegui()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            _esegui()
    except Exception as exc:
        logger.exception(
            "salva_corso_utente: errore scrittura database (user_id=%s, extraction_id=%s)",
            user_id,
            extraction_id,
        )
        if raise_on_error:
            raise CoursesStorageError(
                "COURSES_INDEX_WRITE_ERROR",
                "Impossibile registrare il corso nell'indice account.",
            ) from exc
    finally:
        conn.close()


def puo_rigenerare(
    db_target: Path | str | None,
    user_id: str,
    extraction_id: str,
) -> tuple[bool, int, int]:
    """Verifica se l'utente può rigenerare il corso.

    Ritorna: (ammesso, usate, massime).
    """
    try:
        db_path = resolve_db_path(db_target)
        conn = open_db(db_path)
    except Exception:
        logger.exception("puo_rigenerare: db open error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        return (True, 0, DEFAULT_MAX_RIGENERAZIONI)

    def _esegui() -> tuple[bool, int, int]:
        cur = conn.execute(
            "SELECT rigenerazioni_usate, max_rigenerazioni FROM rigenerazioni_corsi WHERE extraction_id = ? AND user_id = ?",
            (extraction_id, user_id),
        )
        row = cur.fetchone()
        if not row:
            return (True, 0, DEFAULT_MAX_RIGENERAZIONI)
        usate = int(row["rigenerazioni_usate"])
        max_rig = int(row["max_rigenerazioni"])
        return (usate < max_rig, usate, max_rig)

    try:
        try:
            return _esegui()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            return _esegui()
    except Exception:
        logger.exception("puo_rigenerare: db read error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        return (True, 0, DEFAULT_MAX_RIGENERAZIONI)
    finally:
        conn.close()


def consuma_rigenerazione(
    db_target: Path | str | None,
    user_id: str,
    extraction_id: str,
) -> tuple[bool, int, int]:
    """Incrementa il contatore delle rigenerazioni se nei limiti.

    Ritorna: (riuscito, usate_dopo, massime).
    """
    try:
        db_path = resolve_db_path(db_target)
        conn = open_db(db_path)
    except Exception:
        logger.exception("consuma_rigenerazione: db open error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        return (True, 1, DEFAULT_MAX_RIGENERAZIONI)
    now = datetime.now(timezone.utc).isoformat()

    def _esegui() -> tuple[bool, int, int]:
        with db_transaction(conn):
            cur = conn.execute(
                "SELECT rigenerazioni_usate, max_rigenerazioni FROM rigenerazioni_corsi WHERE extraction_id = ? AND user_id = ?",
                (extraction_id, user_id),
            )
            row = cur.fetchone()
            if not row:
                conn.execute(
                    """
                    INSERT INTO rigenerazioni_corsi (extraction_id, user_id, rigenerazioni_usate, max_rigenerazioni, creato_il, aggiornato_il)
                    VALUES (?, ?, 1, ?, ?, ?)
                    """,
                    (extraction_id, user_id, DEFAULT_MAX_RIGENERAZIONI, now, now),
                )
                return (True, 1, DEFAULT_MAX_RIGENERAZIONI)
            usate = int(row["rigenerazioni_usate"])
            max_rig = int(row["max_rigenerazioni"])
            if usate >= max_rig:
                return (False, usate, max_rig)
            nuove_usate = usate + 1
            conn.execute(
                """
                UPDATE rigenerazioni_corsi
                SET rigenerazioni_usate = ?, aggiornato_il = ?
                WHERE extraction_id = ? AND user_id = ?
                """,
                (nuove_usate, now, extraction_id, user_id),
            )
            return (True, nuove_usate, max_rig)

    try:
        try:
            return _esegui()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            return _esegui()
    except Exception:
        logger.exception("consuma_rigenerazione: db write error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        return (True, 1, DEFAULT_MAX_RIGENERAZIONI)
    finally:
        conn.close()


def elenco_corsi_utente(
    db_target: Path | str | None,
    user_id: str,
    store=None,
) -> list[dict]:
    """Restituisce l'elenco dei corsi salvati per l'utente; propaga CoursesStorageError su errori DB."""
    try:
        db_path = resolve_db_path(db_target)
        conn = open_db(db_path)
    except Exception as exc:
        logger.exception("elenco_corsi_utente: impossibile aprire il database (user_id=%s)", user_id)
        raise CoursesStorageError(
            "COURSES_DB_UNAVAILABLE",
            "Servizio corsi temporaneamente non disponibile. Riprova tra qualche istante.",
        ) from exc

    def _esegui() -> list[dict]:
        cur = conn.execute(
            """
            SELECT cu.extraction_id, cu.stato, cu.creato_il, cu.aggiornato_il,
                   COALESCE(rc.rigenerazioni_usate, 0) AS rigenerazioni_usate,
                   COALESCE(rc.max_rigenerazioni, 3) AS max_rigenerazioni
            FROM corsi_utente cu
            LEFT JOIN rigenerazioni_corsi rc ON cu.extraction_id = rc.extraction_id AND cu.user_id = rc.user_id
            WHERE cu.user_id = ? AND cu.stato != 'eliminato' AND cu.tipo = 'corso'
            ORDER BY cu.aggiornato_il DESC
            """,
            (user_id,),
        )
        righe = cur.fetchall()
        corsi = []
        for r in righe:
            ext_id = r["extraction_id"]
            titolo = "Corso di formazione"
            modules_count: int | None = None
            questions_count: int | None = None
            duel_eligible_count: int | None = None
            stato_corso = r['stato']
            metadata_status = 'ok'
            metadata_warning: str | None = None
            if store is not None:
                try:
                    course_file = store.load(ext_id, 'course.json')
                    draft_file = None if course_file else store.load(ext_id, 'draft.json')
                    if course_file:
                        stato_corso = 'published'
                        c = course_file
                    elif draft_file:
                        stato_corso = 'draft'
                        c = draft_file
                    else:
                        c = None
                        metadata_status = 'missing_files'
                        metadata_warning = 'File del corso non trovati nello storage: riprova o contatta il supporto.'
                    course_obj = c.get('course') if isinstance(c, dict) and isinstance(c.get('course'), dict) else (c if isinstance(c, dict) else None)
                    if course_obj:
                        titolo = course_obj.get('title', titolo)
                        if isinstance(course_obj.get('modules'), list):
                            modules_count = len(course_obj['modules'])
                        if isinstance(course_obj.get('questions'), list):
                            qs_list = course_obj['questions']
                            questions_count = len(qs_list)
                            duel_eligible_count = len(filtra_domande_eleggibili(qs_list))
                    elif c is not None:
                        metadata_status = 'unreadable'
                        metadata_warning = 'Metadati del corso danneggiati o non leggibili.'
                except Exception:
                    metadata_status = 'unreadable'
                    metadata_warning = 'Metadati o file del corso temporaneamente non leggibili.'
                    logger.warning(
                        "elenco_corsi_utente: metadati file non leggibili (user_id=%s, extraction_id=%s)",
                        user_id,
                        ext_id,
                        exc_info=True,
                    )
            corsi.append({
                'extractionId': ext_id,
                'title': titolo,
                'status': stato_corso,
                'metadataStatus': metadata_status,
                'metadataWarning': metadata_warning,
                'createdAt': r['creato_il'],
                'updatedAt': r['aggiornato_il'],
                'modulesCount': modules_count,
                'questionsCount': questions_count,
                'duelEligibleQuestionsCount': duel_eligible_count,
                'rigenerazioniUsate': int(r['rigenerazioni_usate']),
                'maxRigenerazioni': int(r['max_rigenerazioni']),
                'rigenerazioniRimanenti': max(0, int(r['max_rigenerazioni']) - int(r['rigenerazioni_usate'])),
            })
        return corsi

    try:
        try:
            return _esegui()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            return _esegui()
    except CoursesStorageError:
        raise
    except Exception as exc:
        logger.exception("elenco_corsi_utente: errore lettura database (user_id=%s)", user_id)
        raise CoursesStorageError(
            "COURSES_DB_UNAVAILABLE",
            "Servizio corsi temporaneamente non disponibile. Riprova tra qualche istante.",
        ) from exc
    finally:
        conn.close()


def elimina_corso_utente(
    db_target: Path | str | None,
    user_id: str,
    extraction_id: str,
    store=None,
) -> bool:
    """Marca un corso come eliminato per l'utente e rimuove i relativi file corso/bozza su disco."""
    try:
        db_path = resolve_db_path(db_target)
        conn = open_db(db_path)
    except Exception:
        logger.exception("elimina_corso_utente: db open error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        raise

    now = datetime.now(timezone.utc).isoformat()

    def _esegui() -> bool:
        with db_transaction(conn):
            cur = conn.execute(
                "SELECT extraction_id FROM corsi_utente WHERE extraction_id = ? AND user_id = ? AND stato != 'eliminato'",
                (extraction_id, user_id),
            )
            if not cur.fetchone():
                return False
            conn.execute(
                "UPDATE corsi_utente SET stato = 'eliminato', aggiornato_il = ? WHERE extraction_id = ? AND user_id = ?",
                (now, extraction_id, user_id),
            )
            return True

    trovato = False
    try:
        try:
            trovato = _esegui()
        except DB_OPERATIONAL_ERRORS:
            applica_migrazioni(conn)
            trovato = _esegui()
    except Exception:
        logger.exception("elimina_corso_utente: db error (user_id=%s, extraction_id=%s)", user_id, extraction_id)
        raise
    finally:
        conn.close()

    if trovato and store is not None:
        for suffix in ('course.json', 'draft.json'):
            try:
                if hasattr(store, 'delete'):
                    store.delete(extraction_id, suffix)
                else:
                    p = store.path(extraction_id, suffix)
                    if p.exists():
                        p.unlink(missing_ok=True)
            except Exception:
                logger.warning(
                    "elimina_corso_utente: errore rimozione file %s (user_id=%s, extraction_id=%s)",
                    suffix,
                    user_id,
                    extraction_id,
                    exc_info=True,
                )
    return trovato
