import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["NB_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")

from app import db  # noqa: E402
from scrapers import controller, events, tracker, web  # noqa: E402
from scrapers.textutil import contains_name, extract_dates, html_to_text  # noqa: E402

TODAY = date(2026, 11, 30)


class TestText(unittest.TestCase):
    def test_dates(self):
        ds = [d for d, _, _ in extract_dates("giovedì 12 febbraio, poi il 3/03/2027 e 2027-04-05", TODAY)]
        self.assertEqual(ds, [date(2027, 2, 12), date(2027, 3, 3), date(2027, 4, 5)])

    def test_date_without_year_past_rolls_forward(self):
        self.assertEqual(extract_dates("il 10 novembre", TODAY)[0][0], date(2027, 11, 10))

    def test_name_match(self):
        self.assertTrue(contains_name("Interviene ROSSI Mario, CEO", "Mario Rossi"))
        self.assertTrue(contains_name("Niccolò Bianchi", "niccolo bianchi"))
        self.assertFalse(contains_name("Mario Rossini", "Mario Rossi"))


class FakeWeb:
    def __init__(self, results, pages=None):
        self.results, self.pages = results, pages or {}

    def search(self, q, kinds=("news",)):
        return [r for r in self.results if r["provider"] in {"news": "google-news", "web": "duckduckgo"}[kinds[0]]], []

    def fetch(self, url):
        return self.pages.get(url, "")


class TestTracker(unittest.TestCase):
    person = {"id": "p1", "name": "Mario Rossi", "company": "Rossi Cucine", "affiliations": ["Confindustria Bergamo"]}
    evs = [
        {"id": "e1", "title": "Assemblea Generale", "date_start": "2027-01-20", "speakers": [], "networking_score": 4, "organizer":
         "Confindustria Bergamo", "page_text": "", "url": "https://x/e1"},
        {"id": "e2", "title": "Design Talk", "date_start": "2027-02-02", "speakers": ["Mario Rossi"], "url": "https://x/e2"},
        {"id": "e3", "title": "Evento passato", "date_start": "2026-01-01", "speakers": ["Mario Rossi"], "url": "https://x/e3"},
    ]

    def test_event_matching(self):
        out = tracker.match_events(self.person, self.evs, TODAY)
        levels = {s["event_id"]: s["level"] for s in out}
        self.assertEqual(levels, {"e1": "possibile", "e2": "confermata"})

    def test_news_with_future_date_is_probable(self):
        fw = FakeWeb([{"title": "A Bergamo il convegno sull'arredo", "url": "https://news/1", "provider": "google-news",
                       "snippet": "Il 15 marzo interviene Mario Rossi, titolare di Rossi Cucine", "published": None}])
        s, _ = tracker.scan_person(self.person, [], TODAY, search_fn=fw.search, fetch_fn=fw.fetch)
        self.assertTrue(any(x["level"] == "probabile" and x["date"] == "2027-03-15" for x in s))

    def test_deep_fetch_finds_date(self):
        fw = FakeWeb([{"title": "Mario Rossi ospite al talk", "url": "https://news/2", "provider": "google-news",
                       "snippet": "", "published": None}],
                     {"https://news/2": "<p>Talk a Seriate. Ospite Mario Rossi il prossimo 8 gennaio 2027.</p>"})
        s, _ = tracker.scan_person(self.person, [], TODAY, search_fn=fw.search, fetch_fn=fw.fetch)
        self.assertTrue(any(x["level"] == "probabile" and x["date"] == "2027-01-08" for x in s))


class TestScrapers(unittest.TestCase):
    def test_jsonld(self):
        raw = """<html><script type="application/ld+json">{"@context":"https://schema.org","@type":"BusinessEvent",
        "name":"Aperitivo imprenditori","startDate":"2027-01-15T18:30","location":{"@type":"Place","name":"Kilometro Rosso",
        "address":{"addressLocality":"Stezzano","addressRegion":"BG"}},"performer":[{"name":"Anna Verdi"}]}</script></html>"""
        got = events.scrape_source({"name": "test", "url": "https://x"}, TODAY, fetch_fn=lambda u: raw)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0]["in_provincia"])
        self.assertEqual(got[0]["speakers"], ["Anna Verdi"])
        self.assertEqual(got[0]["time"], "18:30")

    def test_ddg_parser(self):
        raw = ('<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.it%2Fa">Titolo <b>X</b></a>'
               '<a class="result__snippet" href="#">Snippet <b>Y</b></a>')
        r = web.parse_ddg(raw)
        self.assertEqual(r[0]["url"], "https://example.it/a")
        self.assertEqual(r[0]["title"], "Titolo X")

    def test_rss(self):
        x = "<rss><channel><item><title>T</title><link>https://n/1</link><description>&lt;b&gt;D&lt;/b&gt;</description></item></channel></rss>"
        self.assertEqual(web.parse_rss(x, "google-news")[0]["snippet"], "D")


class TestController(unittest.TestCase):
    def test_rules(self):
        evs = [{"title": "X", "date_start": "2025-01-01", "city": "Bergamo", "organizer": "o", "url": "https://a.it", "category": "networking", "networking_score": 3, "why": "w"},
               {"title": "Y", "date_start": "2027-01-01", "city": "Bergamo", "organizer": "o", "url": "https://a.it", "category": "networking", "networking_score": 3, "why": "w"}]
        ppl = [{"name": "Mario", "role": "CEO", "company": "A", "source_urls": []},
               {"name": "Anna Verdi", "role": "CEO", "company": "B", "source_urls": ["https://b"], "confidence": "alta",
                "sector": "arredamento", "ai_fit": "x", "notes": "cell 333 1234567"}]
        r = controller.run(evs, ppl, TODAY)
        self.assertTrue(r["events"][0]["errors"])
        self.assertFalse(r["events"][1]["errors"])
        self.assertTrue(r["people"][0]["errors"])
        self.assertIn("contiene un numero di cellulare: dato personale da rimuovere", r["people"][1]["errors"])


class TestDB(unittest.TestCase):
    def test_roundtrip(self):
        con = db.connect()
        pid = db.upsert_person(con, {"name": "Anna Verdi", "company": "B", "tracked": 1, "keywords": ["k"]})
        self.assertTrue(db.add_sighting(con, {"person_id": pid, "date": "2027-01-01", "level": "probabile", "source_url": "u"}))
        self.assertFalse(db.add_sighting(con, {"person_id": pid, "date": "2027-01-01", "level": "probabile", "source_url": "u"}))
        p = db.row_to_dict(con.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone())
        self.assertEqual(p["keywords"], ["k"])


if __name__ == "__main__":
    unittest.main()
