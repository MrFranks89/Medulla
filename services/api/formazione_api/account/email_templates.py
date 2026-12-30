"""Template HTML in stile sito Medulla / Francas per le email di invito (fallback plain-text sempre presente)."""
from __future__ import annotations

import html
import re

_HTTPS_URL_RE = re.compile(r"(https://[^\s<>\"']+)", re.IGNORECASE)


def costruisci_html_invito_da_testo(oggetto: str, corpo_testo: str) -> str | None:
    """Costruisce il corpo HTML dell'email di invito coerente con la palette del sito Medulla/Francas.

    Non aggiunge mai promesse di voucher o sconti all'invitato; effettua escape HTML rigoroso
    di tutti i campi dinamici (oggetto, messaggio, link).
    """
    testo = (corpo_testo or "").strip()
    if not testo:
        return None

    match = _HTTPS_URL_RE.search(testo)
    if not match:
        return None

    link_raw = match.group(1).strip()
    intro_raw = _HTTPS_URL_RE.sub("", testo).strip()
    if not intro_raw:
        intro_raw = "Sei stato invitato a iscriverti a Medulla."

    title_safe = html.escape((oggetto or "Invito a Medulla").strip(), quote=True)
    intro_safe = "<br>".join(
        html.escape(line.strip(), quote=True) for line in intro_raw.splitlines() if line.strip()
    )
    link_safe = html.escape(link_raw, quote=True)

    return (
        "<!DOCTYPE html>"
        '<html lang="it">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f"<title>{title_safe}</title>"
        "</head>"
        '<body style="margin:0;padding:0;background-color:#f3f7f8;'
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
        'color:#3D4B3F;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background-color:#f3f7f8;padding:28px 16px;">'
        '<tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;background-color:#ffffff;border:1px solid #d8dfd9;'
        'border-radius:16px;overflow:hidden;">'
        '<tr><td style="background-color:#01401A;height:6px;font-size:0;line-height:0;">&nbsp;</td></tr>'
        '<tr><td style="padding:26px 28px 14px 28px;border-bottom:1px solid #E3EFE7;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        '<td style="vertical-align:middle;">'
        '<div style="font-size:24px;font-weight:800;color:#000000;letter-spacing:-0.3px;">Medulla</div>'
        '<div style="font-size:13px;color:#55625a;margin-top:2px;">Il sapere, un passo alla volta.</div>'
        "</td>"
        '<td align="right" style="vertical-align:middle;">'
        '<span style="display:inline-block;background-color:#E3EFE7;color:#01401A;'
        'font-size:12px;font-weight:700;padding:6px 12px;border-radius:999px;">Invito</span>'
        "</td>"
        "</tr></table>"
        "</td></tr>"
        '<tr><td style="padding:26px 28px 24px 28px;">'
        f'<h1 style="margin:0 0 14px 0;font-size:20px;line-height:1.3;color:#14213B;font-weight:700;">{title_safe}</h1>'
        f'<p style="margin:0 0 22px 0;font-size:15px;line-height:1.6;color:#3D4B3F;">{intro_safe}</p>'
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 22px 0;"><tr>'
        '<td style="border-radius:10px;background-color:#01401A;">'
        f'<a href="{link_safe}" target="_blank" rel="noopener noreferrer" '
        'style="display:inline-block;padding:13px 24px;font-size:15px;font-weight:700;'
        'color:#ffffff;text-decoration:none;border-radius:10px;">Accetta l&#39;invito su Medulla</a>'
        "</td></tr></table>"
        '<div style="background-color:#E3EFE7;border:1px solid #d8dfd9;border-radius:10px;'
        'padding:12px 14px;font-size:12px;line-height:1.5;color:#55625a;">'
        "Se il pulsante non si apre, copia e incolla questo indirizzo nel browser:<br>"
        f'<a href="{link_safe}" style="color:#01401A;word-break:break-all;font-weight:600;">{link_safe}</a>'
        "</div>"
        "</td></tr>"
        '<tr><td style="padding:16px 28px 22px 28px;border-top:1px solid #d8dfd9;'
        'background-color:#f9fbfa;font-size:12px;line-height:1.5;color:#55625a;">'
        "Medulla &middot; Il sapere, un passo alla volta.<br>"
        "Se non ti aspettavi questo invito, puoi ignorare tranquillamente questa email."
        "</td></tr>"
        "</table>"
        "</td></tr>"
        "</table>"
        "</body>"
        "</html>"
    )
