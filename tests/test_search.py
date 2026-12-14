import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.search import SearchDocument, build_index, search


class LegalSearch(unittest.TestCase):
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
