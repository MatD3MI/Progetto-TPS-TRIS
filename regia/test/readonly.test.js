import { test } from "node:test";
import assert from "node:assert/strict";
import { createReadClient } from "../src/meta.js";
import { buildTools } from "../src/agent.js";
import { summarize, checkKpis, checkPlan } from "../src/metrics.js";

test("il client di lettura usa solo GET su ogni metodo", async () => {
  const methods = [];
  globalThis.fetch = async (url, init) => { methods.push(init.method); return new Response(JSON.stringify({ data: [] }), { status: 200 }); };
  const m = createReadClient("fake-token");
  const ids = { adAccountId: "1", pageId: "2", igUserId: "3" };
  for (const k of Object.keys(m).filter((k) => typeof m[k] === "function")) await m[k](ids);
  assert.ok(methods.length > 0);
  assert.deepEqual([...new Set(methods)], ["GET"]);
});

test("l'agente ha solo strumenti di lettura e li esegue senza scrivere", async () => {
  const methods = [];
  globalThis.fetch = async (_u, init) => { methods.push(init.method); return new Response(JSON.stringify({ data: [] }), { status: 200 }); };
  const tools = buildTools(createReadClient("fake-token"));
  for (const t of tools) assert.match(t.name, /^(list|get)_/, `strumento non di lettura: ${t.name}`);
  for (const t of tools) await t.run(t.name === "list_clients" ? {} : { client_id: "paziente-facile", date_preset: "last_7d" });
  assert.deepEqual([...new Set(methods)], ["GET"]);
});

test("KPI: CPL alto e spesa senza lead vengono segnalati", () => {
  const rows = [
    { campaign_name: "A", spend: "100", impressions: "5000", clicks: "100", ctr: "2", frequency: "1.5", actions: [{ action_type: "lead", value: "2" }] },
    { campaign_name: "B", spend: "50", impressions: "5000", clicks: "20", ctr: "0.4", frequency: "4", actions: [] },
  ];
  const a = checkKpis(rows, { cplTarget: 15, ctrMin: 1, frequencyMax: 3.5 });
  assert.ok(a.some((x) => x.campagna === "A" && /CPL/.test(x.messaggio)));
  assert.ok(a.some((x) => x.campagna === "B" && /senza lead/.test(x.messaggio)));
  assert.ok(a.some((x) => x.campagna === "B" && /CTR/.test(x.messaggio)));
  assert.ok(a.some((x) => x.campagna === "B" && /Frequenza/.test(x.messaggio)));
  assert.equal(summarize(rows).cpl, 75);
});

test("piano: segnala buco e post IG senza immagine", () => {
  const now = new Date("2026-01-01T00:00:00Z");
  assert.ok(checkPlan([], now).some((x) => /Nessun contenuto/.test(x.messaggio)));
  const p = [{ id: "x", status: "bozza", channels: ["instagram"], imageUrl: "", scheduledAt: "2026-01-03T10:00:00Z" }];
  const a = checkPlan(p, now);
  assert.ok(a.some((x) => /senza immagine/.test(x.messaggio)));
  assert.ok(a.some((x) => /bozza/.test(x.messaggio)));
});
