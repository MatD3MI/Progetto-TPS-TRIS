"""Person tracker: per ogni persona in watchlist cerca segnali pubblici di presenza a eventi futuri.

Livelli di affidabilità di un avvistamento:
  confermata : il nome compare nella pagina ufficiale / lista relatori di un evento in database
  probabile  : articolo o post pubblico che cita nome + parola di presenza + data futura
  possibile  : la persona appartiene a un'associazione che organizza l'evento (es. consigliere Confindustria)
  segnale    : menzione recente con parola di presenza ma senza data -> da verificare a mano
"""
import json
import urllib.parse
from datetime import date, timedelta

from . import web
from .textutil import (contains_name, extract_dates, find_name_positions, html_to_text, norm,
                       presence_keywords, window)

HORIZON_DAYS = 365
GENERIC = {"bergamo", "imprese", "provincia", "della", "di", "del", "gruppo", "club"}
SOCIAL = {"linkedin.com": "linkedin", "instagram.com": "instagram", "facebook.com": "facebook"}


def channel_of(url, provider):
    host = urllib.parse.urlparse(url or "").netloc.lower()
    for dom, ch in SOCIAL.items():
        if dom in host:
            return ch
    return "news" if provider == "google-news" else "web"


def build_queries(person):
    n = person["name"]
    q = f'"{n}"'
    company = person.get("company") or ""
    queries = [
        ("news", f"{q}"),
        ("news", f"{q} (relatore OR ospite OR interviene OR convegno OR evento)"),
        ("web", f"{q} {company} evento Bergamo".strip()),
        ("web", f"site:linkedin.com/posts {q}"),
        ("web", f"site:instagram.com {q}"),
        ("web", f"site:facebook.com {q} evento"),
    ]
    for kw in person.get("keywords") or []:
        queries.append(("web", f"{q} {kw}"))
    return queries


def match_events(person, events, today):
    """Avvistamenti dagli eventi in DB (relatori o testo della pagina evento)."""
    out = []
    affs = [norm(a) for a in person.get("affiliations") or [] if a]
    for ev in events:
        if not ev.get("date_start") or (ev.get("date_end") or ev["date_start"]) < today.isoformat():
            continue
        speakers = " ; ".join(ev.get("speakers") or [])
        if contains_name(speakers, person["name"]):
            out.append(dict(level="confermata", channel="evento", event_id=ev["id"], date=ev["date_start"],
                            title=ev["title"], source_url=ev.get("url"), snippet=f"Relatori: {speakers}",
                            reason="Nome presente nella lista relatori/ospiti dell'evento"))
            continue
        text = ev.get("page_text") or ""
        pos = find_name_positions(text, person["name"]) if text else []
        if pos:
            a, b = pos[0]
            out.append(dict(level="confermata", channel="evento", event_id=ev["id"], date=ev["date_start"],
                            title=ev["title"], source_url=ev.get("url"), snippet=window(text, a, b, 160),
                            reason="Nome citato nella pagina ufficiale dell'evento"))
            continue
        org = set(norm(ev.get("organizer") or "").split())
        online = any(k in norm(f"{ev.get('title')} {ev.get('venue')} {ev.get('city')}") for k in ("webinar", "online"))
        if online or int(ev.get("networking_score") or 0) < 3:
            continue  # l'affiliazione da sola vale solo per eventi in presenza con buon networking
        if org and any(a and (set(a.split()) - GENERIC) & org for a in affs):
            out.append(dict(level="possibile", channel="affiliazione", event_id=ev["id"], date=ev["date_start"],
                            title=ev["title"], source_url=ev.get("url"),
                            snippet=f"Organizzatore: {ev.get('organizer')}",
                            reason="Appartiene all'organizzazione che promuove l'evento"))
    return out


def analyse_text(person, text, today):
    """Cerca vicino al nome una data futura + parole di presenza. Ritorna (livello, data, snippet) o None."""
    positions = find_name_positions(text, person["name"])
    if not positions:
        return None
    best = None
    limit = today + timedelta(days=HORIZON_DAYS)
    for a, b in positions:
        ctx = window(text, a, b, 260)
        kws = presence_keywords(ctx)
        if not kws:
            continue
        future = [d for d, _, _ in extract_dates(ctx, today) if today <= d <= limit]
        if future:
            return ("probabile", min(future).isoformat(), ctx)
        best = best or ("segnale", None, ctx)
    return best


def scan_person(person, events, today=None, fetch_pages=3, search_fn=None, fetch_fn=None):
    today = today or date.today()
    search_fn = search_fn or web.search
    fetch_fn = fetch_fn or web.fetch
    sightings = match_events(person, events, today)
    errors, seen, to_fetch = [], set(), []
    for kind, q in build_queries(person):
        results, errs = search_fn(q, kinds=(kind,))
        errors.extend(errs)
        for r in results:
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            text = f"{r['title']}. {r['snippet']}"
            if not contains_name(text, person["name"]) and channel_of(r["url"], r["provider"]) == "web":
                continue
            res = analyse_text(person, text, today)
            ch = channel_of(r["url"], r["provider"])
            if res and res[0] == "probabile":
                sightings.append(dict(level="probabile", channel=ch, date=res[1], title=r["title"],
                                      source_url=r["url"], snippet=res[2],
                                      reason="Fonte pubblica con nome, data futura e parola di presenza"))
            else:
                to_fetch.append((r, ch, res))
    # approfondimento: apre poche pagine (non social: richiedono login) per cercare la data
    fetched = 0
    for r, ch, res in to_fetch:
        if ch in SOCIAL.values() or fetched >= fetch_pages:
            if res:
                sightings.append(dict(level="segnale", channel=ch, date=None, title=r["title"],
                                      source_url=r["url"], snippet=res[2],
                                      reason="Menzione pubblica senza data: verificare"))
            continue
        try:
            text = html_to_text(fetch_fn(r["url"]))[0]
            fetched += 1
        except Exception as e:
            errors.append(f"fetch {r['url']}: {e}")
            text = ""
        deep = analyse_text(person, text, today) if text else None
        deep = deep or res
        if deep:
            sightings.append(dict(level=deep[0], channel=ch, date=deep[1], title=r["title"],
                                  source_url=r["url"], snippet=deep[2],
                                  reason="Pagina pubblica: nome + data futura + parola di presenza"
                                  if deep[0] == "probabile" else "Menzione pubblica senza data: verificare"))
    return sightings, errors


def link_to_events(sighting, events):
    """Se un avvistamento 'probabile' cade nella data di un evento noto con titolo simile, lo collega."""
    if sighting.get("event_id") or not sighting.get("date"):
        return sighting
    st = set(norm(sighting.get("title", "") + " " + sighting.get("snippet", "")).split())
    for ev in events:
        if ev.get("date_start") == sighting["date"]:
            et = {w for w in norm(ev["title"]).split() if len(w) > 3}
            if et and len(et & st) >= max(1, len(et) // 3):
                sighting["event_id"] = ev["id"]
                sighting["reason"] += f" — coincide con '{ev['title']}'"
                break
    return sighting
