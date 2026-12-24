"""Eccezioni di dominio per il sottosistema Duello Asincrono Pro."""
from __future__ import annotations


class DuelNotFound(Exception):
    """Duello non trovato o utente non partecipante."""


class DuelActiveLimitReached(Exception):
    """Superato il limite di sfide attive contemporanee per utente."""


class DuelSelfAccept(Exception):
    """Il creatore non può accettare la propria sfida."""


class DuelAlreadyAccepted(Exception):
    """La sfida ha già un avversario accettato."""


class DuelExpired(Exception):
    """Il duello è scaduto."""


class DuelNotOpen(Exception):
    """Il duello non è nello stato aperto richiesto."""


class DuelNotStarted(Exception):
    """La giocata non è stata avviata."""


class DuelAlreadySubmitted(Exception):
    """La giocata è già stata consegnata."""


class DuelTimeLimitExceeded(Exception):
    """Tempo massimo per la giocata superato."""


class DuelNotFinished(Exception):
    """Il duello non è ancora concluso per la visualizzazione dei risultati."""


class DuelNotCancellable(Exception):
    """Il duello non può essere annullato (non in stato in_attesa)."""
