// Calcoli puri sui dati Meta: riepilogo e controlli KPI. Nessuna I/O, testabile.
const num = (v) => Number(v ?? 0) || 0;
export const leadsOf = (row) =>
  (row.actions ?? []).filter((a) => ["lead", "onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead"].includes(a.action_type))
    .reduce((s, a) => Math.max(s, num(a.value)), 0);

export function summarize(rows) {
  const t = rows.reduce((a, r) => ({
    spend: a.spend + num(r.spend), impressions: a.impressions + num(r.impressions),
    clicks: a.clicks + num(r.clicks), leads: a.leads + leadsOf(r),
  }), { spend: 0, impressions: 0, clicks: 0, leads: 0 });
  return {
    ...t,
    spend: +t.spend.toFixed(2),
    ctr: t.impressions ? +((t.clicks / t.impressions) * 100).toFixed(2) : 0,
    cpl: t.leads ? +(t.spend / t.leads).toFixed(2) : null,
  };
}

// Restituisce un elenco di segnalazioni { livello, campagna, messaggio }.
export function checkKpis(rows, kpi = {}, { days = 7 } = {}) {
  const alerts = [];
  for (const r of rows) {
    const name = r.campaign_name ?? r.ad_name ?? r.adset_name ?? "?";
    const spend = num(r.spend), leads = leadsOf(r), ctr = num(r.ctr), freq = num(r.frequency);
    if (kpi.cplTarget && leads > 0 && spend / leads > kpi.cplTarget * 1.3)
      alerts.push({ livello: "alto", campagna: name, messaggio: `CPL ${(spend / leads).toFixed(2)}€ oltre il target ${kpi.cplTarget}€ (+30%)` });
    if (kpi.cplTarget && leads === 0 && spend > kpi.cplTarget * 2)
      alerts.push({ livello: "alto", campagna: name, messaggio: `${spend.toFixed(2)}€ spesi senza lead` });
    if (kpi.ctrMin && num(r.impressions) > 1000 && ctr < kpi.ctrMin)
      alerts.push({ livello: "medio", campagna: name, messaggio: `CTR ${ctr.toFixed(2)}% sotto il minimo ${kpi.ctrMin}%` });
    if (kpi.frequencyMax && freq > kpi.frequencyMax)
      alerts.push({ livello: "medio", campagna: name, messaggio: `Frequenza ${freq.toFixed(2)} oltre ${kpi.frequencyMax}: possibile saturazione` });
  }
  const tot = summarize(rows);
  if (kpi.dailyBudgetMax && tot.spend / days > kpi.dailyBudgetMax)
    alerts.push({ livello: "alto", campagna: "(account)", messaggio: `Spesa media ${(tot.spend / days).toFixed(2)}€/giorno oltre il tetto ${kpi.dailyBudgetMax}€` });
  return alerts;
}

// Controlli sul piano editoriale (nessuna chiamata esterna).
export function checkPlan(posts, now = new Date()) {
  const alerts = [];
  const in7 = new Date(now.getTime() + 7 * 864e5);
  const upcoming = posts.filter((p) => p.scheduledAt && new Date(p.scheduledAt) >= now && new Date(p.scheduledAt) <= in7);
  if (upcoming.length === 0) alerts.push({ livello: "medio", messaggio: "Nessun contenuto programmato nei prossimi 7 giorni" });
  for (const p of upcoming) {
    if (p.status === "bozza") alerts.push({ livello: "medio", messaggio: `Post del ${p.scheduledAt.slice(0, 10)} ancora in bozza (non approvato)` });
    if (p.channels.includes("instagram") && !p.imageUrl) alerts.push({ livello: "alto", messaggio: `Post del ${p.scheduledAt.slice(0, 10)} su Instagram senza immagine` });
  }
  for (const p of posts.filter((x) => x.status === "errore")) alerts.push({ livello: "alto", messaggio: `Pubblicazione fallita: post ${p.id.slice(0, 8)}` });
  return alerts;
}
