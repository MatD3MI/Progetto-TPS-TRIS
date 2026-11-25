// Uso: npm run agent -- "domanda"   (default: controllo completo di tutti i clienti)
// Adatto a cron, es: 0 8 * * 1-5  cd /percorso/regia && npm run agent >> logs/agente.log
import { runAgent } from "./agent.js";
const q = process.argv.slice(2).join(" ") ||
  "Fai il controllo completo di tutti i clienti: account pubblicitari, inserzioni con problemi, performance ultimi 7 giorni vs KPI, organico e piano editoriale.";
console.log(`# Controllo ${new Date().toISOString()}\n`);
console.log(await runAgent(q));
