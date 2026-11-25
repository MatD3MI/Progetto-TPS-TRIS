import express from "express";
import { store } from "./store.js";
import { createReadClient, createPublisher } from "./meta.js";
import { summarize, checkKpis, checkPlan } from "./metrics.js";
import { runAgent } from "./agent.js";

const app = express();
app.use(express.json({ limit: "1mb" }));
app.use(express.static(new URL("../public", import.meta.url).pathname));

const meta = createReadClient(process.env.META_ACCESS_TOKEN);
const publisher = createPublisher(process.env.META_ACCESS_TOKEN);
const wrap = (fn) => (req, res) => Promise.resolve(fn(req, res)).catch((e) => res.status(400).json({ error: String(e.message ?? e) }));
const clientOr404 = (id) => { const c = store.getClient(id); if (!c) throw new Error("Cliente non trovato"); return c; };

app.get("/api/status", (_q, res) => res.json({
  demo: meta.demo, publishing: publisher.enabled,
  agent: !!process.env.ANTHROPIC_API_KEY, agentReadOnlyToken: !!process.env.META_READONLY_TOKEN,
}));

// Clienti
app.get("/api/clients", (_q, res) => res.json(store.listClients()));
app.post("/api/clients", wrap((q, res) => res.json(store.addClient(q.body))));
app.patch("/api/clients/:id", wrap((q, res) => res.json(store.updateClient(q.params.id, q.body) ?? {})));
app.get("/api/meta/discover", wrap(async (_q, res) => res.json(await meta.discoverAssets())));

// Piano editoriale
app.get("/api/clients/:id/posts", (q, res) => res.json(store.listPosts(q.params.id)));
app.post("/api/clients/:id/posts", wrap((q, res) => { clientOr404(q.params.id); res.json(store.addPost({ ...q.body, clientId: q.params.id, status: "bozza" })); }));
app.patch("/api/posts/:id", wrap((q, res) => {
  const { status, ...rest } = q.body;
  if (status && !["bozza", "approvato"].includes(status)) throw new Error("Stato non modificabile a mano");
  res.json(store.updatePost(q.params.id, status ? { ...rest, status } : rest));
}));
app.delete("/api/posts/:id", (q, res) => res.json({ ok: store.deletePost(q.params.id) }));
app.post("/api/posts/:id/publish", wrap(async (q, res) => res.json(await publishPost(q.params.id))));

// Performance
app.get("/api/clients/:id/performance", wrap(async (q, res) => {
  const c = clientOr404(q.params.id);
  const preset = q.query.preset || "last_7d";
  const days = { last_7d: 7, last_14d: 14, last_30d: 30 }[preset] ?? 7;
  const [rows, daily, campaigns, issues] = await Promise.all([
    meta.adsInsights({ adAccountId: c.meta.adAccountId, datePreset: preset }),
    meta.adsDaily({ adAccountId: c.meta.adAccountId, datePreset: "last_30d" }),
    meta.campaigns({ adAccountId: c.meta.adAccountId }),
    meta.adsWithIssues({ adAccountId: c.meta.adAccountId }),
  ]);
  res.json({ demo: meta.demo, summary: summarize(rows), alerts: [...checkKpis(rows, c.kpi, { days }), ...checkPlan(store.listPosts(c.id))], rows, daily, campaigns, issues });
}));
app.get("/api/clients/:id/organic", wrap(async (q, res) => {
  const { pageId, igUserId } = clientOr404(q.params.id).meta;
  const s = (p) => p.catch((e) => ({ error: e.message }));
  const [page, posts, ig, media] = await Promise.all([s(meta.page({ pageId })), s(meta.pagePosts({ pageId })), s(meta.igAccount({ igUserId })), s(meta.igMedia({ igUserId }))]);
  res.json({ demo: meta.demo, page, posts, ig, media });
}));

// Agente (sola lettura)
app.post("/api/agent", wrap(async (q, res) => {
  if (!process.env.ANTHROPIC_API_KEY) throw new Error("ANTHROPIC_API_KEY non configurata");
  res.json({ answer: await runAgent(String(q.body.question || "Controllo completo di tutti i clienti.")) });
}));

// Pubblicazione: solo post approvati, solo se ENABLE_PUBLISHING=true
async function publishPost(id) {
  const p = store.getPost(id);
  if (!p) throw new Error("Post non trovato");
  if (p.status !== "approvato") throw new Error("Si pubblicano solo post approvati");
  const c = clientOr404(p.clientId);
  const results = {};
  let failed = false;
  for (const ch of p.channels) {
    try {
      results[ch] = ch === "facebook"
        ? await publisher.publishFacebook({ pageId: c.meta.pageId, caption: p.caption, imageUrl: p.imageUrl, link: p.link })
        : await publisher.publishInstagram({ igUserId: c.meta.igUserId, caption: p.caption, imageUrl: p.imageUrl });
    } catch (e) { failed = true; results[ch] = { error: e.message }; }
  }
  return store.updatePost(id, { status: failed ? "errore" : "pubblicato", results });
}

// Scheduler: ogni minuto pubblica i post approvati con orario passato
if (publisher.enabled) {
  setInterval(() => {
    const now = Date.now();
    for (const p of store.listPosts()) {
      if (p.status === "approvato" && p.scheduledAt && Date.parse(p.scheduledAt) <= now)
        publishPost(p.id).catch((e) => console.error("Pubblicazione fallita", p.id, e.message));
    }
  }, 60_000);
}

const port = Number(process.env.PORT || 3000);
app.listen(port, () => console.log(`Regia su http://localhost:${port}  [${meta.demo ? "DEMO: nessun token Meta" : "Meta collegato"}] [pubblicazione ${publisher.enabled ? "ATTIVA" : "disattivata"}]`));
