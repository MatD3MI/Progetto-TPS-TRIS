"""Accesso web: fetch con cache e provider di ricerca pubblici (nessun login, nessuno scraping di social).

Provider:
  - Google News RSS (notizie: articoli che annunciano relatori/ospiti)
  - DuckDuckGo HTML (web generico, anche snippet pubblici indicizzati di linkedin/instagram/facebook)
  - Bing RSS (fallback)
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape

from .textutil import html_to_text

UA = os.environ.get("NB_USER_AGENT", "Mozilla/5.0 (compatible; NetworkingBergamoBot/1.0)")
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache")
DELAY = float(os.environ.get("NB_DELAY", "1.5"))
_last = [0.0]


def fetch(url, timeout=20, use_cache=True, max_age=20 * 3600):
    os.makedirs(CACHE_DIR, exist_ok=True)
    key = os.path.join(CACHE_DIR, re.sub(r"[^a-zA-Z0-9]+", "_", url)[:180] + ".cache")
    if use_cache and os.path.exists(key) and time.time() - os.path.getmtime(key) < max_age:
        with open(key, encoding="utf-8", errors="ignore") as f:
            return f.read()
    wait = DELAY - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(3_000_000)
        charset = r.headers.get_content_charset() or "utf-8"
    _last[0] = time.time()
    body = raw.decode(charset, errors="ignore")
    with open(key, "w", encoding="utf-8") as f:
        f.write(body)
    return body


def _result(title, url, snippet, date=None, provider=""):
    return {"title": unescape(title or "").strip(), "url": url, "snippet": unescape(snippet or "").strip(),
            "published": date, "provider": provider}


def parse_rss(xml_text, provider):
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for item in root.iter("item"):
        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        desc = item.findtext("description") or ""
        desc = html_to_text(desc)[0]
        out.append(_result(title, link, desc, item.findtext("pubDate"), provider))
    return out


def google_news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "it", "gl": "IT", "ceid": "IT:it"})
    return parse_rss(fetch(url), "google-news")


def bing_rss(query):
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "format": "rss", "setlang": "it"})
    return parse_rss(fetch(url), "bing")


RE_DDG = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
    re.S)


def parse_ddg(raw):
    out = []
    for href, title, snip in RE_DDG.findall(raw):
        if "uddg=" in href:
            href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0])
        strip = lambda s: re.sub(r"<[^>]+>", "", s)
        out.append(_result(strip(title), href, strip(snip), None, "duckduckgo"))
    return out


def duckduckgo(query):
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "it-it"})
    return parse_ddg(fetch(url))


PROVIDERS = {"news": google_news, "web": duckduckgo, "bing": bing_rss}


_failures = {}
MAX_FAILURES = 3  # dopo 3 errori consecutivi un provider viene saltato per il resto del run


def _call(k, query, results, errors):
    if _failures.get(k, 0) >= MAX_FAILURES:
        errors.append(f"{k}: saltato (provider non raggiungibile)")
        return
    try:
        results.extend(PROVIDERS[k](query))
        _failures[k] = 0
    except Exception as e:  # rete assente, blocco, rate limit: il run continua
        _failures[k] = _failures.get(k, 0) + 1
        errors.append(f"{k}: {e.__class__.__name__}: {e}")


def search(query, kinds=("news", "web")):
    results, errors = [], []
    for k in kinds:
        _call(k, query, results, errors)
    if not results and "web" in kinds and "bing" not in kinds:
        _call("bing", query, results, errors)
    return results, errors


def jsonld_events(ld_blocks):
    """Estrae oggetti schema.org/Event dai blocchi JSON-LD (usato da Eventbrite, molti siti di enti)."""
    out = []

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            t = o.get("@type")
            types = t if isinstance(t, list) else [t]
            if any(isinstance(x, str) and x.endswith("Event") for x in types):
                out.append(o)
            for v in o.values():
                if isinstance(v, (list, dict)):
                    walk(v)

    for b in ld_blocks:
        try:
            walk(json.loads(b.strip()))
        except ValueError:
            continue
    return out
