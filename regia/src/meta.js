// Client Graph API di Meta.
// - readClient: SOLO richieste GET. È l'unico che l'agente può usare.
// - publisher: scrittura (pubblicazione post), usato solo dal server e solo se ENABLE_PUBLISHING=true.
// Senza token, readClient restituisce dati DEMO marcati come tali.

const API = () => `https://graph.facebook.com/${process.env.META_API_VERSION || "v23.0"}`;

export const isDemo = (token) => !token;

async function graph(method, path, params, token) {
  if (!token) throw new Error("Token Meta mancante");
  const url = new URL(`${API()}/${path.replace(/^\//, "")}`);
  const init = { method, headers: { Authorization: `Bearer ${token}` } };
  if (method === "GET") {
    for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined) url.searchParams.set(k, typeof v === "object" ? JSON.stringify(v) : String(v));
  } else {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(params ?? {});
  }
  const res = await fetch(url, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok || body.error) {
    const e = body.error ?? {};
    throw new Error(`Meta API ${res.status}: ${e.message ?? "errore sconosciuto"} (code ${e.code ?? "?"})`);
  }
  return body;
}

const actId = (id) => (String(id).startsWith("act_") ? id : `act_${id}`);

export function createReadClient(token) {
  // Unico punto di uscita: il metodo è fissato a GET, non esiste un parametro per cambiarlo.
  const get = (path, params) => graph("GET", path, params, token);
  const demo = isDemo(token);

  return {
    demo,
    async adsInsights({ adAccountId, datePreset = "last_7d", level = "campaign" }) {
      if (demo) return demoAds(datePreset, level);
      if (!adAccountId) throw new Error("adAccountId non configurato per questo cliente");
      const r = await get(`${actId(adAccountId)}/insights`, {
        level,
        date_preset: datePreset,
        fields: "campaign_id,campaign_name,adset_name,ad_name,spend,impressions,reach,frequency,clicks,ctr,cpc,cpm,actions,cost_per_action_type",
        limit: 200,
      });
      return r.data;
    },
    async adsDaily({ adAccountId, datePreset = "last_30d" }) {
      if (demo) return demoDaily();
      const r = await get(`${actId(adAccountId)}/insights`, {
        date_preset: datePreset, time_increment: 1, fields: "spend,impressions,clicks,actions", limit: 100,
      });
      return r.data;
    },
    async campaigns({ adAccountId }) {
      if (demo) return demoCampaigns();
      const r = await get(`${actId(adAccountId)}/campaigns`, {
        fields: "id,name,objective,status,effective_status,daily_budget,lifetime_budget,start_time,stop_time,updated_time",
        limit: 200,
      });
      return r.data;
    },
    async adsWithIssues({ adAccountId }) {
      if (demo) return [{ id: "demo-ad-9", name: "DEMO Video Sorriso v2", effective_status: "DISAPPROVED", issues_info: [{ error_summary: "DEMO: testo non conforme alle norme sanitarie" }] }];
      const r = await get(`${actId(adAccountId)}/ads`, {
        fields: "id,name,effective_status,issues_info,ad_review_feedback",
        filtering: [{ field: "effective_status", operator: "IN", value: ["DISAPPROVED", "WITH_ISSUES", "PENDING_REVIEW"] }],
        limit: 100,
      });
      return r.data;
    },
    async account({ adAccountId }) {
      if (demo) return { name: "DEMO Ad Account", account_status: 1, currency: "EUR", amount_spent: "1234500", spend_cap: "0", disable_reason: 0 };
      return get(actId(adAccountId), { fields: "name,account_status,currency,amount_spent,spend_cap,balance,disable_reason" });
    },
    async page({ pageId }) {
      if (demo) return { id: "demo-page", name: "DEMO Pagina", followers_count: 4820, fan_count: 4710 };
      return get(pageId, { fields: "id,name,followers_count,fan_count,link" });
    },
    async pagePosts({ pageId, limit = 15 }) {
      if (demo) return demoPagePosts();
      const r = await get(`${pageId}/posts`, { fields: "id,message,created_time,permalink_url,shares", limit });
      return r.data;
    },
    async igAccount({ igUserId }) {
      if (demo) return { id: "demo-ig", username: "demo_account", followers_count: 6210, media_count: 312 };
      return get(igUserId, { fields: "id,username,followers_count,media_count" });
    },
    async igMedia({ igUserId, limit = 15 }) {
      if (demo) return demoIgMedia();
      const r = await get(`${igUserId}/media`, { fields: "id,caption,media_type,timestamp,like_count,comments_count,permalink", limit });
      return r.data;
    },
    async discoverAssets() {
      if (demo) return { demo: true, pages: [], adAccounts: [] };
      const [pages, ads] = await Promise.all([
        get("me/accounts", { fields: "id,name,instagram_business_account{id,username}", limit: 100 }),
        get("me/adaccounts", { fields: "id,name,account_status", limit: 100 }),
      ]);
      return { pages: pages.data, adAccounts: ads.data };
    },
  };
}

