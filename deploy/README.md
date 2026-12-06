# Deploy Medulla sul server 89.46.107.24

Questa cartella contiene i file di esempio (senza segreti) per pubblicare Medulla dietro reverse proxy HTTPS.

## 1. Preparazione ambiente sul server

Clonare il repository (non usare lo zip), quindi creare l'ambiente Python e installare le dipendenze Node:

```bash
git clone <url-repo> /opt/medulla
cd /opt/medulla
python3.12 -m venv .venv
.venv/bin/pip install -r services/api/requirements.txt
npm ci
```

## 2. Migrazione DDL MySQL e configurazione `.env`

Applicare lo schema iniziale MySQL (tabelle InnoDB `utf8mb4` con prefisso `medulla_`):

```bash
mysql -h "$MYSQL_HOST" -P "${MYSQL_PORT:-3306}" -u "$MYSQL_USER" -p "$MYSQL_DB" < services/api/migrations/mysql/001_init.sql
```

Copiare `deploy/env.example` in `services/api/.env`, compilare `MYSQL_PASSWORD`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `REFERRAL_SALT` e `GROQ_API_KEY`, e limitare i permessi al solo utente del servizio:

```bash
cp deploy/env.example services/api/.env
chmod 600 services/api/.env
```

Se il certificato HTTPS è intestato a un dominio, sostituire `https://89.46.107.24` con `https://<dominio>` sia in `CORS_ORIGINS` sia in `EXPO_PUBLIC_API_URL`.

## 3. Build web statica (Expo)

`EXPO_PUBLIC_API_URL` viene incorporata da Expo **durante la build**: va impostata **prima** di lanciare `expo export` e deve usare `https://` (chiamate `http://` da una pagina HTTPS verrebbero bloccate dal browser come contenuto misto).

Linux / macOS:
```bash
cd /opt/medulla/apps/learner
EXPO_PUBLIC_API_URL=https://89.46.107.24/api npx expo export -p web
```

Windows (PowerShell):
```powershell
cd apps\learner
$env:EXPO_PUBLIC_API_URL = 'https://89.46.107.24/api'
npx expo export -p web
```

La build statica viene generata in `apps/learner/dist/`.

## 4. Servizio API (`systemd`), Reverse Proxy (`Nginx`) e verifica `curl`

1. Copiare `deploy/medulla-api.service.example` in `/etc/systemd/system/medulla-api.service`, adattare percorsi e utente, quindi avviare con `systemctl enable --now medulla-api`.
2. Copiare `deploy/nginx-medulla.conf.example` in `/etc/nginx/sites-available/medulla`, impostare i percorsi reali di `ssl_certificate` e `ssl_certificate_key`, abilitare il sito e ricaricare Nginx (`nginx -t && systemctl reload nginx`).
3. Firewall: tenere aperte solo `443`, `80` (redirect a 443) e `22` (SSH). Le porte `8000` (API) e `3306` (MySQL) restano chiuse all'esterno.
4. Verifiche post-pubblicazione:
   ```bash
   curl -i https://89.46.107.24/api/auth/config   # atteso: HTTP 200 JSON {"auth_required": true, ...}
   curl -i https://89.46.107.24/                  # atteso: HTTP 200 text/html (index.html Medulla)
   ```
