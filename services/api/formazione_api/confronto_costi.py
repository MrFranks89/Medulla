"""Confronto costi del pannello di sviluppo (richiesta del committente del 3 dicembre 2026).

Accanto a «Genera il corso» l'app mostra sei riquadri: il contatore dei token necessari/spesi e
quanto sarebbe costata la stessa generazione con i modelli di MODELLI_CONFRONTO. Il sesto riquadro
(Groq) è il fornitore gratuito usato in sviluppo. I prezzi sono quelli letti alla fonte in
formazione_api/config/prezzi.json (measurement/prezzi.py).
"""
from decimal import ROUND_CEILING, Decimal

from .measurement import preventivo as pv
from .measurement.prezzi import PREZZI, PrezzoMancante, carica, prezzo

MODELLI_CONFRONTO = (
    ('Kimi', 'moonshot', 'kimi-k3.1-pro'),
    ('Haiku', 'anthropic', 'claude-haiku-5-5'),
    ('Luna', 'openai', 'gpt-6-luna'),
    ('Gemini Neon', 'gemini', 'gemini-4-neon'),
    ('Groq', 'groq', 'openai/gpt-oss-120b'),
)


def costi_confronto(token_ingresso: int, token_uscita: int) -> list[dict]:
    """Costo indicativo della stessa generazione con i modelli di MODELLI_CONFRONTO, calcolato sui
    token massimi della stima (stessa base per tutti: tariffa d'ingresso più alta, uscita piena e
    moltiplicatore massimo del fornitore). Un modello senza prezzo in prezzi.json è saltato."""
    prezzi = carica(PREZZI)
    risultato = []
    for etichetta, fornitore, modello in MODELLI_CONFRONTO:
        try:
            listino = prezzo(prezzi, fornitore, modello)
        except PrezzoMancante:
            continue
        costo = pv.costo_tentativo(token_ingresso, token_uscita, listino)
        risultato.append({'label': etichetta, 'provider': fornitore, 'model': modello,
                          'costUsd': str(costo.quantize(Decimal('0.0001'), rounding=ROUND_CEILING)),
                          'free': listino.gratuito})
    return risultato
