#!/usr/bin/env bash
# installa_vps.sh — Installazione/aggiornamento di Medulla su VPS Aruba (Ubuntu/Debian).
#
# Uso:
#   sudo bash deploy/installa_vps.sh          # prima installazione
#   bash deploy/installa_vps.sh               # aggiornamento (git pull + dipendenze + riavvio)
#
# Cosa fa:
#   1. clona o aggiorna il repository in /opt/medulla
#   2. crea l'ambiente Python e installa le dipendenze dell'API (con docling per l'OCR)
#   3. scarica i modelli docling su disco (una volta sola: circa 1,4 GB, servono all'OCR
#      predefinito OCR_AUTO_DEFAULT=1)
#   4. installa le dipendenze Node (workspace npm)
#   5. prepara services/api/.env da deploy/env.example se manca (da compilare a mano)
#   6. installa e avvia il servizio systemd medulla-api e la configurazione nginx
#
# Dopo la prima installazione: compilare /opt/medulla/services/api/.env (database MySQL
# Aruba, SUPABASE_*, REFERRAL_SALT, GROQ_API_KEY, OCR_ARCHIVE_*) e poi:
#   sudo systemctl restart medulla-api
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/MrFranks89/Medulla.git}"
DEST="${DEST:-/opt/medulla}"
MODELLI="${MODELLI:-$DEST/modelli-docling}"

echo "== 1/6 Repository in $DEST =="
if [ -d "$DEST/.git" ]; then
  git -C "$DEST" pull --ff-only
else
  git clone "$REPO_URL" "$DEST"
fi
cd "$DEST"

echo "== 2/6 Ambiente Python =="
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r services/api/requirements.txt
# docling non è nei requirements di Render (troppo grande per l'hosting gratuito);
# sul VPS c'è spazio e l'OCR diventa il comportamento predefinito.
.venv/bin/pip install docling

echo "== 3/6 Modelli docling in $MODELLI (una tantum) =="
mkdir -p "$MODELLI"
DOCLING_ARTIFACTS_PATH="$MODELLI" .venv/bin/python -c "
from docling.utils.model_downloader import download_models
download_models(output_dir='$MODELLI')
print('Modelli docling pronti.')
" || echo "ATTENZIONE: download modelli non riuscito ora; rilanciare questo passo prima di attivare OCR_AUTO_DEFAULT=1."

echo "== 4/6 Dipendenze Node =="
npm ci

echo "== 5/6 File .env =="
if [ ! -f services/api/.env ]; then
  cp deploy/env.example services/api/.env
  chmod 600 services/api/.env
  echo "Creato services/api/.env da compilare: database, SUPABASE_*, REFERRAL_SALT, GROQ_API_KEY, OCR_ARCHIVE_*."
  echo "Impostare anche DOCLING_ARTIFACTS_PATH=$MODELLI e OCR_AUTO_DEFAULT=1."
else
  echo "services/api/.env esiste già: verificare DOCLING_ARTIFACTS_PATH=$MODELLI e OCR_AUTO_DEFAULT=1."
fi

echo "== 6/6 Servizio systemd e nginx =="
if command -v systemctl >/dev/null 2>&1; then
  sed "s|/opt/medulla|$DEST|g" deploy/medulla-api.service.example > /etc/systemd/system/medulla-api.service
  systemctl daemon-reload
  systemctl enable --now medulla-api
  echo "Servizio medulla-api attivo (systemctl status medulla-api)."
fi
if command -v nginx >/dev/null 2>&1; then
  sed "s|/opt/medulla|$DEST|g" deploy/nginx-medulla.conf.example > /etc/nginx/sites-available/medulla.conf
  ln -sf /etc/nginx/sites-available/medulla.conf /etc/nginx/sites-enabled/medulla.conf
  nginx -t && systemctl reload nginx
  echo "nginx configurato."
fi

echo "Fatto. Log del servizio: journalctl -u medulla-api -f"
