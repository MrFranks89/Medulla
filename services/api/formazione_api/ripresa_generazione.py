"""Ripresa di una generazione interrotta: checkpoint duraturi e attesa Retry-After lato server."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
from pathlib import Path

from .generation import instructions, validazione
from .generation.errors import GenerationError
from .generation.instructions import materiale
from .generation.qualita_contenuto import QUALITY_RULES_VERSION
from .measurement import preventivo as pv
from .storage_backend import StorageBackendError

SUFFISSO = 'ripresa-generazione.json'
VERSIONE = 2


def _hash(valore) -> str:
    testo = valore if isinstance(valore, str) else json.dumps(valore, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(testo.encode('utf-8')).hexdigest()


def impronta_comune(fornitore: str, modello: str, validatore: tuple[str, str] | None, escluse) -> str:
    """Parte dell'impronta uguale per tutti i blocchi di una generazione."""
    voce_validatore = None
    if validatore is not None:
        nome, modello_validatore = validatore
        voce_validatore = dict(fornitore=nome, modello=modello_validatore,
                               istruzioni=_hash(validazione.ISTRUZIONI_VALIDATORE),
                               schema=_hash(validazione.RisposteValidatore.model_json_schema()),
                               uscitaMassima=validazione.MAX_OUTPUT_VALIDAZIONE)
    return _hash(dict(versione=VERSIONE, regoleQualita=QUALITY_RULES_VERSION, fornitore=fornitore, modello=modello,
                      istruzioni=_hash(instructions.ISTRUZIONI_DIDATTICHE),
                      schema=_hash(pv.schema_inviato(fornitore)), uscitaMassima=instructions.MAX_OUTPUT_TOKENS,
                      maxChars=pv.MAX_CHARS, maxChunks=pv.MAX_CHUNKS, validatore=voce_validatore,
                      pagineEscluse=sorted(escluse)))


def impronta_blocco(comune: str, chunk) -> str:
    """Impronta di un blocco: parte comune più materiale inviato al fornitore."""
    return _hash(dict(comune=comune, chunkId=chunk.id, materiale=materiale(chunk)))


def percorso(root, extraction_id) -> Path | None:
    if not isinstance(extraction_id, str) or not re.fullmatch(r'[a-f0-9]{32}', extraction_id):
        return None
    return Path(root) / f'{extraction_id}.{SUFFISSO}'


def cancella(root, extraction_id, store=None) -> None:
    if store is not None and hasattr(store, 'delete'):
        try:
            store.delete(extraction_id, SUFFISSO)
        except FileNotFoundError:
            pass
    if (file := percorso(root, extraction_id)) is not None:
        file.unlink(missing_ok=True)


def _vuoto() -> dict:
    return {'schemaVersion': 1, 'blocchi': {}}


