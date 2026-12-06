# Medulla

Piattaforma di formazione da documenti con interfaccia condivisa web/Android/iOS, generazione di corsi e mappe concettuali assistita da AI, revisione umana prima della pubblicazione e giochi di ripasso basati sul motore Civis.

## Avvio rapido (locale)

Dopo l'installazione iniziale (sezione «Installazione locale» sotto), fare doppio clic su **`Avvia Medulla.bat`** nella radice del progetto. Lo script verifica la presenza di `.venv` e `node_modules`, controlla che le porte `8000` e `8081` siano libere, avvia l'API (di default su `127.0.0.1:8000`) e l'app web in due finestre intitolate «Medulla» e apre il browser su `http://localhost:8081`. Per chiudere basta chiudere le due finestre.

Per esporre l'API sulla rete locale è disponibile il flag `Avvia Medulla.bat --lan` (con richiesta di conferma esplicita `SI` quando `AUTH_REQUIRED=false`).

## Configurazione AI (solo lato server)

La configurazione del fornitore AI **avviene esclusivamente sul server**, tramite il file `services/api/.env` (modello in `services/api/.env.example`, escluso da Git) oppure tramite variabili d'ambiente del processo prima dell'avvio. Nessuna chiave API viene scritta dal browser o inserita nelle variabili `EXPO_PUBLIC_*`.

Variabili principali in `services/api/.env`:

```dotenv
GENERATION_PROVIDER=groq
GROQ_MODEL=openai/gpt-oss-120b
GROQ_API_KEY=<chiave>
GENERATION_MAX_USD_PER_COURSE=0.50
GENERATION_BUDGET_USD=5.00
```

La schermata **Impostazioni** dell'app mostra in **sola lettura** provider, modello e stato («Configurato» / «Non configurato») letti da `GET /config/ai`, senza esporre mai alcuna chiave.

## Modalità di accesso (`AUTH_REQUIRED`)

- **`AUTH_REQUIRED=false` (predefinito):** modalità senza account. L'app legge `GET /auth/config` all'avvio ed entra direttamente nella schermata operativa senza richiedere registrazione o login; le sezioni legate agli account (collegamento account, eliminazione account, Duelli, Invita un Amico) restano nascoste. Se l'API non è raggiungibile viene mostrata la schermata «Server non raggiungibile» con pulsante «Riprova».
- **`AUTH_REQUIRED=true` (oppure `1` / `yes`):** abilita l'autenticazione multi-utente con schermata di accesso all'avvio e isolamento dei dati per utente.

## Database (`DB_ENGINE`: SQLite o MySQL)

I contenuti dei corsi (`draft.json`, `course.json`, estrazioni e file caricati) risiedono su disco in `var/api`. I metadati (corsi utente, rigenerazioni, eventuali account) supportano due motori configurabili in `services/api/.env`:

- **`DB_ENGINE=sqlite` (predefinito):** file `accounts.sqlite3` in `var/api`.
- **`DB_ENGINE=mysql`:** database MySQL (`PyMySQL`, tabelle InnoDB `utf8mb4` con prefisso `medulla_`, senza toccare eventuali tabelle esterne come `M_Anag` o `M_corsi`):

```dotenv
DB_ENGINE=mysql
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=medulla
MYSQL_USER=medulla
MYSQL_PASSWORD=<password>
```

All'avvio con `DB_ENGINE=mysql` l'API verifica subito la connessione e applica le migrazioni `001`–`004`.

## Funzionalità principali

- **Materiali:** caricamento di PDF, DOCX, TXT, Markdown, immagini (JPG, PNG) e audio (MP3, M4A, WAV, OGG, WEBM, MP4, FLAC); estrazione testo nativa o OCR, anteprime PDF, selezione pagine/capitoli, preventivo di spesa prima di generare.
- **I tuoi corsi:** elenco dei corsi generati con metadati (data, moduli, domande, rigenerazioni), stato **Bozza da revisionare** o pubblicato, apertura in revisione/studio ed eliminazione con conferma.
- **Revisione e pubblicazione:** ogni corso generato nasce come bozza (`draft.json`); la pubblicazione definitiva (`course.json`) avviene solo dopo revisione esplicita nell'editor (`confirmReviewed: true`).
- **Giochi & Ripasso Dinamico:** modalità Sopravvivenza, Sfida a Tempo (60s), Recupero Concetti Deboli, **Flashcard Intelligenti** (generate dalla mappa concettuale del corso) e **Coach Orale** (con microfono su HTTPS o modalità testo).

## Installazione locale

Richiede Node.js e Python 3.12. Dalla radice:

```powershell
npm ci
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r services/api/requirements-dev.txt
```

Avvio manuale API (host e porta configurabili con `API_HOST` e `API_PORT`, predefiniti `127.0.0.1` e `8000`):

```powershell
.venv/Scripts/python.exe -m uvicorn formazione_api.main:app --app-dir services/api --host 127.0.0.1 --port 8000
```

In un secondo terminale:

```powershell
npm run web
```

Per Android usare `npm run android` (con `EXPO_PUBLIC_API_URL` raggiungibile dal dispositivo/emulatore).

## Installazione sul server

I file di esempio per il deploy in produzione (reverse proxy HTTPS Nginx con `auth_basic`, unità `systemd` per uvicorn, file `.env` di esempio e istruzioni per la build web statica) si trovano nella cartella [`deploy/`](deploy/).

Per generare la build web statica impostare **prima** `EXPO_PUBLIC_API_URL` (Expo lo incorpora durante la compilazione):

```powershell
$env:EXPO_PUBLIC_API_URL = 'https://89.46.107.24/api'
cd apps/learner
npx expo export --platform web
```

## Verifiche

```powershell
npm run typecheck
npm test
.venv/Scripts/python.exe -m pytest services/api -v --timeout=60
```

Per il collaudo OCR esplicito (dopo il provisioning dei pesi Docling):

```powershell
.venv/Scripts/python.exe services/api/tools/smoke_ocr.py
```

## Struttura

| Cartella | Responsabilità |
|---|---|
| `apps/learner` | Interfaccia web/mobile, client API e persistenza locale |
| `packages/contracts` | Formato del corso e validazione contenuti/riferimenti |
| `packages/civis-engine` | Primitive Civis originali e verifica SHA-256 |
| `packages/learning-engine` | Motore di valutazione e avanzamento con sbarramenti |
| `services/api/formazione_api` | API FastAPI: documenti, OCR, generazione, revisione, giochi, MySQL/SQLite |
| `deploy` | Esempi di configurazione server (Nginx HTTPS, systemd, `.env`) |
| `var/api` | Dati persistenti su disco (esclusi da Git) |

## Documentazione

- [Roadmap](docs/ROADMAP.md) e [analisi Civis](docs/ANALISI_CIVIS.md).
- [API e OCR](docs/API.md), [generazione e limiti](docs/GENERAZIONE.md), [editor e pubblicazione](docs/EDITOR.md).
- [Strategia AI incrementale](docs/STRATEGIA_AI.md), [verifiche eseguite](docs/VERIFICHE.md), [dipendenze](docs/DIPENDENZE.md), [sicurezza dipendenze](docs/SICUREZZA_DIPENDENZE.md).
