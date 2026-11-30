"""Controller deterministico: valida i dati prodotti dal Researcher prima che entrino nel database.

Ogni record riceve errori (bloccanti: il record NON viene importato) e avvisi (importato ma segnalato).
Il controller "LLM" (.claude/agents/controller.md) usa questo report come primo filtro e poi
verifica a campione le fonti online.
"""
import re
from collections import Counter
from datetime import date

from .events import in_bergamo
from .textutil import norm

EVENT_CATEGORIES = {"networking", "convegno", "fiera", "formazione", "associazione", "premiazione",
                    "settore-arredo", "settore-estetica", "startup-innovazione", "culturale-business",
                    "club-service"}
PEOPLE_SECTORS = {"arredamento", "interior-design", "retail-arredo", "ristrutturazioni", "estetica", "hub-associativo"}
RE_URL = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.I)
RE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_PHONE = re.compile(r"(\+39)?\s?3\d{2}[\s.]?\d{3}[\s.]?\d{3,4}")
RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def _valid_date(s):
    if not s or not RE_ISO.match(s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def check_event(ev, today):
    err, warn = [], []
    for f in ("title", "date_start", "city", "organizer", "url", "category"):
        if not ev.get(f):
            err.append(f"campo mancante: {f}")
    d = _valid_date(ev.get("date_start"))
    if ev.get("date_start") and not d:
        err.append(f"date_start non valida: {ev.get('date_start')}")
    de = _valid_date(ev.get("date_end")) if ev.get("date_end") else None
    if d and d < today and not (de and de >= today):
        err.append(f"evento passato ({d})")
    if ev.get("date_end") and not de:
        warn.append("date_end non valida")
    if d and de and de < d:
        err.append("date_end precedente a date_start")
    if ev.get("url") and not RE_URL.match(ev["url"]):
        err.append("url non valida")
    if ev.get("category") and ev["category"] not in EVENT_CATEGORIES:
        warn.append(f"categoria fuori elenco: {ev['category']}")
    sc = ev.get("networking_score")
    if not isinstance(sc, int) or not 1 <= sc <= 5:
        warn.append("networking_score assente o fuori 1-5")
    if ev.get("date_confidence") == "stimata" and not ev.get("notes"):
        err.append("data stimata senza spiegazione in notes")
    if ev.get("in_provincia", True) and not in_bergamo(f"{ev.get('city','')} {ev.get('venue','')}"):
        warn.append(f"in_provincia=true ma il luogo '{ev.get('city')}' non è riconosciuto come bergamasco")
    if not ev.get("why"):
        warn.append("manca 'why' (motivo di utilità)")
    return err, warn


def check_person(p):
    err, warn = [], []
    for f in ("name", "role", "company"):
        if not p.get(f):
            err.append(f"campo mancante: {f}")
    if p.get("name") and len(p["name"].split()) < 2:
        err.append("nome incompleto (serve nome e cognome)")
    srcs = p.get("source_urls") or []
    if not srcs:
        err.append("nessuna fonte: record non verificabile")
    bad = [s for s in srcs if not RE_URL.match(s or "")]
    if bad:
        err.append(f"fonti non valide: {bad}")
    if p.get("confidence") not in ("alta", "media"):
        warn.append("confidence assente")
    if p.get("sector") and p["sector"] not in PEOPLE_SECTORS:
        warn.append(f"settore fuori elenco: {p['sector']}")
    if p.get("linkedin_url") and "linkedin.com" not in p["linkedin_url"]:
        err.append("linkedin_url non è un link LinkedIn")
    blob = " ".join(str(v) for k, v in p.items() if k not in ("source_urls", "company_website", "linkedin_url"))
    if RE_PHONE.search(blob):
        err.append("contiene un numero di cellulare: dato personale da rimuovere")
    if RE_EMAIL.search(blob):
        warn.append("contiene un indirizzo email: verificare che sia aziendale e pubblico")
    if p.get("source_year") and isinstance(p["source_year"], int) and p["source_year"] < date.today().year - 3:
        if p.get("confidence") == "alta":
            warn.append("fonte vecchia ma confidence alta")
    ev = p.get("evidence")
    if ev and p.get("name"):
        surname = norm(p["name"]).split()[-1]
        if surname not in norm(ev):
            warn.append("l'evidence non contiene il cognome: legame nome-ruolo non dimostrato")
    if not p.get("ai_fit"):
        warn.append("manca ai_fit")
    return err, warn


def run(events, people, today=None):
    today = today or date.today()
    report = {"events": [], "people": [], "summary": {}}
    dup_e = Counter((norm(e.get("title")), e.get("date_start")) for e in events)
    for i, ev in enumerate(events):
        err, warn = check_event(ev, today)
        if dup_e[(norm(ev.get("title")), ev.get("date_start"))] > 1:
            warn.append("duplicato (stesso titolo e data)")
        report["events"].append({"index": i, "title": ev.get("title"), "errors": err, "warnings": warn})
    dup_p = Counter(norm(p.get("name")) for p in people)
    for i, p in enumerate(people):
        err, warn = check_person(p)
        if dup_p[norm(p.get("name"))] > 1:
            warn.append("possibile duplicato (stesso nome)")
        report["people"].append({"index": i, "name": p.get("name"), "company": p.get("company"),
                                 "errors": err, "warnings": warn})
    for k in ("events", "people"):
        rows = report[k]
        report["summary"][k] = {
            "totale": len(rows),
            "ok": sum(1 for r in rows if not r["errors"] and not r["warnings"]),
            "con_avvisi": sum(1 for r in rows if not r["errors"] and r["warnings"]),
            "scartati": sum(1 for r in rows if r["errors"]),
        }
    people_bg = [p for p, r in zip(people, report["people"]) if not r["errors"] and p.get("in_provincia_bg", True)]
    def unverified(p):
        return p.get("verification") == "non-verificato" or "non verificato" in norm(p.get("notes"))
    target = [p for p in people_bg if p.get("sector") != "hub-associativo"]
    target_ver = [p for p in target if not unverified(p)]
    report["summary"]["people_bg_validi"] = len(people_bg)
    report["summary"]["imprenditori_settore"] = len(target)
    report["summary"]["imprenditori_settore_verificati"] = len(target_ver)
    report["summary"]["hub_associativi"] = len(people_bg) - len(target)
    report["summary"]["target_100_raggiunto"] = len(target_ver) >= 100
    return report
