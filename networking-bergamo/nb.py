#!/usr/bin/env python3
"""Networking Bergamo — riga di comando.

  python3 nb.py check            # Controller: valida data/raw/*.json e scrive data/controller_report.json
  python3 nb.py seed             # importa nel DB i record che passano il controller
  python3 nb.py scrape-events    # legge i calendari delle fonti + aggiorna testo pagine evento
  python3 nb.py track [--id ID]  # scansiona le persone in watchlist (tracked=1)
  python3 nb.py daily            # scrape-events + track (da mettere in cron una volta al giorno)
  python3 nb.py serve [--port 8765]
  python3 nb.py add "Nome Cognome" --company "Azienda" [--keywords "a,b"]
"""
import argparse
import glob
import json
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from app import db  # noqa: E402
from scrapers import controller, events as ev_scraper, tracker  # noqa: E402

RAW = os.path.join(ROOT, "data", "raw")
REPORT = os.path.join(ROOT, "data", "controller_report.json")


def load_raw():
    def load(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    events = load(os.path.join(RAW, "events.json")) if os.path.exists(os.path.join(RAW, "events.json")) else []
    people = []
    for p in sorted(glob.glob(os.path.join(RAW, "people_*.json"))):
        people.extend(load(p))
    return events, merge_duplicates(people)


def merge_duplicates(people):
    """Unisce i record della stessa persona arrivati da lotti diversi (stesso nome + azienda simile)."""
    from scrapers.textutil import norm
    out = []
    for p in people:
        toks = {t for t in norm(p.get("company")).split() if len(t) > 3}
        twin = next((q for q in out if norm(q.get("name")) == norm(p.get("name")) and
                     (toks & {t for t in norm(q.get("company")).split() if len(t) > 3} or not toks)), None)
        if not twin:
            out.append(dict(p))
            continue
        twin["source_urls"] = list(dict.fromkeys((twin.get("source_urls") or []) + (p.get("source_urls") or [])))
        if p.get("confidence") == "alta":
            twin["confidence"] = "alta"
        for k, v in p.items():
            if v and not twin.get(k):
                twin[k] = v
        twin["source_year"] = max([y for y in (twin.get("source_year"), p.get("source_year")) if isinstance(y, int)] or [None]) if any(isinstance(y, int) for y in (twin.get("source_year"), p.get("source_year"))) else None
    return out


def cmd_check(_a=None, quiet=False):
    events, people = load_raw()
    rep = controller.run(events, people)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    if not quiet:
        print(json.dumps(rep["summary"], ensure_ascii=False, indent=1))
        for k in ("events", "people"):
            for r in rep[k]:
                if r["errors"]:
                    print(f"[SCARTATO {k}] {r.get('title') or r.get('name')}: {'; '.join(r['errors'])}")
    return events, people, rep


ASSOCIAZIONI = {
    "confindustria": "Confindustria Bergamo", "confartigianato": "Confartigianato Bergamo",
    "ascom": "Ascom Confcommercio Bergamo", "confcommercio": "Ascom Confcommercio Bergamo",
    "federmobili": "Ascom Confcommercio Bergamo", "cna": "CNA Bergamo", "federlegno": "FederlegnoArredo",
    "ordine degli architetti": "Ordine Architetti Bergamo", "rotary": "Rotary", "lions": "Lions",
}


def infer_affiliations(p):
    """Deduce le associazioni citate nel ruolo/note/evidence (servono al livello 'possibile')."""
    from scrapers.textutil import norm
    blob = " " + norm(" ".join(str(p.get(k) or "") for k in ("role", "notes", "evidence"))) + " "
    return [v for k, v in ASSOCIAZIONI.items() if " " + norm(k) in blob]


def cmd_seed(_a=None):
    events, people, rep = cmd_check(quiet=True)
    con = db.connect()
    ne = npp = 0
    for ev, r in zip(events, rep["events"]):
        if not r["errors"]:
            db.upsert_event(con, ev, source="researcher")
            ne += 1
    for p, r in zip(people, rep["people"]):
        if not r["errors"]:
            p = dict(p)
            p.setdefault("keywords", [])
            if not p.get("verification"):
                p["verification"] = ("non-verificato" if "non verificato" in (p.get("notes") or "").lower()
                                     else "verificato")
            p["affiliations"] = sorted(set((p.get("affiliations") or []) + infer_affiliations(p)))
            p["tracked"] = None  # mantiene lo stato esistente
            db.upsert_person(con, p)
            npp += 1
    # di default tracciamo le persone ad alta confidence in provincia (modificabile dalla dashboard)
    ns = import_agent_sightings(con)
    print(f"Avvistamenti dall'agente tracker: {ns}")
    # primo import: tutte le persone validate entrano in watchlist (disattivabili dalla dashboard)
    if con.execute("SELECT COUNT(*) FROM people WHERE tracked=1").fetchone()[0] == 0:
        con.execute("UPDATE people SET tracked=1")
    con.commit()
    print(f"Importati {ne} eventi e {npp} persone. Report controller: {REPORT}")


def import_agent_sightings(con):
    """Importa data/raw/sightings_agent.json (avvistamenti trovati dall'agente tracker con WebSearch)."""
    from scrapers.textutil import norm
    path = os.path.join(RAW, "sightings_agent.json")
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    people = {norm(r["name"]): r["id"] for r in con.execute("SELECT id,name FROM people")}
    events = [db.row_to_dict(r) for r in con.execute("SELECT * FROM events")]
    today = date.today().isoformat()
    n = 0
    for r in rows:
        pid = people.get(norm(r.get("person_name")))
        if not pid or not r.get("date") or r["date"] < today or not r.get("source_url"):
            continue
        s = {"person_id": pid, "date": r["date"], "title": r.get("event_title"), "level": r.get("level", "possibile"),
             "reason": r.get("reason") or "Trovato dall'agente tracker", "source_url": r["source_url"],
             "snippet": r.get("snippet"), "channel": r.get("channel") or "web"}
        s = tracker.link_to_events(s, events)
        n += db.add_sighting(con, s)
    return n


def cmd_scrape_events(_a=None):
    con = db.connect()
    n_new = n_txt = 0
    errors = []
    for src in ev_scraper.load_sources(ROOT):
        try:
            for ev in ev_scraper.scrape_source(src):
                err, _ = controller.check_event(ev, date.today())
                if not err:
                    db.upsert_event(con, ev, source="scraper")
                    n_new += 1
        except Exception as e:
            errors.append(f"{src.get('name')}: {e}")
    today = date.today().isoformat()
    for row in con.execute("SELECT id,url FROM events WHERE COALESCE(date_end,date_start)>=?", (today,)).fetchall():
        try:
            txt = ev_scraper.refresh_page_text(dict(row))
            if txt:
                con.execute("UPDATE events SET page_text=? WHERE id=?", (txt, row["id"]))
                n_txt += 1
        except Exception as e:
            errors.append(f"pagina {row['url']}: {e}")
    con.commit()
    print(f"Eventi da calendari: {n_new}; pagine evento aggiornate: {n_txt}; errori: {len(errors)}")
    for e in errors[:15]:
        print("  -", e)
    return errors


def cmd_track(a=None, only_id=None):
    only_id = only_id or (getattr(a, "id", None) if a else None)
    con = db.connect()
    events = [db.row_to_dict(r) for r in con.execute("SELECT * FROM events")]
    q = "SELECT * FROM people WHERE id=?" if only_id else "SELECT * FROM people WHERE tracked=1 ORDER BY priority DESC"
    people = [db.row_to_dict(r) for r in con.execute(q, (only_id,) if only_id else ())]
    started = db.now()
    tot_new, all_err = 0, []
    for p in people:
        sightings, errs = tracker.scan_person(p, events)
        all_err.extend(errs)
        for s in sightings:
            s = tracker.link_to_events(s, events)
            s["person_id"] = p["id"]
            tot_new += db.add_sighting(con, s)
        con.execute("UPDATE people SET last_scan=? WHERE id=?", (db.now(), p["id"]))
        con.commit()
        print(f"  {p['name']}: {len(sightings)} segnali, errori rete {len(errs)}")
    summary = {"persone": len(people), "nuovi_avvistamenti": tot_new, "errori": len(all_err),
               "esempi_errori": all_err[:5]}
    con.execute("INSERT INTO runs (kind,started_at,finished_at,summary) VALUES (?,?,?,?)",
                ("track", started, db.now(), json.dumps(summary, ensure_ascii=False)))
    con.commit()
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def cmd_daily(a=None):
    cmd_scrape_events()
    cmd_track()


def cmd_add(a):
    con = db.connect()
    pid = db.upsert_person(con, {"name": a.name, "company": a.company, "role": a.role, "tracked": 1,
                                 "keywords": [k.strip() for k in (a.keywords or "").split(",") if k.strip()],
                                 "source_urls": [], "confidence": "manuale", "priority": 4})
    con.commit()
    print("Aggiunto", a.name, pid)


def cmd_serve(a):
    from app.server import serve
    serve(port=a.port)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("seed").set_defaults(fn=cmd_seed)
    sub.add_parser("scrape-events").set_defaults(fn=cmd_scrape_events)
    t = sub.add_parser("track")
    t.add_argument("--id")
    t.set_defaults(fn=cmd_track)
    sub.add_parser("daily").set_defaults(fn=cmd_daily)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_serve)
    ad = sub.add_parser("add")
    ad.add_argument("name")
    ad.add_argument("--company")
    ad.add_argument("--role")
    ad.add_argument("--keywords")
    ad.set_defaults(fn=cmd_add)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
