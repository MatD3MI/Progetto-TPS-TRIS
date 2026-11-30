"""Scraper eventi: legge i calendari in data/raw/event_sources.json (JSON-LD schema.org/Event)
e aggiorna il testo delle pagine evento (serve al tracker per trovare i nomi dei relatori)."""
import json
import os
import urllib.parse
from datetime import date

from . import web
from .textutil import html_to_text, norm

COMUNI_BG = [
    "seriate", "dalmine", "treviglio", "albino", "lovere", "ponte san pietro", "grumello del monte",
    "calcinate", "martinengo", "romano di lombardia", "clusone", "zogno", "brembate", "caravaggio",
    "stezzano", "curno", "orio al serio", "azzano san paolo", "osio sotto", "osio sopra", "nembro",
    "alzano lombardo", "sarnico", "trescore balneario", "villa d alme", "ranica", "torre boldone",
    "gorle", "pedrengo", "scanzorosciate", "grassobbio", "zanica", "lallio", "treviolo", "mozzo",
    "valbrembo", "sorisole", "almenno", "ponteranica", "cisano bergamasco", "bonate", "mapello",
    "terno d isola", "calusco d adda", "capriate san gervasio", "verdellino", "verdello", "ciserano",
    "arcene", "cologno al serio", "urgnano", "spirano", "ghisalba", "palosco", "telgate", "chiuduno",
    "castelli calepio", "costa volpino", "endine gaiano", "casazza", "gazzaniga", "leffe", "gandino",
    "vertova", "piazza brembana", "san pellegrino terme", "castione della presolana", "rovetta",
    "selvino", "foppolo", "brusaporto", "bagnatica", "costa di mezzate", "gorlago", "carobbio degli angeli",
    "cenate sotto", "mornico al serio", "bolgare", "cividate al piano", "calcio", "fara gera d adda",
    "canonica d adda", "brignano gera d adda", "kilometro rosso", "chorus life", "fiera di bergamo",
]


def in_bergamo(text):
    t = " " + norm(text) + " "
    if " bg " in t or " bergamo " in t or "bergamasc" in t:
        return True
    return any(" " + c + " " in t for c in COMUNI_BG)


def _place(ev):
    loc = ev.get("location") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    if isinstance(loc, str):
        return loc, loc
    addr = loc.get("address") or {}
    if isinstance(addr, str):
        return loc.get("name"), addr
    city = " ".join(str(addr.get(k) or "") for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode"))
    return loc.get("name"), city.strip()


def normalize_jsonld(ev, source_url):
    start = (ev.get("startDate") or "")[:10]
    end = (ev.get("endDate") or "")[:10] or None
    venue, city = _place(ev)
    performers = ev.get("performer") or []
    if isinstance(performers, dict):
        performers = [performers]
    speakers = [p.get("name") for p in performers if isinstance(p, dict) and p.get("name")]
    org = ev.get("organizer") or {}
    if isinstance(org, list):
        org = org[0] if org else {}
    url = ev.get("url") or source_url
    if isinstance(url, list):
        url = url[0]
    return {
        "title": (ev.get("name") or "").strip(),
        "date_start": start or None, "date_end": end if end != start else None,
        "time": (ev.get("startDate") or "")[11:16] or None, "date_confidence": "confermata",
        "venue": venue, "city": city or "", "in_provincia": in_bergamo(f"{venue} {city}"),
        "organizer": org.get("name") if isinstance(org, dict) else str(org),
        "category": "networking", "sectors": [], "audience": None, "cost": None,
        "url": urllib.parse.urljoin(source_url, url), "speakers": speakers,
        "networking_score": 3, "why": "Trovato automaticamente dal calendario della fonte",
        "notes": (ev.get("description") or "")[:400] or None,
    }


def scrape_source(src, today=None, fetch_fn=None):
    today = today or date.today()
    fetch_fn = fetch_fn or web.fetch
    raw = fetch_fn(src["url"])
    _, ld, _ = html_to_text(raw)
    out = []
    for ev in web.jsonld_events(ld):
        n = normalize_jsonld(ev, src["url"])
        if n["title"] and n["date_start"] and n["date_start"] >= today.isoformat():
            n["organizer"] = n["organizer"] or src.get("name")
            out.append(n)
    return out


def load_sources(root):
    p = os.path.join(root, "data", "raw", "event_sources.json")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def refresh_page_text(ev, fetch_fn=None):
    fetch_fn = fetch_fn or web.fetch
    if not ev.get("url"):
        return None
    text = html_to_text(fetch_fn(ev["url"]))[0]
    return text[:60000]
