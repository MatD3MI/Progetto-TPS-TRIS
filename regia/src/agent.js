// Agente di controllo — SOLA LETTURA.
// Garanzie:
//  1. Gli strumenti dell'agente chiamano solo createReadClient (metodo HTTP fissato a GET) e letture dello store.
//  2. Non esiste nessuno strumento che scriva, pubblichi, modifichi budget o stati.
//  3. Consigliato: META_READONLY_TOKEN con soli permessi di lettura, così anche Meta rifiuta qualsiasi scrittura.
import Anthropic from "@anthropic-ai/sdk";
import { betaZodTool } from "@anthropic-ai/sdk/helpers/beta/zod";
import { z } from "zod";
import { store } from "./store.js";
import { createReadClient } from "./meta.js";
import { summarize, checkKpis, checkPlan } from "./metrics.js";

const SYSTEM = `Sei l'agente di controllo dell'agenzia. Lavori in SOLA LETTURA: puoi leggere dati Meta e il piano editoriale, non puoi modificare nulla.
Ogni cliente va trattato come un'unica entità (es. "Paziente Facile" è un cliente solo, non analizzare i singoli studi).
Per ogni cliente richiesto: controlla stato dell'account pubblicitario, inserzioni con problemi, performance vs KPI, piano editoriale e organico.
Scrivi in italiano un report breve:
- "Da sistemare subito" (solo problemi reali, con il numero che lo dimostra)
- "Da tenere d'occhio"
- "Tutto ok" (una riga)
- "Azioni consigliate" (cose che una persona deve fare: tu non le esegui)
Cita sempre la fonte dei numeri (nome campagna, periodo). Se uno strumento restituisce errore o dati DEMO, dillo esplicitamente e non trarre conclusioni da dati DEMO.`;

const clientArg = z.object({ client_id: z.string().describe("id del cliente, es. paziente-facile") });

export function buildTools(meta = createReadClient(process.env.META_READONLY_TOKEN || process.env.META_ACCESS_TOKEN)) {
  const need = (id) => {
    const c = store.getClient(id);
    if (!c) throw new Error(`Cliente ${id} non trovato`);
    return c;
  };
  const out = (data) => JSON.stringify({ demo: meta.demo, data });
  const safe = (fn) => async (args) => {
    try { return await fn(args); } catch (e) { return JSON.stringify({ errore: String(e.message ?? e) }); }
  };

  return [
    betaZodTool({
      name: "list_clients",
      description: "Elenca i clienti con asset Meta configurati e KPI.",
      inputSchema: z.object({}),
      run: safe(async () => out(store.listClients())),
    }),
    betaZodTool({
      name: "get_ads_performance",
      description: "Performance delle campagne Meta del cliente (spesa, CTR, CPL, frequenza) con riepilogo e segnalazioni KPI calcolate.",
      inputSchema: clientArg.extend({
        date_preset: z.enum(["yesterday", "last_7d", "last_14d", "last_30d", "this_month", "last_month"]).default("last_7d"),
      }),
      run: safe(async ({ client_id, date_preset }) => {
        const c = need(client_id);
        const rows = await meta.adsInsights({ adAccountId: c.meta.adAccountId, datePreset: date_preset });
        const days = { yesterday: 1, last_7d: 7, last_14d: 14, last_30d: 30, this_month: 30, last_month: 30 }[date_preset];
        return out({ periodo: date_preset, riepilogo: summarize(rows), segnalazioni: checkKpis(rows, c.kpi, { days }), campagne: rows });
      }),
    }),
    betaZodTool({
      name: "get_campaigns",
      description: "Stato e budget delle campagne del cliente.",
      inputSchema: clientArg,
      run: safe(async ({ client_id }) => out(await meta.campaigns({ adAccountId: need(client_id).meta.adAccountId }))),
    }),
    betaZodTool({
      name: "get_ads_with_issues",
      description: "Inserzioni rifiutate, con problemi o in revisione.",
      inputSchema: clientArg,
      run: safe(async ({ client_id }) => out(await meta.adsWithIssues({ adAccountId: need(client_id).meta.adAccountId }))),
    }),
    betaZodTool({
      name: "get_ad_account_status",
      description: "Stato dell'account pubblicitario (attivo/disabilitato, spesa, limiti).",
      inputSchema: clientArg,
      run: safe(async ({ client_id }) => out(await meta.account({ adAccountId: need(client_id).meta.adAccountId }))),
    }),
    betaZodTool({
      name: "get_organic",
      description: "Pagina Facebook e profilo Instagram del cliente con gli ultimi contenuti e interazioni.",
      inputSchema: clientArg,
      run: safe(async ({ client_id }) => {
        const { pageId, igUserId } = need(client_id).meta;
        const settle = async (p) => p.then((v) => v, (e) => ({ errore: String(e.message) }));
        return out({
          pagina: await settle(meta.page({ pageId })),
          post_pagina: await settle(meta.pagePosts({ pageId })),
          instagram: await settle(meta.igAccount({ igUserId })),
          media_instagram: await settle(meta.igMedia({ igUserId })),
        });
      }),
    }),
    betaZodTool({
      name: "get_editorial_plan",
      description: "Piano editoriale interno del cliente con segnalazioni (buchi, bozze non approvate, errori di pubblicazione).",
      inputSchema: clientArg,
      run: safe(async ({ client_id }) => {
        need(client_id);
        const posts = store.listPosts(client_id);
        return JSON.stringify({ demo: false, data: { segnalazioni: checkPlan(posts), post: posts } });
      }),
    }),
  ];
}

export async function runAgent(question, { onText } = {}) {
  const client = new Anthropic();
  const runner = client.beta.messages.toolRunner({
    model: process.env.AGENT_MODEL || "claude-opus-5-5",
    max_tokens: 16000,
    max_iterations: 25,
    output_config: { effort: "medium" },
    // Se il modello rifiuta per un falso positivo dei classificatori, il server ripiega su un altro modello.
    betas: ["server-side-fallback-2026-07-01"],
    fallbacks: "default",
    system: SYSTEM,
    tools: buildTools(),
    messages: [{ role: "user", content: question }],
  });
  const final = await runner.runUntilDone();
  if (final.stop_reason === "refusal") return "L'agente ha rifiutato la richiesta. Riformula la domanda.";
  const text = final.content.filter((b) => b.type === "text").map((b) => b.text).join("\n").trim();
  onText?.(text);
  return text || `(nessun testo; stop_reason=${final.stop_reason})`;
}
