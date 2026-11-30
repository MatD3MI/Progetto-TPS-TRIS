# Networking Bergamo

Piattaforma per (1) trovare eventi a Bergamo e provincia dove incontrare imprenditori e (2) sapere
**"il giorno X la persona Y sarà all'evento Z"** per le persone che vuoi intercettare.

Funziona solo con la libreria standard di Python 3.10+, quindi non devi installare nulla.

```bash
cd networking-bergamo
python3 nb.py seed          # il Controller valida i dati del Researcher e importa quelli buoni
python3 nb.py daily         # scrape calendari + scansione persone (ci mette qualche minuto)
python3 nb.py serve         # dashboard su http://127.0.0.1:8765
python3 build_demo.py       # dist/demo.html: dashboard statica con i dati incorporati
```

Per farlo girare **una volta al giorno**:
- sul tuo Mac/PC: `crontab -e` → `30 6 * * * cd /percorso/networking-bergamo && python3 nb.py daily >> data/daily.log 2>&1`
- su GitHub: `.github/workflows/networking-daily.yml` (parte da solo solo dopo il merge sul branch `main`).

## Stato al 30/11/2026 (prima notte di lavoro)

| | Researcher | Dopo il Controller |
|---|---|---|
| Eventi | 61 trovati in 3 giri | **41** (20 rimossi: date proiettate dall'anno prima, luoghi fuori provincia, eventi non ritrovabili) |
| Persone | 153 trovate in 4 lotti | **117** valide: 107 imprenditori di settore (69 con verifica indipendente, 38 "da verificare") + 10 hub associativi |
| Avvistamenti "chi sarà dove" | | 2 dall'agente tracker (Salone del Mobile di Bergamo, 30/1/2027) + quelli da affiliazione |

Gli esiti del Controller, record per record, sono in `data/raw/audit_*.json` e nella scheda *Controller* della dashboard.

## I due agenti

| Agente | File | Ruolo |
|---|---|---|
| **researcher** | `.claude/agents/researcher.md` | Trova eventi e imprenditori, scrive `data/raw/*.json` con le fonti |
| **controller** | `.claude/agents/controller.md` + `scrapers/controller.py` | Valida ogni record (regole automatiche), verifica le fonti online a campione, rimanda indietro ciò che va rifatto, scrive `data/raw/audit.json` |

In Claude Code: *"usa l'agente researcher per aggiungere 30 eventi di febbraio, poi fai controllare al controller"*.

Il controller ha due livelli:
1. **automatico** (`nb.py check`), che scarta eventi passati, date non valide, persone senza fonte, nomi incompleti, cellulari
   personali e link LinkedIn falsi, e segnala duplicati, luoghi fuori provincia e fonti vecchie;
2. **agente LLM**, che apre le fonti e controlla che nome, ruolo, azienda e sede siano veri.

## Come il tracker capisce "chi sarà dove"

Ogni giorno, per ogni persona monitorata:

| Livello | Quando |
|---|---|
| **confermata** | il nome compare nella pagina ufficiale o nella lista relatori di un evento in database |
| **probabile** | un articolo o un post pubblico cita nome + parola di presenza (relatore, ospite, interviene…) + data futura |
| **possibile** | la persona fa parte dell'associazione che organizza l'evento (campo *Associazioni*) |
| **segnale** | menzione pubblica con parola di presenza ma senza data, da verificare |

Le fonti sono Google News RSS, DuckDuckGo e Bing (con le query `site:linkedin.com/posts`, `site:instagram.com` e
`site:facebook.com` che leggono solo gli snippet pubblici indicizzati), più le pagine degli eventi in database.

### Limiti
- **LinkedIn, Instagram e Facebook non vengono scrapati direttamente.** Servirebbe un login, i loro termini lo vietano
  (rischi il ban dell'account) e LinkedIn fa causa a chi lo fa. Il sistema legge solo ciò che i motori di ricerca
  indicizzano pubblicamente. Per i post LinkedIn di persone chiave conviene seguirle e attivare le notifiche.
- Gli snippet dei motori di ricerca arrivano in ritardo di giorni e non sono completi: un "nessun avvistamento" non
  significa che la persona non andrà.
- DuckDuckGo e Bing possono limitare le richieste automatiche. Con 100 persone sono circa 600 query al giorno, con una
  pausa di 1,5 s tra l'una e l'altra (`NB_DELAY`). Se vieni bloccato, monitora meno persone (spunta "monitora").
- **GDPR**: trattare dati professionali pubblici per contatti B2B si regge di solito sul legittimo interesse, ma il
  monitoraggio sistematico degli spostamenti di una persona va oltre. Tieni il sistema sugli eventi professionali
  pubblici, non tracciare la vita privata e non condividere il database.

## Schema dati

`data/raw/events.json`: `title, date_start, date_end, time, date_confidence, venue, city, in_provincia, organizer,
category, sectors[], audience, cost, url, speakers[], networking_score (1-5), why, notes`

`data/raw/people_*.json`: `name, role, company, company_city, in_provincia_bg, sector, subsector, company_website,
linkedin_url, source_urls[], source_year, confidence, ai_fit, notes`

## Test

```bash
python3 -m unittest discover tests
```
