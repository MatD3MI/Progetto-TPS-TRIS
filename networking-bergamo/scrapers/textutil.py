"""Utility testuali: estrazione date in italiano, normalizzazione nomi, parsing HTML leggero."""
import html
import re
import unicodedata
from datetime import date
from html.parser import HTMLParser

MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
    "gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7, "ago": 8,
    "set": 9, "sett": 9, "ott": 10, "nov": 11, "dic": 12,
}

_MESE_RE = "|".join(sorted(MESI, key=len, reverse=True))
RE_DATA_TESTO = re.compile(
    r"\b(\d{1,2})(?:°|º)?\s+(" + _MESE_RE + r")\.?(?:\s+(\d{4}))?\b", re.IGNORECASE)
RE_DATA_NUM = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b")
RE_DATA_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")

# Parole che indicano presenza fisica a un evento
PRESENZA_KW = [
    "relatore", "relatori", "relatrice", "interviene", "interverrà", "interverranno", "intervento di",
    "ospite", "ospiti", "speaker", "keynote", "tavola rotonda", "panel", "moderato da", "modera",
    "parteciperà", "partecipa", "presenterà", "presenta", "saluti di", "saluto di", "premiazione",
    "premiato", "convegno", "assemblea", "incontro", "evento", "workshop", "talk", "inaugurazione",
    "sarà presente", "saranno presenti", "presentazione", "fiera", "stand",
]


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s):
    s = strip_accents((s or "").lower())
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def name_variants(name):
    """'Mario Rossi' -> {'mario rossi','rossi mario'}; gestisce cognomi composti."""
    n = norm(name)
    parts = n.split()
    out = {n}
    if len(parts) >= 2:
        out.add(" ".join(parts[1:] + parts[:1]))
        out.add(" ".join(parts[-1:] + parts[:-1]))
    return {v for v in out if v}


def contains_name(text, name):
    t = " " + norm(text) + " "
    return any(" " + v + " " in t for v in name_variants(name))


def _mk(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def extract_dates(text, today=None):
    """Restituisce [(date, start, end)] trovate nel testo. Anno mancante -> prossima occorrenza futura."""
    today = today or date.today()
    found = []
    for m in RE_DATA_ISO.finditer(text):
        d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            found.append((d, m.start(), m.end()))
    for m in RE_DATA_TESTO.finditer(text):
        g, mese, anno = int(m.group(1)), MESI[m.group(2).lower()], m.group(3)
        if anno:
            d = _mk(int(anno), mese, g)
        else:
            d = _mk(today.year, mese, g)
            if d and d < today:
                d = _mk(today.year + 1, mese, g)
        if d:
            found.append((d, m.start(), m.end()))
    for m in RE_DATA_NUM.finditer(text):
        g, mese, anno = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if anno < 100:
            anno += 2000
        d = _mk(anno, mese, g)
        if d:
            found.append((d, m.start(), m.end()))
    found.sort(key=lambda x: x[1])
    return found


def presence_keywords(text):
    t = norm(text)
    return [k for k in PRESENZA_KW if norm(k) in t]


def window(text, center_start, center_end, radius=220):
    a = max(0, center_start - radius)
    b = min(len(text), center_end + radius)
    return text[a:b]


def find_name_positions(text, name):
    tl = strip_accents(text.lower())
    pos = []
    for v in name_variants(name):
        pattern = r"\b" + r"\W+".join(re.escape(p) for p in v.split()) + r"\b"
        for m in re.finditer(pattern, tl):
            pos.append((m.start(), m.end()))
    return sorted(set(pos))


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__()
        self.parts, self._skip, self.ld_json, self._in_ld = [], 0, [], False
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld = True
            self.ld_json.append("")
            return
        if tag in self.SKIP:
            self._skip += 1
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self._in_ld and tag == "script":
            self._in_ld = False
            return
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_ld:
            self.ld_json[-1] += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(raw):
    p = _TextExtractor()
    try:
        p.feed(raw)
    except Exception:
        pass
    text = html.unescape("".join(p.parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip(), p.ld_json, p.links
