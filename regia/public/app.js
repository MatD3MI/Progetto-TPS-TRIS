const $ = (s) => document.querySelector(s);
const api = async (path, opt = {}) => {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opt, body: opt.body && JSON.stringify(opt.body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const eur = (n) => n == null ? "—" : `${Number(n).toFixed(2)} €`;
let clients = [], cid = null, tab = "plan";

async function init() {
  const st = await api("/api/status");
  $("#badges").innerHTML =
    (st.demo ? `<span class="badge demo">DEMO: Meta non collegato</span>` : `<span class="badge ok">Meta collegato</span>`) +
    `<span class="badge ${st.publishing ? "ok" : ""}">Pubblicazione ${st.publishing ? "attiva" : "disattivata"}</span>`;
  clients = await api("/api/clients");
  $("#client").innerHTML = clients.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  cid = clients[0]?.id;
  $("#client").onchange = (e) => { cid = e.target.value; show(tab); };
  document.querySelectorAll("nav button").forEach((b) => (b.onclick = () => show(b.dataset.tab)));
  show("plan");
}

function show(t) {
  tab = t;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  document.querySelectorAll("main section").forEach((s) => (s.hidden = s.id !== t));
  ({ plan: loadPlan, perf: loadPerf, organic: loadOrganic, settings: loadSettings, agent: () => {} })[t]().catch((e) => alert(e.message));
}

async function loadPlan() {
  const posts = (await api(`/api/clients/${cid}/posts`)).sort((a, b) => (a.scheduledAt || "").localeCompare(b.scheduledAt || ""));
  $("#posts").innerHTML = posts.length ? posts.map((p) => `
    <div class="card post">
      <div style="flex:1;min-width:240px">
        <span class="st ${p.status}">${p.status}</span> <span class="muted">${p.scheduledAt ? new Date(p.scheduledAt).toLocaleString("it-IT") : "senza data"} · ${p.channels.join(", ")}</span>
        <p>${esc(p.caption)}</p>
        ${p.imageUrl ? `<a class="muted" href="${esc(p.imageUrl)}" target="_blank" rel="noopener">immagine</a>` : ""}
        ${p.status === "errore" ? `<pre>${esc(JSON.stringify(p.results, null, 2))}</pre>` : ""}
      </div>
      <div class="row">
        ${p.status === "bozza" ? `<button data-a="approve" data-id="${p.id}">Approva</button>` : ""}
        ${p.status === "approvato" ? `<button class="ghost" data-a="unapprove" data-id="${p.id}">Torna bozza</button><button data-a="publish" data-id="${p.id}">Pubblica ora</button>` : ""}
        ${p.status !== "pubblicato" ? `<button class="ghost" data-a="del" data-id="${p.id}">Elimina</button>` : ""}
      </div>
    </div>`).join("") : `<p class="muted">Nessun contenuto in calendario.</p>`;
  $("#posts").querySelectorAll("button").forEach((b) => (b.onclick = async () => {
    const id = b.dataset.id;
    try {
      if (b.dataset.a === "approve") await api(`/api/posts/${id}`, { method: "PATCH", body: { status: "approvato" } });
      if (b.dataset.a === "unapprove") await api(`/api/posts/${id}`, { method: "PATCH", body: { status: "bozza" } });
      if (b.dataset.a === "del" && confirm("Eliminare il post?")) await api(`/api/posts/${id}`, { method: "DELETE" });
      if (b.dataset.a === "publish" && confirm("Pubblicare adesso sui canali selezionati?")) await api(`/api/posts/${id}/publish`, { method: "POST" });
    } catch (e) { alert(e.message); }
    loadPlan();
  }));
}
$("#postForm").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const channels = ["instagram", "facebook"].filter((c) => f.get(c));
  if (!channels.length) return alert("Scegli almeno un canale");
  await api(`/api/clients/${cid}/posts`, { method: "POST", body: {
    caption: f.get("caption"), imageUrl: f.get("imageUrl"), link: f.get("link"), channels,
    scheduledAt: new Date(f.get("scheduledAt")).toISOString(),
  } }).catch((er) => alert(er.message));
  e.target.reset(); loadPlan();
};

async function loadPerf() {
  $("#kpis").innerHTML = `<p class="muted">Caricamento…</p>`;
  const d = await api(`/api/clients/${cid}/performance?preset=${$("#preset").value}`);
  const s = d.summary;
  $("#kpis").innerHTML = (d.demo ? `<div class="kpi" style="grid-column:1/-1;border-color:var(--warn)">Dati DEMO: collega il token Meta per vedere i dati reali.</div>` : "") +
    [["Spesa", eur(s.spend)], ["Lead", s.leads], ["CPL", eur(s.cpl)], ["CTR", `${s.ctr}%`], ["Click", s.clicks], ["Impression", s.impressions.toLocaleString("it-IT")]]
      .map(([k, v]) => `<div class="kpi"><span class="muted">${k}</span><b>${v}</b></div>`).join("");
  const issues = d.issues.map((a) => ({ livello: "alto", campagna: a.name, messaggio: `Inserzione ${a.effective_status}${a.issues_info?.[0] ? ": " + a.issues_info[0].error_summary : ""}` }));
  const all = [...issues, ...d.alerts];
  $("#alerts").innerHTML = all.length ? all.map((a) => `<div class="alert ${a.livello}"><b>${esc(a.campagna || "Piano")}</b> — ${esc(a.messaggio)}</div>`).join("") : `<div class="alert" style="border-color:var(--acc)">Nessuna segnalazione</div>`;
  $("#chart").innerHTML = chart(d.daily.map((x) => Number(x.spend)));
  const lead = (r) => Math.max(0, ...(r.actions || []).filter((a) => /lead/.test(a.action_type)).map((a) => +a.value));
  $("#rows").innerHTML = `<tr><th>Campagna</th><th>Spesa</th><th>Impr.</th><th>Freq.</th><th>CTR</th><th>CPC</th><th>Lead</th><th>CPL</th></tr>` +
    d.rows.map((r) => { const l = lead(r); return `<tr><td>${esc(r.campaign_name)}</td><td>${eur(r.spend)}</td><td>${(+r.impressions).toLocaleString("it-IT")}</td><td>${(+r.frequency || 0).toFixed(2)}</td><td>${(+r.ctr).toFixed(2)}%</td><td>${eur(r.cpc)}</td><td>${l}</td><td>${l ? eur(r.spend / l) : "—"}</td></tr>`; }).join("");
}
$("#preset").onchange = () => loadPerf();
function chart(v) {
  if (!v.length) return `<p class="muted">Nessun dato</p>`;
  const max = Math.max(...v) || 1, w = 100 / v.length;
  return `<svg viewBox="0 0 100 40" preserveAspectRatio="none">${v.map((x, i) => `<rect x="${i * w + w * 0.15}" y="${40 - (x / max) * 38}" width="${w * 0.7}" height="${(x / max) * 38}" fill="var(--acc)" rx="0.4"><title>${x.toFixed(2)} €</title></rect>`).join("")}</svg>`;
}

async function loadOrganic() {
  const d = await api(`/api/clients/${cid}/organic`);
  const err = (x) => x?.error ? `<p class="muted">Errore: ${esc(x.error)}</p>` : "";
  $("#org").innerHTML = (d.demo ? `<div class="alert">Dati DEMO</div>` : "") + `
    <div class="kpis">
      <div class="kpi"><span class="muted">Facebook · ${esc(d.page?.name)}</span><b>${d.page?.followers_count ?? "—"}</b>follower</div>
      <div class="kpi"><span class="muted">Instagram · @${esc(d.ig?.username)}</span><b>${d.ig?.followers_count ?? "—"}</b>follower</div>
    </div>
    <div class="card"><h2>Ultimi post Instagram</h2>${err(d.media)}<table>${(Array.isArray(d.media) ? d.media : []).map((m) => `<tr><td>${esc((m.caption || "").slice(0, 70))}</td><td>${m.media_type}</td><td>♥ ${m.like_count ?? "—"}</td><td>💬 ${m.comments_count ?? "—"}</td><td>${(m.timestamp || "").slice(0, 10)}</td></tr>`).join("")}</table></div>
    <div class="card"><h2>Ultimi post Facebook</h2>${err(d.posts)}<table>${(Array.isArray(d.posts) ? d.posts : []).map((p) => `<tr><td>${esc((p.message || "").slice(0, 80))}</td><td>${(p.created_time || "").slice(0, 10)}</td></tr>`).join("")}</table></div>`;
}

async function loadSettings() {
  const c = clients.find((x) => x.id === cid);
  const f = $("#setForm");
  for (const k of ["adAccountId", "pageId", "igUserId"]) f[k].value = c.meta[k] || "";
  for (const k of ["cplTarget", "ctrMin", "frequencyMax", "dailyBudgetMax"]) f[k].value = c.kpi?.[k] ?? "";
}
$("#setForm").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target, num = (k) => f[k].value === "" ? undefined : Number(f[k].value);
  const upd = await api(`/api/clients/${cid}`, { method: "PATCH", body: {
    meta: { adAccountId: f.adAccountId.value.trim(), pageId: f.pageId.value.trim(), igUserId: f.igUserId.value.trim() },
    kpi: { cplTarget: num("cplTarget"), ctrMin: num("ctrMin"), frequencyMax: num("frequencyMax"), dailyBudgetMax: num("dailyBudgetMax") },
  } });
  clients = clients.map((x) => (x.id === cid ? upd : x));
  alert("Salvato");
};
$("#discover").onclick = async () => { $("#disc").textContent = "…"; $("#disc").textContent = JSON.stringify(await api("/api/meta/discover").catch((e) => ({ error: e.message })), null, 2); };
$("#ask").onclick = async () => {
  const c = clients.find((x) => x.id === cid);
  $("#answer").textContent = "L'agente sta leggendo i dati… (può richiedere un minuto)";
  try { $("#answer").textContent = (await api("/api/agent", { method: "POST", body: { question: `Cliente: ${c.name} (id ${c.id}). ${$("#q").value}` } })).answer; }
  catch (e) { $("#answer").textContent = "Errore: " + e.message; }
};
init();
