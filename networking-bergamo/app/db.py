"""Database SQLite della piattaforma (solo libreria standard)."""
import json
import os
import sqlite3
import hashlib
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("NB_DB", os.path.join(ROOT, "data", "networking.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    date_start TEXT,
    date_end TEXT,
    time TEXT,
    date_confidence TEXT DEFAULT 'confermata',
    venue TEXT,
    city TEXT,
    in_provincia INTEGER DEFAULT 1,
    organizer TEXT,
    category TEXT,
    sectors TEXT DEFAULT '[]',
    audience TEXT,
    cost TEXT,
    url TEXT,
    speakers TEXT DEFAULT '[]',
    networking_score INTEGER DEFAULT 3,
    why TEXT,
    notes TEXT,
    page_text TEXT,
    source TEXT DEFAULT 'seed',
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT,
    company TEXT,
    company_city TEXT,
    sector TEXT,
    subsector TEXT,
    company_website TEXT,
    linkedin_url TEXT,
    instagram_url TEXT,
    facebook_url TEXT,
    source_urls TEXT DEFAULT '[]',
    confidence TEXT,
    verification TEXT,
    ai_fit TEXT,
    notes TEXT,
    affiliations TEXT DEFAULT '[]',
    keywords TEXT DEFAULT '[]',
    tracked INTEGER DEFAULT 0,
    priority INTEGER DEFAULT 3,
    last_scan TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS sightings (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    event_id TEXT,
    date TEXT,
    title TEXT,
    level TEXT,          -- confermata | probabile | possibile | segnale
    reason TEXT,
    source_url TEXT,
    snippet TEXT,
    channel TEXT,        -- evento | news | web | linkedin | instagram | facebook | affiliazione
    found_at TEXT,
    dismissed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT,
    started_at TEXT,
    finished_at TEXT,
    summary TEXT
);
"""

JSON_FIELDS = {"sectors", "speakers", "source_urls", "affiliations", "keywords"}


def now():
    return datetime.now().replace(microsecond=0).isoformat()


def make_id(*parts):
    raw = "|".join((p or "").strip().lower() for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def connect(path=None):
    path = path or DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(people)")}
    if "verification" not in cols:
        con.execute("ALTER TABLE people ADD COLUMN verification TEXT")
    return con


def row_to_dict(row):
    d = dict(row)
    for k in JSON_FIELDS & d.keys():
        try:
            d[k] = json.loads(d[k] or "[]")
        except ValueError:
            d[k] = []
    return d


def _dump(v):
    return json.dumps(v or [], ensure_ascii=False)


def upsert_event(con, ev, source="seed"):
    eid = ev.get("id") or make_id(ev.get("title"), ev.get("date_start"))
    ts = now()
    con.execute(
        """INSERT INTO events (id,title,date_start,date_end,time,date_confidence,venue,city,in_provincia,
        organizer,category,sectors,audience,cost,url,speakers,networking_score,why,notes,page_text,source,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET title=excluded.title,date_start=excluded.date_start,date_end=excluded.date_end,
        time=excluded.time,date_confidence=excluded.date_confidence,venue=excluded.venue,city=excluded.city,
        in_provincia=excluded.in_provincia,organizer=excluded.organizer,category=excluded.category,sectors=excluded.sectors,
        audience=excluded.audience,cost=excluded.cost,url=excluded.url,speakers=excluded.speakers,
        networking_score=excluded.networking_score,why=excluded.why,notes=excluded.notes,
        page_text=COALESCE(excluded.page_text, events.page_text),updated_at=excluded.updated_at""",
        (eid, ev.get("title"), ev.get("date_start"), ev.get("date_end"), ev.get("time"),
         ev.get("date_confidence", "confermata"), ev.get("venue"), ev.get("city"),
         1 if ev.get("in_provincia", True) else 0, ev.get("organizer"), ev.get("category"),
         _dump(ev.get("sectors")), ev.get("audience"), ev.get("cost"), ev.get("url"),
         _dump(ev.get("speakers")), int(ev.get("networking_score") or 3), ev.get("why"),
         ev.get("notes"), ev.get("page_text"), source, ts, ts),
    )
    return eid


def upsert_person(con, p):
    pid = p.get("id") or make_id(p.get("name"), p.get("company"))
    existing = con.execute("SELECT tracked, keywords, affiliations FROM people WHERE id=?", (pid,)).fetchone()
    tracked = p.get("tracked")
    if tracked is None:
        tracked = existing["tracked"] if existing else 0
    con.execute(
        """INSERT INTO people (id,name,role,company,company_city,sector,subsector,company_website,linkedin_url,
        instagram_url,facebook_url,source_urls,confidence,ai_fit,notes,affiliations,keywords,tracked,priority,created_at,verification)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET role=excluded.role,company=excluded.company,company_city=excluded.company_city,
        sector=excluded.sector,subsector=excluded.subsector,company_website=excluded.company_website,
        linkedin_url=COALESCE(excluded.linkedin_url, people.linkedin_url),
        instagram_url=COALESCE(excluded.instagram_url, people.instagram_url),
        facebook_url=COALESCE(excluded.facebook_url, people.facebook_url),
        source_urls=excluded.source_urls,confidence=excluded.confidence,verification=excluded.verification,ai_fit=excluded.ai_fit,notes=excluded.notes,
        affiliations=excluded.affiliations,keywords=excluded.keywords,tracked=excluded.tracked,priority=excluded.priority""",
        (pid, p.get("name"), p.get("role"), p.get("company"), p.get("company_city"), p.get("sector"),
         p.get("subsector"), p.get("company_website"), p.get("linkedin_url"), p.get("instagram_url"),
         p.get("facebook_url"), _dump(p.get("source_urls")), p.get("confidence"), p.get("ai_fit"),
         p.get("notes"), _dump(p.get("affiliations")), _dump(p.get("keywords")), 1 if tracked else 0,
         int(p.get("priority") or 3), now(), p.get("verification")),
    )
    return pid


def add_sighting(con, s):
    sid = make_id(s["person_id"], s.get("event_id") or "", s.get("source_url") or "", s.get("date") or "")
    cur = con.execute(
        """INSERT OR IGNORE INTO sightings (id,person_id,event_id,date,title,level,reason,source_url,snippet,channel,found_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, s["person_id"], s.get("event_id"), s.get("date"), s.get("title"), s.get("level"),
         s.get("reason"), s.get("source_url"), (s.get("snippet") or "")[:600], s.get("channel"), now()),
    )
    return cur.rowcount == 1
