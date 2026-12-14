import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from tools.search import SearchDocument, build_index, search


class LegalSearch(unittest.TestCase):
    def test_append_preserves_existing_vector_row_ownership(self):
        from tools.search import append_index

        old = SearchDocument("constitutional-court", "31/2025", "", "", "2025-03-01", "Ruling", "fr",
                             "Original topic", "https://example.test/31", "Original body")
        new = replace(old, identifier="32/2025", title="New topic", body="New body")
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "index.sqlite"
            build_index(output, [old])
            with sqlite3.connect(output) as connection:
                before = dict(connection.execute("SELECT * FROM metadata"))["generation"]
                self.assertEqual(append_index(output, [new, replace(old, title="Wrong owner")]), {old.source: 1})
                current = dict(connection.execute("SELECT * FROM metadata"))
                self.assertNotEqual(current["generation"], before)
                self.assertEqual(current[f"append:{before}"], "1")
                self.assertEqual(connection.execute("SELECT rowid, title FROM documents ORDER BY rowid").fetchall(),
                                 [(1, old.title), (2, new.title)])
                self.assertEqual(search(connection, "32/2025")[0]["excerpt"], new.body)
                self.assertEqual(append_index(output, [new]), {})
                self.assertEqual(dict(connection.execute("SELECT * FROM metadata")), current)

    def test_embeddings_reuse_only_the_verified_append_prefix(self):
        from tools.search_vectors import append_prefix

        with sqlite3.connect(":memory:") as connection:
            connection.execute("CREATE TABLE metadata(name, value)")
            connection.execute("INSERT INTO metadata VALUES ('append:previous', '4')")
            rows = [("one", 1), ("five", 5), ("four", 4)]
            self.assertTrue(append_prefix(connection, "current", "previous", [4, 1], rows))
            self.assertFalse(append_prefix(connection, "current", "unknown", [4, 1], rows))
            self.assertFalse(append_prefix(connection, "current", "previous", [5, 1], rows))

    def test_tradcas_summary_keeps_the_court_identity(self):
        from tools.search_sources import tradcas_documents

        pages = """CoverC.24.0001.F        4 januari 2025        ECLI:BE:CASS:2025:ARR.20250104.1F.1
                                             https://juportal.be/content/ECLI:BE:CASS:2025:ARR.20250104.1F.1
                                                               Pagina 2

De rechter weegt de belangen af.                 Le juge pèse les intérêts.
HUUR - Beroep                                    BAIL - Recours
De verhuurder stelt hoger beroep in.           Le bailleur interjette appel.
C.24.0002.N        17 maart 2025        ECLI:BE:CASS:2025:ARR.20250317.1N.2
De getuige wordt gehoord.                       Le témoin est entendu.
"""
        source = "https://www.cass.be/pdf/Tradcas%202025.pdf"
        rulings = list(tradcas_documents(pages, source, 2025))
        self.assertEqual(len(rulings), 4)
        french = rulings[0]
        self.assertEqual(french.ecli, "ECLI:BE:CASS:2025:ARR.20250104.1F.1")
        self.assertEqual(french.language, "fr")
        self.assertEqual(french.url, source + "#page=2")
        self.assertIn("bailleur", french.body)
        self.assertNotIn("verhuurder", french.body)
        self.assertNotIn("témoin", french.body)
        self.assertNotIn("Pagina", french.body)
        questionable = list(tradcas_documents(pages.replace("ARR.20250104", "ARR.20250105"), source, 2025))
        self.assertEqual({r.ecli for r in questionable}, {"ECLI:BE:CASS:2025:ARR.20250317.1N.2"})

    def test_libercas_summary_uses_its_own_citation(self):
        from tools.search_sources import libercas_documents

        pages = """CoverLibercas 1 - 2025
BAIL
 La recevabilité du recours.
 Le juge contrôle le respect du délai.
 Cass., 4/1/2025                          ECLI:BE:CASS:2025:ARR.20250104.1F.1
      https://juportal.be/content/ECLI:BE:CASS:2025:ARR.20250104.1F.1
                 C.24.0099.F

 L'autre recours a été jugé sur le fond.
 Cass., 17/3/2025   C.24.0002.N             ECLI:BE:CASS:2025:ARR.20250318.1N.2
"""
        source = "https://www.cass.be/pdf/LB%202025%2001%20FR.pdf"
        results = list(libercas_documents(pages, source, "fr"))
        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertIn("respect du délai", result.body)
        self.assertNotIn("autre recours", result.body)
        self.assertEqual(result.identifier, "ECLI:BE:CASS:2025:ARR.20250104.1F.1")
        self.assertNotIn("C.24.0099.F", result.title)
        self.assertEqual(result.url, source + "#page=2")

    def test_competition_catalog_keeps_only_court_metadata(self):
        import json
        import zipfile
        from tools.search_sources import market_court_documents

        ruling = {"category": "Arrêts de la Cour d'appel de Bruxelles", "slug": "2025ar122-company",
                  "decision_date": "2025-03-19", "document_text": "The challenged regulator decision.",
                  "translations": {"fr": {"title": "2025AR122 Company", "case_type": "Concentration"}},
                  "url_fr": "https://www.abc-bma.be/fr/decisions/2025ar122-company"}
        regulator = dict(ruling, category="Concernant les concentrations", slug="regulator-decision")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "decisions.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("bma_abc_decisions.json", json.dumps([ruling, regulator]))
            documents = list(market_court_documents(path))
        self.assertEqual(len(documents), 1)
        document = documents[0]
        self.assertEqual(document.source, "brussels-court-of-appeal")
        self.assertEqual(document.url, ruling["url_fr"])
        self.assertEqual(document.body, "")

    def test_constitutional_archive_confirms_early_serials(self):
        import json
        from tools.search_sources import court_documents

        row = {"nr": "7", "judgmentDateISO": "1985-12-20", "pdfLang": "fr", "fileName": "1985-007",
               "filePath": "/public/f/1985/1985-007f.pdf"}
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "court.json"
            path.write_text(json.dumps([row]))
            ruling, = court_documents(path)
            self.assertEqual(ruling.identifier, "7/1985")
            self.assertEqual(ruling.ecli, "ECLI:BE:GHCC:1985:ARR.007")
            row["filePath"] = "/public/f/1985/1985-008f.pdf"
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "inconsistent court link"):
                list(court_documents(path))

    def test_exact_identity_and_ruling_evidence(self):
        law = SearchDocument(
            "justel", "2022012345", "2022012345", "2022-03-24/23", "2022-03-24",
            "Legislation", "fr", "Loi relative aux données ouvertes",
            "https://example.test/loi", "Article 1. Réutilisation des données publiques.",
        )
        ruling = SearchDocument(
            "refli", "2024012345", "2024012345", "", "2024-01-15",
            "Ruling", "fr", "Arrêt en matière administrative",
            "https://example.test/arret", "La Cour précise le droit à la réutilisation des données publiques.",
        )
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "index.sqlite"
            build_index(output, [law, ruling])
            with sqlite3.connect(output) as connection:
                exact = search(connection, "2022-03-24/23")
                self.assertEqual(["2022012345"], [row["identifier"] for row in exact])
                self.assertEqual(law.url, exact[0]["url"])
                matches = search(connection, "réutilisation des données", kind="Ruling")
                self.assertEqual(["2024012345"], [row["identifier"] for row in matches])
                self.assertIn("réutilisation", matches[0]["excerpt"])
                self.assertEqual(ruling.url, matches[0]["url"])

    def test_semantic_results_obey_the_same_filters(self):
        def publication(identifier, kind, title):
            return SearchDocument("refli", identifier, identifier, "", "2025-01-15",
                                  kind, "fr", title, f"https://example.test/{identifier}", "")

        law = publication("2025010001", "Legislation", "Règles de protection des données")
        ruling = publication("2025010002", "Ruling", "Arrêt en matière de vie privée")
        lexical_ruling = publication("2025010003", "Ruling", "Employment dispute")

        def semantic(query, limit, allowed):
            self.assertEqual("employment", query)
            self.assertIsNotNone(allowed)
            return [rowid for rowid in [1, 2] if rowid in allowed][:limit]

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "index.sqlite"
            build_index(output, [law, ruling, lexical_ruling])
            with sqlite3.connect(output) as connection:
                hits = search(connection, "employment", kind="Ruling", semantic=semantic)
                self.assertEqual({("2025010002", "semantic"), ("2025010003", "keyword")},
                                 {(row["identifier"], row["match"]) for row in hits})
