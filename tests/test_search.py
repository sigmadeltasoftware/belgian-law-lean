import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path

from tools.search import SearchDocument, build_index, search


class LegalSearch(unittest.TestCase):
    def test_date_bounds_filter_exact_keyword_and_semantic_candidates(self):
        target = SearchDocument("pdg-gazette", "2026003073", "2026003073", "", "2026-04-09",
                                "Legislation", "de", "Beirat für Gesundheit", "https://example.test/3073", "")
        earlier = replace(target, identifier="2026002043", numac="2026002043", date="2026-02-26")
        later = replace(target, identifier="2026004501", numac="2026004501", date="2026-05-01")
        undated = replace(target, identifier="2026005410", numac="2026005410", date="")
        bounds = dict(from_date=date(2026, 4, 9), to_date=date(2026, 4, 9))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [earlier, target, later, undated])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual([hit["numac"] for hit in search(db, target.numac, **bounds)], [target.numac])
                self.assertEqual(search(db, earlier.numac, **bounds), [])
                self.assertEqual(search(db, undated.numac, to_date=date(2026, 4, 9)), [])
                self.assertEqual([hit["numac"] for hit in search(db, "Beirat Gesundheit", **bounds)], [target.numac])

                def rank(query, limit, allowed):
                    self.assertEqual(query, "health advisory board")
                    self.assertEqual(allowed, [2])
                    return allowed

                results = search(db, "health advisory board", semantic=rank, keyword=False, **bounds)
                self.assertEqual([hit["numac"] for hit in results], [target.numac])
                with self.assertRaisesRegex(ValueError, "start date must be on or before the end date"):
                    search(db, "Beirat", from_date=date(2026, 5, 1), to_date=date(2026, 4, 9))

    def test_ruling_text_vectors_keep_the_document_identity(self):
        from tools.search_vectors import merge_semantic_ranks, ruling_embedding_rows

        target = SearchDocument("constitutional-court", "122/1998", "", "", "1998-12-03", "Ruling",
                                "fr", "122/1998", "https://example.test/122", "Les parents d'accueil demandent à être entendus.")
        other = replace(target, identifier="123/1998", kind="Legislation")
        empty = replace(target, identifier="124/1998", body="")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, (other, target, empty))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(list(ruling_embedding_rows(db)), [(target.body, 2, 0)])
                chosen = search(db, "foster parents right to be heard", kind="Ruling", language="fr", limit=1,
                                semantic=lambda _, limit, allowed: merge_semantic_ranks([3], [2], limit), keyword=False)
                self.assertEqual([(hit["identifier"], hit["url"], hit["excerpt"]) for hit in chosen],
                                 [(target.identifier, target.url, target.body)])
        # A leading excerpt match should survive weaker agreement elsewhere in both lists.
        titles = [10, 11, 12, 13, 14, 15, 30, 31, 32]
        excerpts = [2, 20, 21, 22, 23, 24, 30, 31, 32]
        self.assertEqual(merge_semantic_ranks(titles, excerpts, 1), [2])

    def test_ruling_passage_returns_text_at_the_matching_offset(self):
        from tools.search_vectors import ruling_embedding_rows

        holding = "De werknemer heeft recht op de vergoeding wegens een discriminerend ontslag."
        target = SearchDocument("court-of-cassation", "C.25.0032.N", "", "", "2025-03-01", "Ruling", "nl",
                                "C.25.0032.N", "https://example.test/decision", "Procédure et antécédents. " * 58 + holding)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [target])
            with closing(sqlite3.connect(path)) as db:
                passages = [row for row in ruling_embedding_rows(db) if holding in row[0]]
                self.assertTrue(passages)
                text, rowid, start = passages[-1]
                self.assertGreater(start, 0)
                self.assertEqual(text, target.body[start:start + len(text)])
                hit, = search(db, "compensation for discriminatory dismissal", keyword=False,
                              semantic=lambda _, limit, allowed: {rowid: start})
                self.assertEqual((hit["identifier"], hit["url"], hit["excerpt"]), (target.identifier, target.url, text))

    def test_ruling_vectors_age_only_when_the_ruling_corpus_changes(self):
        from tools.search import append_index, refresh_metadata, ruling_generation

        ruling = SearchDocument("court-of-cassation", "C.25.0032.N", "", "", "2025-03-01", "Ruling", "nl",
                                "C.25.0032.N", "https://example.test/decision", "Oorspronkelijke samenvatting.")
        law = replace(ruling, identifier="2025000123", kind="Legislation")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [ruling])
            with closing(sqlite3.connect(path)) as db:
                # The existing live index predates the independent ruling generation.
                with db:
                    db.execute("DELETE FROM metadata WHERE name='ruling_generation'")
                original = ruling_generation(db)
                append_index(path, [law, ruling])
                self.assertEqual(ruling_generation(db), original)
                append_index(path, [replace(ruling, identifier="C.25.0033.N")])
                appended = ruling_generation(db)
                self.assertNotEqual(appended, original)
                refresh_metadata(path, ruling.source, [replace(ruling, document_type="Arrest")])
                self.assertEqual(ruling_generation(db), appended)
                refresh_metadata(path, ruling.source, [replace(ruling, body="Gewijzigde samenvatting.")])
                self.assertNotEqual(ruling_generation(db), appended)

    def test_legislation_passages_preserve_the_source_and_offset(self):
        from tools.search_vectors import legislation_embedding_rows

        provision = "L’association doit disposer d’une assurance en responsabilité civile."
        target = SearchDocument("reflex-chrono", "REFLEX92177", "", "", "1975-11-17", "Legislation",
                                "fr", "Éducation permanente", "https://example.test/gazette", "Introduction. " * 100 + provision)
        ruling = replace(target, identifier="ruling", kind="Ruling")
        other = replace(target, source="justel", identifier="duplicate")
        empty = replace(target, identifier="metadata", body="")
        wallex = replace(target, source="wallex", identifier="WALLEX934DED95916A4FF7810E6DA8F9AEE7C0", title="Énergie",
                         url="https://wallex.wallonie.be/contents/acts/6/6682/1.html",
                         body="Introduction. " * 100 + "Le diagnostic thermique est établi par le Guichet de l’Énergie.")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [ruling, target, other, empty, wallex])
            with closing(sqlite3.connect(path)) as db:
                rows = list(legislation_embedding_rows(db))
                self.assertEqual({rowid for _, rowid, _ in rows}, {2, 5})
                for doc, expected_rowid, query in ((target, 2, "civil liability coverage"),
                                                   (wallex, 5, "thermal assessment")):
                    text, rowid, offset = max((row for row in rows if row[1] == expected_rowid), key=lambda row: row[2])
                    self.assertGreater(offset, 0)
                    self.assertEqual(doc.body[offset:], text)
                    hit, = search(db, query, keyword=False, semantic=lambda _, limit, allowed: {rowid: offset})
                    self.assertEqual((hit["identifier"], hit["url"], hit["excerpt"]), (doc.identifier, doc.url, text))

    def test_legislation_vectors_expire_when_indexed_legislation_text_changes(self):
        from tools.search import append_index, legislation_generation, refresh_metadata, ruling_generation

        law = SearchDocument("etaamb", "2025000123", "2025000123", "", "2025-03-01", "Legislation", "fr",
                             "Arrêté ministériel", "https://example.test/gazette", "Texte signé.")
        ruling = replace(law, source="court-of-cassation", identifier="case", kind="Ruling")
        wallex = replace(law, source="wallex", url="https://wallex.wallonie.be/contents/acts/6/6682/1.html")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [law])
            with closing(sqlite3.connect(path)) as db:
                original = legislation_generation(db)
                append_index(path, [ruling, replace(law, identifier="empty", body="")])
                self.assertEqual(legislation_generation(db), original)
                original_ruling = ruling_generation(db)
                append_index(path, [wallex])
                appended = legislation_generation(db)
                self.assertNotEqual(appended, original)
                refresh_metadata(path, law.source, [replace(law, document_type="Arrêté")])
                self.assertEqual(legislation_generation(db), appended)
                refresh_metadata(path, law.source, [replace(law, body="Texte corrigé.")])
                corrected = legislation_generation(db)
                self.assertNotEqual(corrected, appended)
                refresh_metadata(path, wallex.source, [replace(wallex, body="Version corrigée.")])
                self.assertNotEqual(legislation_generation(db), corrected)
                self.assertEqual(ruling_generation(db), original_ruling)

    def test_legislation_semantic_query_uses_the_current_passage_sidecar(self):
        from argparse import Namespace
        from unittest.mock import patch
        from tools.search import legislation_generation, open_index

        target = SearchDocument("etaamb", "2025000123", "2025000123", "", "2025-03-01", "Legislation", "fr",
                                "Arrêté ministériel", "https://example.test/gazette", "Texte signé.")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [target])
            with closing(sqlite3.connect(path)) as db:
                generation = legislation_generation(db)
            args = Namespace(db=path, command="query", query="civil liability coverage", kind="Legislation",
                             source=None, language=None, limit=1, mode="semantic", model_dir=Path(work))
            with patch("tools.search_vectors.semantic_search", return_value=lambda *_: {1: 0}) as rank:
                hit, = open_index(args)
            self.assertEqual(hit["identifier"], target.identifier)
            self.assertEqual(rank.call_args.kwargs["legislation_path"], path.with_suffix(".legislation.npz"))
            self.assertEqual(rank.call_args.kwargs["legislation_generation"], generation)
            self.assertIsNone(rank.call_args.kwargs["ruling_path"])

    def test_reviewed_gazette_notices_supply_semantic_passages(self):
        from argparse import Namespace
        from unittest.mock import patch
        from tools.search import append_index, legislation_generation, open_index
        from tools.search_vectors import legislation_embedding_rows

        target = SearchDocument("reflex-chrono", "REFLEX5048", "", "", "1991-08-28", "Gazette notice", "fr",
                                "Licence d’exploitation",
                                "http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1991/11/09/5048.pdf#page=1",
                                "La licence exige un certificat valable de classification.")
        metadata = replace(target, identifier="REFLEX222", body="")
        secondary = replace(target, identifier="REFLEX333", url="https://example.test/notice")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [metadata, secondary])
            with closing(sqlite3.connect(path)) as db:
                original = legislation_generation(db)
                append_index(path, [target])
                generation = legislation_generation(db)
                self.assertNotEqual(generation, original)
                self.assertEqual(list(legislation_embedding_rows(db)), [(target.body, 3, 0)])
            args = Namespace(db=path, command="query", query="vessel classification certificate", kind=target.kind,
                             source=None, language=None, limit=1, mode="semantic", model_dir=Path(work))
            with patch("tools.search_vectors.semantic_search", return_value=lambda *_: {3: 0}) as rank:
                hit, = open_index(args)
            self.assertEqual((hit["identifier"], hit["kind"], hit["excerpt"]), (target.identifier, target.kind, target.body))
            self.assertEqual(rank.call_args.kwargs["legislation_path"], path.with_suffix(".legislation.npz"))
            self.assertEqual(rank.call_args.kwargs["legislation_generation"], generation)

    def test_codex_refresh_removes_the_disproved_number_and_keeps_title_vectors(self):
        from tools.search import refresh_codex
        from tools.sources.codex import GazetteLink

        document = SearchDocument("codex", "1030122", "2018010095", "", "2018-11-30", "Legislation",
                                  "nl", "Houdende het gebruik van open standaarden",
                                  "https://example.test/1030122", "Provinciebesturen")
        link = GazetteLink(1030122, 2018010095, 2019010095, document.date, document.title)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [document])
            with closing(sqlite3.connect(path)) as db:
                before = db.execute("SELECT title, rowid FROM documents").fetchone()
                generation = db.execute("SELECT * FROM metadata").fetchall()
            self.assertEqual(refresh_codex(path, {link.identifier: link}), {"codex": 1})
            self.assertEqual(refresh_codex(path, {link.identifier: link}), {"codex": 0})
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT title, rowid FROM documents").fetchone(), before)
                self.assertEqual(db.execute("SELECT * FROM metadata").fetchall(), generation)
                self.assertEqual(search(db, "2018010095", source="codex"), [])
                self.assertEqual(search(db, "2019010095", source="codex")[0]["identifier"], "1030122")

    def test_gallilex_uses_only_unique_gazette_matches_and_indexes_topics(self):
        from unittest.mock import patch
        from tools.search_sources import gallilex_documents
        from tools.sources import gallilex

        def metadata(sid, page, title):
            fields = {"Date de Moniteur": "07/01/2025", "Page Moniteur": str(page),
                      "Mots-clés liés": "Pédagogie adaptée", "Nature juridique": "Décret"}
            return (f'<h1 class="node-title"><time datetime="2024-12-12">12 décembre</time>- {title}</h1>'
                    f'Document n° {sid}' + ''.join(f'<div class="col-lg-3 col-md-4 node-data-label">'
                                                  f'{key}</div><div>{value}</div>' for key, value in fields.items()))

        def archive_record(numac, page, title):
            return (numac, f'---\nnumber: {numac}\ndate: 2024-12-12\npublication: 2025-01-07\npage: {page}\n'
                    f'title-fr: "{title}"\nurl: http://www.ejustice.just.fgov.be/cgi/article.pl?numac_search={numac}'
                    '\n---\n')

        titles = ("Décret relatif aux écoles", "Décret relatif aux internats", "Décret relatif aux stages")
        pages = {gallilex.act_url(i): metadata(i, page, title) for i, (page, title) in enumerate(
            ((42, titles[0]), (44, titles[1]), (45, titles[2]), (46, titles[0]), (46, titles[0])), 1)}
        records = [archive_record("2025000001", 42, titles[0]), archive_record("2025000002", 43, titles[1]),
                   archive_record("2025000003", 45, titles[2]), archive_record("2025000004", 45, titles[2]),
                   archive_record("2025000005", 46, titles[0])]
        with patch("tools.search_sources.gallilex.offline_fetcher") as reader, \
                patch("tools.search_sources.gallilex.sitemap_ids", return_value={gallilex.KIND: list(range(1, 6))}), \
                patch("tools.search_sources.iterata.archive_markdown", return_value=iter(records)):
            reader.return_value.get_text.side_effect = pages.__getitem__
            result = list(gallilex_documents(Path("fixture-cache"), Path("fixture-archive")))
        self.assertEqual([doc.numac for doc in result], ["2025000001", "", "", "", ""])
        self.assertEqual(result[0].body, "Pédagogie adaptée")
        self.assertEqual(result[0].document_type, "Décret")

    def test_refresh_gallilex_preserves_vector_rows_and_rejects_a_different_identity(self):
        from tools.search import refresh_gallilex

        old = SearchDocument("gallilex", "42", "", "", "2024-12-12", "Legislation", "fr",
                             "Décret relatif aux écoles", "https://example.test/gallilex/42", "")
        verified = replace(old, numac="2025000001", body="Pédagogie adaptée", document_type="Décret")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [old])
            with closing(sqlite3.connect(path)) as db:
                before = db.execute("SELECT title, rowid FROM documents").fetchall()
                metadata = db.execute("SELECT * FROM metadata").fetchall()
            self.assertEqual(refresh_gallilex(path, [verified]), {"gallilex": 1})
            self.assertEqual(refresh_gallilex(path, [verified]), {"gallilex": 0})
            with self.assertRaisesRegex(ValueError, "identity"):
                refresh_gallilex(path, [replace(verified, body="Texte modifié"), replace(old, title="Wrong title")])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT title, rowid FROM documents").fetchall(), before)
                self.assertEqual(db.execute("SELECT * FROM metadata").fetchall(), metadata)
                self.assertEqual(search(db, "2025000001")[0]["excerpt"], verified.body)
                self.assertEqual(search(db, "pédagogie adaptée")[0]["identifier"], old.identifier)

    def test_exact_publication_prefers_searchable_text(self):
        numac = "2026004596"
        metadata = SearchDocument("refli", numac, numac, "", "2026-06-04", "Legislation", "fr",
                                  "Permis de chasse", "https://example.test/record", "")
        wallex = replace(metadata, source="wallex", url="https://example.test/order",
                         body="Le permis comporte un code-barres bidimensionnel.")
        with tempfile.TemporaryDirectory() as work:
            index = Path(work) / "search.sqlite"
            build_index(index, (metadata, wallex))
            with closing(sqlite3.connect(index)) as db:
                hit, = search(db, numac, limit=1)
                self.assertEqual((hit["match"], hit["url"]), ("exact", wallex.url))
                self.assertEqual(search(db, numac, source="refli")[0]["url"], metadata.url)

    def test_exact_queries_work_with_semantic_mode_during_vector_refresh(self):
        from argparse import Namespace
        from unittest.mock import patch
        from tools.search import open_index

        law = SearchDocument("refli", "2025010001", "2025010001", "", "2025-01-03", "Legislation", "fr",
                             "Ordre du jour", "https://example.test/2025010001", "Texte de l’acte.")
        ruling = replace(law, source="terra-laboris", identifier="case", numac="", dossier="2015/AB/1021",
                         kind="Ruling", title="Décision", body="Texte de la décision.")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "search.sqlite"
            build_index(path, [law, ruling])
            with patch("tools.search_vectors.semantic_search", return_value=lambda *_: []) as vectors:
                for query, doc in ((law.numac, law), ("2015/AB/1.021", ruling)):
                    args = Namespace(db=path, command="query", query=query, kind=None, source=None, language=None,
                                     limit=1, mode="semantic", model_dir=Path(work)/"missing-model")
                    hit, = open_index(args)
                    self.assertEqual((hit["identifier"], hit["excerpt"], hit["match"]), (doc.identifier, doc.body, "exact"))
                vectors.assert_not_called()

    def test_labour_catalog_keeps_dated_citations_and_deduplicates_dockets(self):
        from tools.search_sources import labour_documents

        card = '''<div class="spip_doc_titre"><a href="IMG/pdf/{file}.pdf">{citation}</a></div>
        <div class="spip_doc_descriptif"><p>Le licenciement a suivi un signalement.</p></div>
        <div class="hierarchie decisions"><a href="spip.php?rubrique1693">Licenciement</a></div>'''
        ruling = "C. trav. Mons, 27 juin 2025, R.G. 2024/AM/337"
        grouped = "C. trav. Bruxelles, 7 mars 2018, R.G. 2015/AB/1.021"
        page = '<div id="documents_joints">' + ''.join([
            card.format(file="ruling", citation=ruling),
            card.format(file="duplicate", citation=ruling),
            card.format(file="regulator", citation="Autorité administrative, 27 juin 2025, R.G. 2024/AM/337"),
            card.format(file="other-day", citation=ruling.replace("27 juin", "22 mai")),
            card.format(file="grouped", citation=grouped),
        ])
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path / "topic-1693.html").write_text(page)
            cases = list(labour_documents(path))
            self.assertEqual(len(cases), 3)
            self.assertEqual({doc.date for doc in cases}, {"2025-06-27", "2025-05-22", "2018-03-07"})
            self.assertEqual(cases[0].url, "https://terralaboris.be/IMG/pdf/ruling.pdf")
            self.assertIn("Licenciement", cases[0].title)
            index = path / "labour.sqlite"
            build_index(index, cases)
            with closing(sqlite3.connect(index)) as db:
                hits = search(db, "2024/am/337", source="terra-laboris")
                self.assertEqual([hit["match"] for hit in hits], ["exact", "exact"])
                for query in ("2015/AB/1021", "2015/AB/1.021"):
                    hits = search(db, query, source="terra-laboris")
                    self.assertEqual([(hit["dossier"], hit["match"]) for hit in hits], [("2015/AB/1021", "exact")])
                self.assertEqual(search(db, "2015/AB/1", source="terra-laboris"), [])

    def test_unia_catalog_preserves_links_and_excludes_nonjudicial_listings(self):
        from tools.search_sources import unia_documents

        base = "https://www.unia.be/fr/legislation-et-jurisprudence/jurisprudence/"
        page = """
        <div class="relative cursor-pointer border-b-1 border-black/15 card group">
          <h3 class="mb-1"><a href="{url}tribunal-du-travail-3-fevrier-2024">Tribunal du travail,
            3 février 2024</a></h3>
          <div class="text-editor md:w-2/3"><p>Discrimination fondée sur le handicap.</p></div>
        </div>
        <div class="relative cursor-pointer border-b-1 border-black/15 card group">
          <h3 class="mb-1"><a href="{url}mediation-4-fevrier-2024">Médiation, 4 février 2024</a></h3>
          <div class="text-editor md:w-2/3"><p>Signalement réglé par médiation.</p></div>
        </div>
        """.format(url=base)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path / "fr-001.html").write_text(page)
            documents = list(unia_documents(path))
            self.assertEqual(len(documents), 1)
            self.assertEqual(documents[0].date, "2024-02-03")
            self.assertEqual(documents[0].url, base + "tribunal-du-travail-3-fevrier-2024")
            self.assertIn("handicap", documents[0].title)

    def test_curia_catalog_requires_the_belgian_council_judgment_header(self):
        from tools.search_sources import council_documents

        listing = """
        <li class="curia-itemlist-item">
          <div class="curia-itemlist-item-title"><a href="jcms/p1_100001/en/council-case">
            <h3>Conseil d'Etat de Belgique, n° 243.577 | <time datetime=31/01/2019>31/01/2019</time></h3>
          </a></div>
          <div class="curia-itemlist-item-matter"><ul><li>family reunification</li></ul></div>
          <div class="curia-itemlist-item-doc"><a href="upload/docs/application/pdf/2026-12/243577_anonyme.pdf"
              title="Document in French">FR</a></div>
        </li><!--curia-itemlist-item -->
        """
        judgment = """CONSEIL D'ÉTAT, SECTION DU CONTENTIEUX ADMINISTRATIF.
        XIe CHAMBRE
        ARRÊT
        no 243.577 du 31 janvier 2019

        Le Conseil statue sur un recours en matière de regroupement familial."""
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path / "national-case-law.html").write_text(listing)
            text = path / "243577_anonyme.txt"
            text.write_text(judgment)
            cases = list(council_documents(path))
            self.assertEqual(len(cases), 1)
            case = cases[0]
            self.assertEqual((case.identifier, case.date, case.language), ("243577", "2019-01-31", "fr"))
            self.assertIn("family reunification", case.title)
            self.assertTrue(case.url.endswith("/243577_anonyme.pdf"))
            self.assertIn("regroupement familial", case.body)
            text.write_text(judgment.replace("243.577", "243.578"))
            self.assertEqual(list(council_documents(path)), [])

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

    def test_constitutional_archive_confirms_two_digit_years(self):
        import json
        from tools.search_sources import court_documents

        row = {"nr": "25/89", "judgmentDateISO": "1989-12-19", "pdfLang": "fr", "fileName": "1989-025",
               "filePath": "/public/f/1989/1989-025f.pdf"}
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "court.json"
            path.write_text(json.dumps([row]))
            ruling, = court_documents(path)
            self.assertEqual(ruling.identifier, "25/1989")
            self.assertEqual(ruling.ecli, "ECLI:BE:GHCC:1989:ARR.025")
            row["nr"] = "25/90"
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "unsupported judgment identity"):
                list(court_documents(path))

    def test_court_press_summary_keeps_its_verified_ruling_and_language(self):
        from tools.search_sources import court_press_documents

        release = {
            "nr": "131/2023", "formatedJudmentDate": "12/10/2023", "fileName": "2023-131",
            "filePath": "/public/e/2023/2023-131e-info.pdf", "shortPath": "/press/131/2023.pdf",
            "title": "The Court rules on the use of passenger data",
            "description": "Limits on passenger data retention.",
        }
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "press.json"
            path.write_text(json.dumps([release]))
            document, = court_press_documents(path)
            index = Path(work) / "index.sqlite"
            build_index(index, [document])
            with closing(sqlite3.connect(index)) as connection:
                hit, = search(connection, "ECLI:BE:GHCC:2023:ARR.131", language="en")
                self.assertEqual(hit["url"], "https://en.const-court.be/press/131/2023.pdf")
                self.assertEqual(hit["document_type"], "Constitutional Court press summary")
                self.assertEqual(hit["excerpt"], release["description"])
                self.assertEqual(search(connection, "passenger retention", language="nl"), [])
            path.write_text(json.dumps([dict(release, title=None)]))
            older_release, = court_press_documents(path)
            self.assertIn(release["description"], older_release.title)
            path.write_text(json.dumps([dict(release, filePath="/public/e/2023/2023-132e-info.pdf")]))
            with self.assertRaisesRegex(ValueError, "inconsistent press release link"):
                list(court_press_documents(path))

    def test_partial_keywords_cannot_outweigh_a_strong_translated_match(self):
        translated = SearchDocument("constitutional-court", "1/2025", "", "", "2025-01-15", "Ruling",
                                    "nl", "Verwerking van passagiersgegevens", "https://example.test/a", "")
        distractor = replace(translated, identifier="2/2025", language="fr", title="Mesure de rétention",
                             body="Retention", url="https://example.test/b")
        filler = [replace(translated, identifier=f"{i}/2025", title="Autre décision")
                  for i in range(3, 25)]

        def semantic(query, limit, allowed):
            return [rowid for rowid in (1, *range(3, 25), 2) if rowid in allowed][:limit]

        with tempfile.TemporaryDirectory() as work:
            index = Path(work) / "index.sqlite"
            build_index(index, [translated, distractor, *filler])
            with closing(sqlite3.connect(index)) as connection:
                query = "privacy limits on passenger data retention"
                hybrid = search(connection, query, kind="Ruling", limit=2, semantic=semantic)
                self.assertEqual(hybrid[0]["identifier"], translated.identifier)
                lexical = search(connection, query, kind="Ruling")
                self.assertEqual(lexical[0]["identifier"], distractor.identifier)
                combined = search(connection, "retention", kind="Ruling", limit=2, semantic=semantic)
                self.assertEqual(combined[0]["identifier"], distractor.identifier)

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
