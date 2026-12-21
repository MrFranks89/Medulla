"""OCR come comportamento predefinito (richiesta del committente del 21 dicembre 2026,
versione VPS Aruba): sulle installazioni con i modelli di lettura disponibili le pagine
scansionate vengono lette subito con l'OCR invece di mostrare gli avvisi «probabile
scansione: richiede OCR» ed «Estrazione nativa: immagini e contenuto visivo non
interpretati». Si attiva con la variabile d'ambiente OCR_AUTO_DEFAULT=1; senza i modelli
docling sul disco l'attivazione non ha effetto e gli avvisi restano (onestà dello stato).
"""
import os

# Avviso nativo soppresso quando l'OCR è il predefinito (pagine_non_lette.py, extractors.py).
AVVISO_NATIVO_IMMAGINI = 'Estrazione nativa: immagini e contenuto visivo non interpretati'


def ocr_automatico_attivo() -> bool:
    """Vero solo se l'operatore lo ha attivato E i modelli docling sono importabili."""
    if os.environ.get('OCR_AUTO_DEFAULT', '').strip().lower() not in ('1', 'true', 'yes', 'on'):
        return False
    try:
        import docling  # noqa: F401
        return True
    except Exception:
        return False


def filtra_avvisi_nativi(warnings: list[str]) -> list[str]:
    """Toglie l'avviso «immagini non interpretati» dell'estrazione nativa: con l'OCR
    predefinito il contenuto visivo viene letto alla richiesta successiva o non serve."""
    return [w for w in warnings if not w.startswith(AVVISO_NATIVO_IMMAGINI)]
