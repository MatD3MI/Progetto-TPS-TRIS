# Regia

Strumento interno dell'agenzia: piano editoriale, pubblicazione su Instagram/Facebook e performance Meta, **un cliente = un'entità** (es. *Paziente Facile* è un cliente solo, non i singoli studi). Include un **agente di controllo in sola lettura**.

## Avvio
```bash
cd regia
npm install
cp .env.example .env   # compila i token
npm start              # http://localhost:3000
npm test               # test (incluso: l'agente fa solo GET)
```
Senza `META_ACCESS_TOKEN` gira in **modalità DEMO**: dati finti, etichettati "DEMO" ovunque.

## Collegare Meta
1. Business Manager → Utenti di sistema → crea un System User, assegnagli ad account, pagina e profilo IG di Paziente Facile.
2. Genera un token con: `ads_read`, `pages_read_engagement`, `pages_show_list`, `read_insights`, `instagram_basic`, `instagram_manage_insights`, `business_management` e — solo se vuoi pubblicare — `pages_manage_posts`, `instagram_content_publish`.
3. Mettilo in `META_ACCESS_TOKEN`. In *Impostazioni* → "Cerca pagine e ad account" per trovare gli ID e salvarli sul cliente.
4. Pubblicazione reale: `ENABLE_PUBLISHING=true`. Si pubblicano solo post **approvati**; lo scheduler gira ogni minuto.

## Agente (sola lettura)
- Interfaccia: tab *Agente*. Da terminale/cron: `npm run agent` (controllo completo) o `npm run agent -- "domanda"`.
- Read-only garantito a tre livelli:
  1. gli strumenti dell'agente (`src/agent.js`) sono solo `list_*`/`get_*`;
  2. il client Meta che usa (`createReadClient`) ha il metodo HTTP fissato a `GET` — verificato da `test/readonly.test.js`;
  3. **consigliato**: `META_READONLY_TOKEN` generato con soli permessi `*_read`/insights, così è Meta stessa a rifiutare ogni scrittura.
- Usa la Claude API (`ANTHROPIC_API_KEY`), modello configurabile con `AGENT_MODEL`.

## Limiti attuali
- TikTok non è collegato (serve un'app approvata sulla TikTok Content Posting API).
- Archivio su file JSON (`data/db.json`): adatto a un team piccolo, non a più istanze.
- Nessun login: da esporre solo in rete interna o dietro un proxy con autenticazione.