class Ripresa:
    """Blocchi salvati e finestra di attesa (Retry-After) di una generazione, su Store o disco."""

    def __init__(self, root, extraction_id, comune: str, chunks, ignora_salvati: bool = False, store=None):
        self.file = percorso(root, extraction_id)
        self.store = store
        self.extraction_id = extraction_id
        self.comune, self.totale = comune, len(chunks)
        dati = _vuoto() if ignora_salvati else self._leggi()
        salvati = dati.get('blocchi', {})
        self.resume_at: str | None = dati.get('resumeAt') if isinstance(dati.get('resumeAt'), str) else None
        raw_ra = dati.get('retryAfterSeconds')
        self.retry_after_seconds: int | None = raw_ra if isinstance(raw_ra, int) and raw_ra > 0 else None
        self.validi = {}
        for i, chunk in enumerate(chunks, 1):
            voce = salvati.get(str(i))
            if voce and voce.get('impronta') == impronta_blocco(comune, chunk):
                self.validi[i] = voce

    def _usa_remoto(self) -> bool:
        return bool(
            self.store is not None
            and getattr(getattr(self.store, 'backend', None), 'is_remote', False)
            and isinstance(self.extraction_id, str)
            and re.fullmatch(r'[a-f0-9]{32}', self.extraction_id)
        )

    def _leggi(self) -> dict:
        # B3: con backend remoto configurato, nessun fallback silenzioso al file locale effimero.
        if self._usa_remoto():
            try:
                dati = self.store.read(self.extraction_id, SUFFISSO)
            except FileNotFoundError:
                return _vuoto()
            except StorageBackendError as err:
                raise GenerationError(
                    'checkpoint_unavailable',
                    'Impossibile leggere i progressi salvati dallo storage remoto. Riprova tra qualche istante.',
                ) from err
            except ValueError:
                return _vuoto()
            return dati if isinstance(dati, dict) and isinstance(dati.get('blocchi'), dict) else _vuoto()

        if self.store is not None and isinstance(self.extraction_id, str) and re.fullmatch(r'[a-f0-9]{32}', self.extraction_id):
            dati = self.store.load(self.extraction_id, SUFFISSO)
            if isinstance(dati, dict) and isinstance(dati.get('blocchi'), dict):
                return dati
        if self.file is None or not self.file.exists():
            return _vuoto()
        try:
            dati = json.loads(self.file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return _vuoto()
        return dati if isinstance(dati, dict) and isinstance(dati.get('blocchi'), dict) else _vuoto()

    def _scrivi(self, dati: dict) -> None:
        if self.store is not None and hasattr(self.store, 'save') and isinstance(self.extraction_id, str) and re.fullmatch(r'[a-f0-9]{32}', self.extraction_id):
            try:
                self.store.save(self.extraction_id, SUFFISSO, dati)
            except StorageBackendError as err:
                raise GenerationError(
                    'checkpoint_unavailable',
                    'Impossibile salvare il checkpoint sullo storage remoto.',
                ) from err
            return
        if self.file is None:
            return
        temporaneo = self.file.with_suffix('.tmp')
        temporaneo.write_text(json.dumps(dati, ensure_ascii=False), encoding='utf-8')
        os.replace(temporaneo, self.file)

    def da_generare(self, chunks) -> list:
        return [c for i, c in enumerate(chunks, 1) if i not in self.validi]

    def riprendi(self, i: int, chunk) -> dict | None:
        voce = self.validi.get(i)
        return voce if voce is not None and voce['impronta'] == impronta_blocco(self.comune, chunk) else None

    def conserva(self, i: int, chunk, voce: dict) -> None:
        """Scrive la voce del blocco i, subito e in modo atomico, azzerando eventuale cooldown scaduto."""
        voce = {**voce, 'impronta': impronta_blocco(self.comune, chunk)}
        self.validi[i] = voce
        self.resume_at = None
        self.retry_after_seconds = None
        if self.file is None and not self._usa_remoto():
            return
        dati = self._leggi()
        dati['blocchi'][str(i)] = voce
        dati.pop('resumeAt', None)
        dati.pop('retryAfterSeconds', None)
        self._scrivi(dati)

    def registra_attesa(self, resume_at: str | None, retry_after_seconds: int | None) -> None:
        """Salva la finestra di attesa (Retry-After) nel checkpoint persistente senza toccare i blocchi."""
        self.resume_at = resume_at
        self.retry_after_seconds = retry_after_seconds
        if self.file is None and not self._usa_remoto():
            return
        dati = self._leggi()
        if resume_at:
            dati['resumeAt'] = resume_at
        if retry_after_seconds is not None:
            dati['retryAfterSeconds'] = retry_after_seconds
        self._scrivi(dati)

    def attesa_residua(self, now_utc: datetime | None = None) -> dict | None:
        """Restituisce {retryAfterSeconds, resumeAt} se l'orologio server è ancora prima di resumeAt."""
        if not self.resume_at:
            return None
        try:
            target = datetime.fromisoformat(self.resume_at.replace('Z', '+00:00'))
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        now = now_utc or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        delta = (target.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds()
        if delta <= 0:
            return None
        return {
            'retryAfterSeconds': max(1, int(math.ceil(delta))),
            'resumeAt': target.astimezone(timezone.utc).isoformat(),
        }

    def ricomincia(self) -> None:
        self.validi = {}
        self.resume_at = None
        self.retry_after_seconds = None
        if self.store is not None and hasattr(self.store, 'delete') and isinstance(self.extraction_id, str) and re.fullmatch(r'[a-f0-9]{32}', self.extraction_id):
            try:
                self.store.delete(self.extraction_id, SUFFISSO)
            except FileNotFoundError:
                pass
        if self.file is not None:
            self.file.unlink(missing_ok=True)

    def stato(self, now_utc: datetime | None = None) -> dict:
        out: dict = dict(savedChunks=len(self.validi), totalChunks=self.totale)
        if attesa := self.attesa_residua(now_utc=now_utc):
            out.update(attesa)
        return out
