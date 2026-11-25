// Archivio su file JSON: clienti e piano editoriale. Sufficiente per un team piccolo.
import { readFileSync, writeFileSync, existsSync, renameSync } from "node:fs";
import { randomUUID } from "node:crypto";

const DB = new URL("../data/db.json", import.meta.url);
const SEED = new URL("../data/seed.json", import.meta.url);

function load() {
  return JSON.parse(readFileSync(existsSync(DB) ? DB : SEED, "utf8"));
}
let db = load();

function save() {
  const tmp = new URL("../data/db.json.tmp", import.meta.url);
  writeFileSync(tmp, JSON.stringify(db, null, 2));
  renameSync(tmp, DB);
}

export const store = {
  listClients: () => structuredClone(db.clients),
  getClient: (id) => structuredClone(db.clients.find((c) => c.id === id) ?? null),
  updateClient(id, patch) {
    const c = db.clients.find((x) => x.id === id);
    if (!c) return null;
    if (patch.name) c.name = String(patch.name);
    if (patch.meta) c.meta = { ...c.meta, ...pick(patch.meta, ["adAccountId", "pageId", "igUserId"]) };
    if (patch.kpi) c.kpi = { ...c.kpi, ...patch.kpi };
    save();
    return structuredClone(c);
  },
  addClient({ name }) {
    const id = String(name).toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    if (!id || db.clients.some((c) => c.id === id)) throw new Error("Nome cliente non valido o già presente");
    const c = { id, name, meta: { adAccountId: "", pageId: "", igUserId: "" }, kpi: { cplTarget: 15, ctrMin: 1, frequencyMax: 3.5, dailyBudgetMax: 100 } };
    db.clients.push(c);
    save();
    return structuredClone(c);
  },

  listPosts: (clientId) => structuredClone(db.posts.filter((p) => !clientId || p.clientId === clientId)),
  getPost: (id) => structuredClone(db.posts.find((p) => p.id === id) ?? null),
  addPost(input) {
    const p = {
      id: randomUUID(),
      clientId: input.clientId,
      channels: input.channels ?? ["instagram", "facebook"],
      caption: input.caption ?? "",
      imageUrl: input.imageUrl ?? "",
      link: input.link ?? "",
      scheduledAt: input.scheduledAt ?? null,
      status: input.status ?? "bozza", // bozza | approvato | pubblicato | errore
      results: {},
      createdAt: new Date().toISOString(),
    };
    db.posts.push(p);
    save();
    return structuredClone(p);
  },
  updatePost(id, patch) {
    const p = db.posts.find((x) => x.id === id);
    if (!p) return null;
    Object.assign(p, pick(patch, ["channels", "caption", "imageUrl", "link", "scheduledAt", "status", "results"]));
    save();
    return structuredClone(p);
  },
  deletePost(id) {
    const n = db.posts.length;
    db.posts = db.posts.filter((p) => p.id !== id);
    if (db.posts.length !== n) save();
    return db.posts.length !== n;
  },
};

function pick(obj, keys) {
  return Object.fromEntries(keys.filter((k) => obj[k] !== undefined).map((k) => [k, obj[k]]));
}
