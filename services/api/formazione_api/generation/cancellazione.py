"""Annullamento cooperativo di generazione del corso e mappa concettuale.

Richiesta del committente del 21 dicembre 2026: un pulsante «Interrompi» deve fermare
davvero la lavorazione sul server, non solo l'attesa dell'app, così la spesa in token
si ferma al blocco già pagato. Il meccanismo è cooperativo: la rotta di annullamento
registra una chiave; il ciclo a blocchi (pipeline.generate, concept_multiblock) la
controlla prima di ogni nuovo blocco e si interrompe con GenerationError('cancelled').
I blocchi già salvati restano riutilizzabili (ripresa_generazione.py, cache della mappa).

Il registro è in memoria: vale per il processo che sta generando. Con più istanze
dietro bilanciatore l'annullamento va indirizzato alla stessa istanza; in locale e
nelle installazioni a istanza singola (Render, VPS) è sempre vero.
"""
import threading

_lock = threading.Lock()
_richieste: set[str] = set()


def chiave(user_id: str, identifier: str, tipo: str) -> str:
    """Chiave dell'operazione: utente + estrazione + tipo ('corso' o 'mappa')."""
    return f'{user_id}:{identifier}:{tipo}'


def pulisci(k: str) -> None:
    """A inizio operazione: nessun annullamento residuo da una corsa precedente."""
    with _lock:
        _richieste.discard(k)


def chiedi(k: str) -> None:
    """Registra la richiesta di annullamento; il ciclo la vedrà al blocco successivo."""
    with _lock:
        _richieste.add(k)


def chiesto(k: str) -> bool:
    with _lock:
        return k in _richieste
