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

## 2. Migrazione DDL Database e configurazione `.env`

### 2A. Prova pubblica: Render + Supabase PostgreSQL (Ordine 22)

Poiché il MySQL Aruba su hosting condiviso non accetta connessioni esterne, la prova pubblica su Render utilizza il **PostgreSQL incluso nel progetto Supabase** (`DB_BACKEND=postgres`, `sslmode=require`).

Applicare lo schema iniziale PostgreSQL (11 tabelle `medulla_*`, idempotente; viene comunque eseguito anche all'avvio tramite registro `medulla_schema_version`):

```bash
psql "$DATABASE_URL" -f services/api/migrations/postgres/001_init.sql
```

Nelle variabili d'ambiente di Render impostare `DB_BACKEND=postgres` e `DATABASE_URL` (connection string dal pooler Supabase porta `6543` o connessione diretta porta `5432`), oltre a `AUTH_REQUIRED=true`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `CORS_ORIGINS`, `REFERRAL_SALT` e `GROQ_API_KEY`.

### 2B. Destinazione finale: VPS Aruba + MySQL (Ordine 20, invariato)

Quando il backend migrerà su VPS Aruba con MySQL locale, impostare `DB_BACKEND=mysql` e applicare lo schema iniziale MySQL (tabelle InnoDB `utf8mb4` con prefisso `medulla_`):

```bash
mysql -h "$MYSQL_HOST" -P "${MYSQL_PORT:-3306}" -u "$MYSQL_USER" -p "$MYSQL_DB" < services/api/migrations/mysql/001_init.sql
```

Copiare `deploy/env.example` in `services/api/.env`, compilare le credenziali DB (`DATABASE_URL` per Postgres oppure `MYSQL_PASSWORD` per MySQL), `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `REFERRAL_SALT` e `GROQ_API_KEY`, e limitare i permessi al solo utente del servizio:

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

## 5. Installazione guidata e OCR predefinito (21 dicembre 2026)

Per installare o aggiornare in un solo passo:

```bash
sudo bash deploy/installa_vps.sh
```

Lo script clona/aggiorna il repository in `/opt/medulla`, crea il `.venv`, installa le dipendenze **incluso docling**, scarica una tantum i modelli OCR (~1,4 GB in `/opt/medulla/modelli-docling`), prepara `.env`, registra il servizio systemd e la configurazione nginx.

Nel `.env` del VPS impostare:

- `DB_BACKEND=mysql` con le credenziali MySQL Aruba del VPS;
- `DOCLING_ARTIFACTS_PATH=/opt/medulla/modelli-docling` e `OCR_AUTO_DEFAULT=1`: le pagine scansionate vengono lette subito con l'OCR, senza gli avvisi «probabile scansione: richiede OCR» ed «Estrazione nativa: immagini…» (richiesta del committente: in questa versione non devono comparire);
- `OCR_ARCHIVE_FTP_HOST/USER/PASSWORD`, `OCR_ARCHIVE_PATH=/www.francas.it/formazione/medulla/OCR`, `OCR_ARCHIVE_PUBLIC_URL=https://www.francas.it/formazione/medulla/OCR`: ogni testo OCR viene archiviato sullo spazio web e registrato nella tabella `ocr_archivio` (id utente, nome file, percorso), così non si ripaga la lettura. Sul VPS il salvataggio può avvenire anche direttamente su disco: basta che la cartella sia raggiungibile dal processo.

Per la versione di prova su Render i valori dell'archivio puntano a `/provasito/formazione/medulla/OCR`; l'OCR predefinito resta spento (i modelli non entrano nel piano gratuito).