// --- Scrittura: SOLO server, mai agente ---
export function createPublisher(token) {
  const enabled = process.env.ENABLE_PUBLISHING === "true" && !!token;
  async function pageToken(pageId) {
    const r = await graph("GET", pageId, { fields: "access_token" }, token);
    if (!r.access_token) throw new Error("Impossibile ottenere il token della pagina");
    return r.access_token;
  }
  return {
    enabled,
    async publishFacebook({ pageId, caption, imageUrl, link }) {
      if (!enabled) throw new Error("Pubblicazione disattivata (ENABLE_PUBLISHING=false o token assente)");
      const pt = await pageToken(pageId);
      if (imageUrl) return graph("POST", `${pageId}/photos`, { url: imageUrl, caption }, pt);
      return graph("POST", `${pageId}/feed`, { message: caption, ...(link ? { link } : {}) }, pt);
    },
    async publishInstagram({ igUserId, caption, imageUrl }) {
      if (!enabled) throw new Error("Pubblicazione disattivata (ENABLE_PUBLISHING=false o token assente)");
      if (!imageUrl) throw new Error("Instagram richiede un'immagine (URL pubblico)");
      const c = await graph("POST", `${igUserId}/media`, { image_url: imageUrl, caption }, token);
      return graph("POST", `${igUserId}/media_publish`, { creation_id: c.id }, token);
    },
  };
}

// --- Dati DEMO (deterministici, sempre etichettati) ---
function demoAds() {
  const rows = [
    ["DEMO Lead Prima Visita", 412.3, 38400, 21900, 1.75, 690, 31],
    ["DEMO Retargeting Sito", 128.9, 15200, 4100, 3.71, 210, 6],
    ["DEMO Awareness Video", 95.0, 52100, 33800, 1.54, 240, 0],
  ];
  return rows.map(([name, spend, impressions, reach, frequency, clicks, leads], i) => ({
    campaign_id: `demo-${i}`, campaign_name: name, spend: String(spend), impressions: String(impressions), reach: String(reach),
    frequency: String(frequency), clicks: String(clicks), ctr: ((clicks / impressions) * 100).toFixed(2), cpc: (spend / clicks).toFixed(2),
    actions: leads ? [{ action_type: "lead", value: String(leads) }] : [],
    cost_per_action_type: leads ? [{ action_type: "lead", value: (spend / leads).toFixed(2) }] : [],
  }));
}
function demoDaily() {
  return Array.from({ length: 30 }, (_, i) => {
    const d = new Date(Date.UTC(2026, 0, 1) + i * 864e5).toISOString().slice(0, 10);
    const spend = 18 + ((i * 7) % 11);
    return { date_start: d, spend: String(spend), impressions: String(3000 + i * 40), clicks: String(40 + (i % 9) * 3), actions: [{ action_type: "lead", value: String(1 + (i % 4)) }] };
  });
}
function demoCampaigns() {
  return [
    { id: "demo-0", name: "DEMO Lead Prima Visita", objective: "OUTCOME_LEADS", effective_status: "ACTIVE", daily_budget: "6000" },
    { id: "demo-1", name: "DEMO Retargeting Sito", objective: "OUTCOME_LEADS", effective_status: "ACTIVE", daily_budget: "2000" },
    { id: "demo-2", name: "DEMO Awareness Video", objective: "OUTCOME_AWARENESS", effective_status: "PAUSED", daily_budget: "1500" },
  ];
}
function demoPagePosts() {
  return [
    { id: "demo-p1", message: "DEMO: 5 domande da fare al dentista", created_time: "2026-01-20T10:00:00+0000" },
    { id: "demo-p2", message: "DEMO: Prima visita, cosa aspettarsi", created_time: "2026-01-14T10:00:00+0000" },
  ];
}
function demoIgMedia() {
  return [
    { id: "demo-m1", caption: "DEMO: Prima e dopo sbiancamento", media_type: "CAROUSEL_ALBUM", timestamp: "2026-01-21T17:00:00+0000", like_count: 184, comments_count: 12 },
    { id: "demo-m2", caption: "DEMO: Il team si presenta", media_type: "VIDEO", timestamp: "2026-01-15T17:00:00+0000", like_count: 96, comments_count: 4 },
  ];
}
