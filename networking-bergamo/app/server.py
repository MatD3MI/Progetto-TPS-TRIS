"""Server HTTP della dashboard (solo libreria standard). Avvio: python3 nb.py serve"""
import json
import os
import threading
import urllib.parse
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from . import db

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
REPORT = os.path.join(db.ROOT, "data", "controller_report.json")
_scanning = set()


def _scan_async(pid):
    def job():
        try:
            import nb
            nb.cmd_track(only_id=pid)
        finally:
            _scanning.discard(pid)
    _scanning.add(pid)
    threading.Thread(target=job, daemon=True).start()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    # ---------- GET ----------
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if not u.path.startswith("/api/"):
            return super().do_GET()
        con = db.connect()
        today = date.today().isoformat()
        if u.path == "/api/events":
            rows = con.execute("SELECT * FROM events WHERE COALESCE(date_end,date_start)>=? ORDER BY date_start", (today,))
            out = []
            for r in rows:
                d = db.row_to_dict(r)
                d.pop("page_text", None)
                out.append(d)
            return self._json(out)
        if u.path == "/api/people":
            rows = con.execute("""SELECT p.*, (SELECT COUNT(*) FROM sightings s WHERE s.person_id=p.id AND s.dismissed=0
                                  AND (s.date IS NULL OR s.date>=?)) AS n_sightings FROM people p
                                  ORDER BY p.tracked DESC, p.priority DESC, p.name""", (today,))
            out = [dict(db.row_to_dict(r), scanning=r["id"] in _scanning) for r in rows]
            return self._json(out)
        if u.path == "/api/agenda":
            rows = con.execute("""SELECT s.*, p.name AS person_name, p.company AS person_company, p.role AS person_role,
                e.title AS event_title, e.venue AS event_venue, e.city AS event_city, e.url AS event_url
                FROM sightings s JOIN people p ON p.id=s.person_id LEFT JOIN events e ON e.id=s.event_id
                WHERE s.dismissed=0 AND (s.date IS NULL OR s.date>=?)
                ORDER BY CASE WHEN s.date IS NULL THEN 1 ELSE 0 END, s.date,
                CASE s.level WHEN 'confermata' THEN 0 WHEN 'probabile' THEN 1 WHEN 'possibile' THEN 2 ELSE 3 END""",
                               (today,))
            return self._json([dict(r) for r in rows])
        if u.path == "/api/report":
            if os.path.exists(REPORT):
                with open(REPORT, encoding="utf-8") as f:
                    return self._json(json.load(f))
            return self._json({"summary": {}, "events": [], "people": []})
        if u.path == "/api/runs":
            rows = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 20")
            return self._json([dict(r) for r in rows])
        return self._json({"error": "not found"}, 404)

    # ---------- POST / PATCH / DELETE ----------
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        con = db.connect()
        parts = u.path.strip("/").split("/")
        if u.path == "/api/people":
            b = self._body()
            if not (b.get("name") or "").strip():
                return self._json({"error": "nome obbligatorio"}, 400)
            split = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()] if isinstance(v, str) else (v or [])
            pid = db.upsert_person(con, {
                "name": b["name"].strip(), "company": b.get("company"), "role": b.get("role"),
                "company_city": b.get("company_city"), "sector": b.get("sector"),
                "linkedin_url": b.get("linkedin_url") or None, "instagram_url": b.get("instagram_url") or None,
                "facebook_url": b.get("facebook_url") or None, "keywords": split(b.get("keywords")),
                "affiliations": split(b.get("affiliations")), "source_urls": [], "confidence": "manuale",
                "notes": b.get("notes"), "tracked": 1, "priority": int(b.get("priority") or 4)})
            con.commit()
            if b.get("scan_now", True):
                _scan_async(pid)
            return self._json({"id": pid}, 201)
        if len(parts) == 3 and parts[:2] == ["api", "scan"]:
            _scan_async(parts[2])
            return self._json({"ok": True, "scanning": parts[2]})
        if len(parts) == 4 and parts[:2] == ["api", "sightings"] and parts[3] == "dismiss":
            con.execute("UPDATE sightings SET dismissed=1 WHERE id=?", (parts[2],))
            con.commit()
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)

    def do_PATCH(self):
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "people"]:
            b = self._body()
            con = db.connect()
            for field in ("tracked", "priority"):
                if field in b:
                    con.execute(f"UPDATE people SET {field}=? WHERE id=?", (int(b[field]), parts[2]))
            for field in ("keywords", "affiliations"):
                if field in b:
                    con.execute(f"UPDATE people SET {field}=? WHERE id=?",
                                (json.dumps(b[field], ensure_ascii=False), parts[2]))
            con.commit()
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)

    def do_DELETE(self):
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "people"]:
            con = db.connect()
            con.execute("DELETE FROM sightings WHERE person_id=?", (parts[2],))
            con.execute("DELETE FROM people WHERE id=?", (parts[2],))
            con.commit()
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)


def serve(port=8765):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Dashboard: http://127.0.0.1:{port}")
    srv.serve_forever()
