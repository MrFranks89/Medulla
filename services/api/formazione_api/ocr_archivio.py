"""Archivio dei testi OCR sullo spazio Aruba, con registro nel database.

Richiesta del committente del 21 dicembre 2026: il testo letto con l'OCR viene salvato in
una cartella dedicata dello spazio web (prova: /provasito/formazione/medulla/OCR,
definitiva: /formazione/medulla/OCR) e registrato in tabella `ocr_archivio` con id utente,
nome file e percorso, così il lavoro di lettura non si paga due volte e il testo resta
raggiungibile. Il caricamento avviene via FTP(S): l'hosting condiviso Aruba non espone il
disco in altro modo. Tutto è a «meglio sforzo»: se l'archiviazione fallisce l'estrazione
resta valida, l'errore finisce solo nel registro del server.

Variabili d'ambiente (senza di queste l'archivio è spento):
- OCR_ARCHIVE_FTP_HOST / OCR_ARCHIVE_FTP_USER / OCR_ARCHIVE_FTP_PASSWORD
- OCR_ARCHIVE_PATH       percorso remoto (es. /www.francas.it/provasito/formazione/medulla/OCR)
- OCR_ARCHIVE_PUBLIC_URL base pubblica (es. https://www.francas.it/provasito/formazione/medulla/OCR)
- OCR_ARCHIVE_FTP_TLS    '1' (predefinito) = FTP esplicito su TLS, '0' = FTP semplice
"""
import io
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from ftplib import FTP, FTP_TLS

logger = logging.getLogger('formazione_api.ocr_archivio')


def configurazione() -> dict:
    return {
        'host': os.environ.get('OCR_ARCHIVE_FTP_HOST', '').strip(),
        'user': os.environ.get('OCR_ARCHIVE_FTP_USER', '').strip(),
        'password': os.environ.get('OCR_ARCHIVE_FTP_PASSWORD', ''),
        'path': os.environ.get('OCR_ARCHIVE_PATH', '').strip().rstrip('/'),
        'public': os.environ.get('OCR_ARCHIVE_PUBLIC_URL', '').strip().rstrip('/'),
        'tls': os.environ.get('OCR_ARCHIVE_FTP_TLS', '1').strip().lower() not in ('0', 'false', 'no'),
    }


def attivo(cfg: dict | None = None) -> bool:
    cfg = cfg or configurazione()
    return bool(cfg['host'] and cfg['user'] and cfg['password'] and cfg['path'])


def _nome_sicuro(nome: str) -> str:
    base = re.sub(r'\.[A-Za-z0-9]{1,8}$', '', nome).strip() or 'documento'
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', base)[:80]


def _carica_via_ftp(cfg: dict, percorso_rel: str, contenuto: bytes) -> None:
    classe = FTP_TLS if cfg['tls'] else FTP
    with classe(cfg['host'], timeout=60) as ftp:
        ftp.login(cfg['user'], cfg['password'])
        if cfg['tls']:
            ftp.prot_p()
        parti = [p for p in f"{cfg['path']}/{percorso_rel}".split('/') if p]
        for cartella in parti[:-1]:
            try:
                ftp.mkd(cartella)
            except Exception:
                pass  # esiste già
            ftp.cwd(cartella)
        ftp.storbinary(f'STOR {parti[-1]}', io.BytesIO(contenuto))
        ftp.cwd('/')


def archivia(base_dir, user_id: str, document_id: str, extraction_id: str,
             nome_file: str, blocks: list[dict], selezione: dict | None = None) -> str | None:
    """Salva il testo OCR su Aruba e registra la riga; None se spento o fallito."""
    cfg = configurazione()
    if not attivo(cfg):
        return None
    percorso_rel = f"{user_id}/{extraction_id}-{_nome_sicuro(nome_file)}.txt"
    try:
        testo = '\n\n'.join(b.get('text', '') for b in blocks if b.get('text', '').strip())
        _carica_via_ftp(cfg, percorso_rel, testo.encode('utf-8'))
        from .account.db import db_transaction, open_db, resolve_db_path

        conn = open_db(resolve_db_path(base_dir))
        try:
            with db_transaction(conn) as trans:
                trans.execute(
                    'INSERT INTO ocr_archivio (id, user_id, document_id, extraction_id, nome_file,'
                    ' percorso, selezione, creato_il) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (uuid.uuid4().hex, user_id, document_id, extraction_id, nome_file, percorso_rel,
                     json.dumps(selezione or {}, ensure_ascii=False)[:250],
                     datetime.now(timezone.utc).isoformat()),
                )
        finally:
            conn.close()
        return f'{cfg["public"]}/{percorso_rel}' if cfg['public'] else percorso_rel
    except Exception as error:
        logger.warning('Archiviazione OCR non riuscita (%s): %s', type(error).__name__, percorso_rel)
        return None
