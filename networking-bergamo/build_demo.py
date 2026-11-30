#!/usr/bin/env python3
"""Genera dist/demo.html: la dashboard con i dati incorporati (si apre senza server, anche dal telefono)."""
import json
import os
import sqlite3
import sys
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from app import db  # noqa: E402


def main(out=os.path.join(ROOT, "dist", "demo.html")):
    con = db.connect()
    today = date.today().isoformat()
    events = []
    for r in con.execute("SELECT * FROM events WHERE COALESCE(date_end,date_start)>=? ORDER BY date_start", (today,)):
        d = db.row_to_dict(r)
        d.pop("page_text", None)
        events.append(d)
    people = [dict(db.row_to_dict(r), n_sightings=r["n"]) for r in con.execute(
        """SELECT p.*, (SELECT COUNT(*) FROM sightings s WHERE s.person_id=p.id AND s.dismissed=0) n
           FROM people p ORDER BY p.tracked DESC, p.priority DESC, p.name""")]
    agenda = [dict(r) for r in con.execute(
        """SELECT s.*, p.name person_name, p.company person_company, p.role person_role, e.title event_title,
           e.venue event_venue, e.city event_city, e.url event_url FROM sightings s JOIN people p ON p.id=s.person_id
           LEFT JOIN events e ON e.id=s.event_id WHERE s.dismissed=0 AND (s.date IS NULL OR s.date>=?)
           ORDER BY CASE WHEN s.date IS NULL THEN 1 ELSE 0 END, s.date""", (today,))]
    rep_p = os.path.join(ROOT, "data", "controller_report.json")
    report = json.load(open(rep_p, encoding="utf-8")) if os.path.exists(rep_p) else {"summary": {}}
    import glob
    report["audit"] = []
    for audit_p in sorted(glob.glob(os.path.join(ROOT, "data", "raw", "audit*.json"))):
        report["audit"].extend(json.load(open(audit_p, encoding="utf-8")))
    data = {"generated_at": db.now().replace("T", " "), "events": events, "people": people,
            "agenda": agenda, "report": report}
    html = open(os.path.join(ROOT, "app", "static", "index.html"), encoding="utf-8").read()
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace('<script id="demo-data" type="application/json">null</script>',
                        f'<script id="demo-data" type="application/json">{blob}</script>')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write(html)
    # variante per Artifact claude.ai: senza doctype/html/head/body (il wrapper lo aggiunge la piattaforma)
    import re
    frag = re.sub(r"<!doctype html>\s*<html[^>]*>\s*<head>\s*<meta charset=\"utf-8\">\s*<meta name=\"viewport\"[^>]*>", "", html, flags=re.I)
    # dati accanto alla pagina (data.json) invece che incorporati
    frag = frag.replace(f'<script id="demo-data" type="application/json">{blob}</script>',
                        '<script id="demo-data" type="application/json">null</script>'
                        '<script>window.DEMO_URL="data.json"</script>')
    with open(os.path.join(os.path.dirname(out), "data.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False))
    frag = frag.replace("</head>", "").replace("<body>", "").replace("</body>", "").replace("</html>", "")
    open(out.replace(".html", "-artifact.html"), "w", encoding="utf-8").write(frag)
    print(f"{out}: {len(events)} eventi, {len(people)} persone, {len(agenda)} avvistamenti")


if __name__ == "__main__":
    main(*sys.argv[1:])
