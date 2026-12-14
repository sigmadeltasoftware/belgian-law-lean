import json
from pathlib import Path
import tempfile
import unittest

from tools import search_sources
from tools.sources import refli


class Gazette(unittest.TestCase):
    def test_signed_german_article_summaries_keep_the_published_headings(self):
        order = {
            "identifier": "2026003316", "date": "2025-10-09", "published": "2026-05-13",
            "gazette_page": 26895, "kind": "German-speaking Community government order",
            "title": "Erlass über die Geschäftsordnung der Kinderbetreuung",
            "source": "https://pdg.be/PortalData/34/Resources/dokumente/aadi/AADI21-26.pdf#page=16",
            "printed_number": "2026/003316", "articles": ["1", "2"], "supplement": True,
            "article_summaries": ["Die Geschäftsordnung wird genehmigt.", "Der Erlass wirkt ab Juli 2025."],
        }
        with tempfile.TemporaryDirectory() as work:
            manifest = Path(work) / "pdg-gazette.json"
            manifest.write_text(json.dumps([order]), encoding="utf-8")
            document, = search_sources.pdg_gazette_documents(manifest)
            self.assertEqual(document.body, "Artikel 1. Die Geschäftsordnung wird genehmigt.\n"
                             "Artikel 2. Der Erlass wirkt ab Juli 2025.")
            self.assertEqual(document.document_type, f'{order["kind"]} (article summary)')
            for summaries in ([], ["Nur ein Artikel."], ["Unvollständig.", " "]):
                manifest.write_text(json.dumps([dict(order, article_summaries=summaries)]), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(search_sources.pdg_gazette_documents(manifest))

    def test_german_publication_number_binds_the_search_and_lean_record(self):
        data = {
            "identifier": "2026007101", "date": "2026-09-10", "published": "2026-10-09",
            "gazette_page": 54355, "kind": "German-speaking Community government order",
            "title": "Erlass der Regierung zur Bestellung der Mitglieder der Hausunterrichtskommission",
            "source": "https://pdg.be/PortalData/34/Resources/dokumente/aadi/AADI42-26.pdf#page=12",
            "printed_number": "2026/007101", "articles": ["1", "2"], "supplement": True,
        }
        with tempfile.TemporaryDirectory() as work:
            manifest = Path(work) / "pdg-gazette.json"
            manifest.write_text(json.dumps([data]), encoding="utf-8")
            record, = search_sources.pdg_gazette_documents(manifest)
            self.assertEqual((record.source, record.language, record.numac, record.url),
                             ("pdg-gazette", "de", data["identifier"], data["source"]))
            lean, = refli.pdg_supplements(manifest, set())
            self.assertEqual((lean.entry.identifier, lean.entry.articles), (record.numac, ("1", "2")))
            self.assertEqual(list(refli.pdg_supplements(manifest, {lean.entry.sid})), [])

            for invalid in (dict(data, printed_number="2026/007102"),
                            dict(data, source="https://example.com/AADI42-26.pdf#page=12")):
                manifest.write_text(json.dumps([invalid]), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(search_sources.pdg_gazette_documents(manifest))

            original_url = "https://www.ejustice.just.fgov.be/mopdf/2026/10/09_2.pdf#page=17"
            manifest.write_text(json.dumps([dict(data, gazette_source=original_url)]), encoding="utf-8")
            signed, = search_sources.pdg_gazette_documents(manifest)
            self.assertEqual((signed.numac, signed.url), (data["identifier"], original_url))
            wrong_day = original_url.replace("/10/09_", "/10/12_")
            manifest.write_text(json.dumps([dict(data, gazette_source=wrong_day)]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(search_sources.pdg_gazette_documents(manifest))

            translated = dict(data, supplement=False, articles=[])
            translated.pop("printed_number")
            translated["mirror_url"] = ("https://www.ejustice.just.fgov.be/cgi/article.pl?language=fr"
                                        "&sum_date=2026-10-09&numac_search=2026007101")
            manifest.write_text(json.dumps([translated]), encoding="utf-8")
            self.assertEqual(len(list(search_sources.pdg_gazette_documents(manifest))), 1)
            self.assertEqual(list(refli.pdg_supplements(manifest, set())), [])
            translated["mirror_url"] = translated["mirror_url"].replace("2026-10-09", "2026-10-12")
            manifest.write_text(json.dumps([translated]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(search_sources.pdg_gazette_documents(manifest))
