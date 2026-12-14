import unittest
from dataclasses import replace
import csv
from contextlib import closing
import gzip
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from tools.sources import etaamb_catalog


DAY = "2024-03-01"
URL = "https://etaamb.openjustice.be/fr/pub/2024/03/01.html"


def listing(number="2024001232", published="01/03/2024", card_number=None):
    card_number = card_number or number
    return f'''
    <a href="{URL}" class="selected_lang">fr</a>
    <ul class="quickmenu"><li><a href="#arreteroyal">arrêté royal (1)</a></li></ul>
    <div id="day_table">
    <a href="https://etaamb.openjustice.be/fr/arrete-royal_n{number}.html" class="doclink day_list">
      <span class="doclink day_list table" id="d_{card_number}">
        <span class="cell type firstcol">arrêté royal</span>
        <span class="cell date firstcol">31/01/2024</span>
        <span class="cell date firstcol">{published}</span>
        <span class="cell numac firstcol">{card_number}</span>
        <span class="source">service public federal economie</span>
        <span class="cell maintitle">Arrêté royal portant modification de l'article 1<sup>er</sup></span>
      </span>
    </a></div>
    '''


class PublicCatalog(unittest.TestCase):
    def test_day_requires_the_printed_number_publication_date_and_count(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        self.assertEqual((publication.numac, publication.date, publication.published, publication.language),
                         ("2024001232", "2024-01-31", DAY, "fr"))
        self.assertEqual(publication.title, "Arrêté royal portant modification de l'article 1er")
        for bad in (listing(published="02/03/2024"), listing(card_number="2024001233"),
                    listing().replace("arrêté royal (1)", "arrêté royal (2)")):
            with self.assertRaises(ValueError):
                list(etaamb_catalog.day_publications(bad, DAY, "fr"))

    def test_supplements_keep_unknown_dates_and_hold_back_conflicting_dates(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        notice = replace(publication, numac="2024001233", date="", title="Personnel")
        future = replace(publication, numac="2024001234", date="2024-05-01")
        matched = replace(publication, numac="2024001235")
        conflict = replace(publication, numac="2024001236")
        compared = list(etaamb_catalog.compare_publications(
            [publication, notice, future, matched, conflict],
            {matched.numac: {"2024-01-31"}, conflict.numac: {"2024-01-30"}},
        ))
        self.assertEqual([row.status for row in compared],
                         ["new-order", "new-undated", "date-conflict", "present", "date-conflict"])
        self.assertEqual(compared[1].publication.date, "")

    def test_decrees_resolve_only_for_the_german_speaking_scope(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        decree = replace(publication, kind="décret", authority="ministere de la communaute germanophone")
        results = [(row.category, row.status) for row in etaamb_catalog.compare_publications([decree], {})]
        self.assertEqual(results, [("German-speaking Community decree", "new-order")])
        other = replace(decree, authority="ministere de la communaute francaise")
        self.assertEqual(list(etaamb_catalog.compare_publications([other], {})), [])

    def test_expanding_a_snapshot_keeps_earlier_verified_publications(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            catalog, database = root / "day.csv", root / "search.sqlite"
            previous, expanded = root / "previous.csv.gz", root / "expanded.csv.gz"
            with catalog.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(vars(publication)))
                writer.writeheader()
                writer.writerow(vars(publication))
                writer.writerow(dict(vars(publication), numac="2024001233", kind="recrutement", title="",
                                     url=publication.url.replace(publication.numac, "2024001233")))
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE documents (numac TEXT, date TEXT, source TEXT)")
            etaamb_catalog.write_comparison([catalog], database, previous)
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("INSERT INTO documents VALUES (?, ?, 'wallex')", (publication.numac, publication.date))
            etaamb_catalog.write_comparison([catalog], database, expanded, previous=previous)
            self.assertEqual(list(etaamb_catalog.compared_publications(expanded)),
                             [etaamb_catalog.Comparison(publication, "Royal decree", "new-order")])

    def test_lean_supplement_keeps_verified_historical_headings(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            comparison = root / "comparison.csv.gz"
            with gzip.open(comparison, "wt", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=[*vars(publication), "category", "status"])
                writer.writeheader()
                writer.writerow(dict(vars(publication), category="Royal decree", status="new-order"))
            evidence = root / "headings.json"
            evidence.write_text(json.dumps([
                {"identifier": publication.numac, "url": "https://example.test/archived",
                 "sha256": "a" * 64, "historical_articles": ["2"]},
            ]))
            etaamb_catalog.generate_lean(comparison, root, historical_evidence=evidence,
                                        signed_evidence=root / "signed.json")
            text = (root / "BeLaw/Etaamb/D/D00000.lean").read_text()
            self.assertIn('⟨"article", "2", 1, 0, false, [], 0⟩', text)

    def test_signed_copy_has_the_same_editions_and_checksummed_articles(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        html = f'''<meta name="DC.Identifier" content="{publication.numac}">
        <meta property="og:url" content="{publication.url}">
        <script>{{"legislationDate": "{publication.date}", "datePublished": "{publication.published}"}}</script>
        <h1 class="doc_title">{publication.title}</h1>
        <main><div id="document_text"><p>Le Roi arrête :
        <span class="p_article">Article 1er.</span> Le comité est créé.</p>
        <p>Donné à Bruxelles, le 31 janvier 2024.</p></div></main>'''
        raw = html.encode("utf-8")
        evidence = {"identifier": publication.numac, "date": publication.date, "published": publication.published,
                    "url": publication.url, "sha256": hashlib.sha256(raw).hexdigest(), "articles": ["1"]}
        result = etaamb_catalog.verified_signed_copy(publication, evidence, raw)
        self.assertIn("Le comité est créé.", result.body)
        with self.assertRaisesRegex(ValueError, "checksum"):
            etaamb_catalog.verified_signed_copy(publication, evidence, raw + b" ")
        wrong = raw.replace(b"2024-03-01", b"2024-03-05")
        with self.assertRaisesRegex(ValueError, "identity"):
            etaamb_catalog.verified_signed_copy(publication, dict(evidence, sha256=hashlib.sha256(wrong).hexdigest()), wrong)
