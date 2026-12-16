import unittest

from tools.records import ArtRelation, Document, Node, Snapshot
from tools.sources import legalize, refli


class Coverage(unittest.TestCase):
    def test_journal_links_confirm_the_printed_edition(self):
        from tools.sources.refli_journal import day_records

        day = "2026-12-14"
        url = ("https://www.ejustice.just.fgov.be/cgi/article.pl?language=fr&amp;lg_txt=f"
               f"&amp;sum_date={day}&amp;numac_search=2026009066")
        card = ('<div class="mb-entry"><div class="mb-num"><p>1.</p></div><div class="mb-grow">'
                '<p>29 novembre 2026. - Arrêté royal sur les cadres linguistiques</p>'
                '<div class="mb-second-line mb-second-line--dense"><p>'
                '<small>Page 68724 · Service public fédéral</small></p>'
                f'<a href="{url}">Moniteur</a></div>')
        page = '<h1>Moniteur belge du 14 décembre 2026</h1>' + card
        record, = day_records(page, day)
        self.assertEqual((record["identifier"], record["date"], record["gazette_page"], record["kind"]),
                         ("2026009066", "2026-11-29", 68724, "Royal decree"))
        bad = page.replace("sum_date=2026-12-14", "sum_date=2026-12-13")
        with self.assertRaisesRegex(ValueError, "publication link"):
            day_records(bad, day)
        second = '<h4 id="section-2">Édition\u00a02 · Avis officiels</h4>' + card.replace("2026009066", "2026009067")
        self.assertEqual([r["gazette_issue"] for r in day_records(page + second, day)], [1, 2])
        unlabelled = card.replace("2026009066", "2026009068")
        continuation = second.replace("<p>1.</p>", "<p>2.</p>")
        try:
            records = day_records(page + unlabelled + continuation, day)
        except ValueError as error:
            self.fail(f"The following section identifies the unlabelled edition: {error}")
        self.assertEqual([r["gazette_issue"] for r in records], [1, 2, 2])

    def test_journal_supplement_preserves_the_publication_day(self):
        import json
        from pathlib import Path
        import tempfile

        record = {
            "identifier": "2026009066", "date": "2026-11-29", "title": "Arrêté royal sur les cadres linguistiques",
            "kind": "Royal decree", "authority": "Autorité fédérale", "articles": [], "gazette_date": "2026-12-14",
            "gazette_issue": 1, "gazette_page": 68724, "catalog_sha256": "a" * 64,
            "catalog_source": "https://refli.be/fr/lex/journal/2026/12/14",
            "url": "https://www.ejustice.just.fgov.be/cgi/article.pl?sum_date=2026-12-14&numac_search=2026009066",
        }
        with tempfile.TemporaryDirectory() as work:
            manifest = Path(work) / "official.json"
            manifest.write_text(json.dumps([record]))
            published, = refli.read_official_publications(manifest)
            self.assertEqual((published.entry.identifier, published.entry.date, published.url),
                             (record["identifier"], record["date"], record["url"]))
            record["catalog_source"] = record["catalog_source"].replace("/14", "/13")
            manifest.write_text(json.dumps([record]))
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(refli.read_official_publications(manifest))

    def test_primary_article_keeps_its_identity_when_verified_historical(self):
        from tools.generate import classify

        entry = refli.Entry("1962043050", "1962-04-30", "Law", "", articles=("15", "71", "71bis"))
        primary = entry.document()
        cited = legalize.dossier_code("1962-04-30/01")
        relation = ArtRelation(1, primary.sid, 0, 1, "AR", cited, 0, 0, "71")
        base = Snapshot("justel", "2026-12-14", (primary.sid, cited), (primary,), (), (relation,), 1)
        reviewed = {entry.identifier: refli.ArticleEvidence(historical_articles=("71",))}
        result = refli.attach_evidence(base, (), {(cited, "AR"): primary.sid}, article_evidence=reviewed)
        self.assertEqual([(n.sid, n.label, n.live) for n in result.documents[0].nodes],
                         [(1, "15", True), (2, "71", False), (3, "71bis", True)])
        self.assertEqual((result.art_rels[0].target, result.art_rels[0].art), (primary.sid, 2))
        self.assertEqual(classify(result)["art_not_live"], list(result.art_rels))

    def test_notice_locator_resolves_without_an_article_version(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.generate import classify, write_lean

        entry = refli.Entry("2021020019", "2020-12-24", "Gazette notice", "", "2020-12-24/13")
        target = legalize.dossier_code(entry.dossier)
        base = Snapshot("justel", "2026-12-14", (target,), (), (),
                        (ArtRelation(1, 2000000001, 0, 1, "DIVERS", target, 0, 0, "M"),), 1)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "evidence.json"
            manifest.write_text(json.dumps([{"identifier": entry.identifier,
                "url": "https://example.test/notice", "sha256": "a" * 64,
                "notices": ["indexation"], "aliases": {"M": "indexation"}}]))
            snap = refli.attach_evidence(base, (entry,), article_evidence=refli.read_article_evidence(manifest))
            self.assertEqual([(n.kind, n.label) for n in snap.documents[0].nodes], [("notice", "indexation")])
            self.assertEqual((snap.art_rels[0].nr, snap.art_rels[0].art), ("indexation", 1))
            for name in ("art_faults", "art_not_live", "art_old_ver"):
                self.assertEqual(classify(snap)[name], [])
            write_lean(snap, root)
            generated = (root / "BeLaw/Justel/C/C00000.lean").read_text()
            self.assertIn('D.d2021020019, 1, 0, "indexation", 1⟩', generated)

    def test_verified_locators_preserve_the_label_and_kind_of_their_publication(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.generate import classify, write_lean

        entries = (
            refli.Entry("2024000042", "2024-01-05", "Law", "", "2024-01-05/03", ("2",)),
            refli.Entry("2024000043", "2024-01-05", "Law", "", "2024-01-05/04", ("unique",)),
            refli.Entry("2024000044", "2024-01-05", "Gazette publication", "", "2024-01-05/05"),
        )
        rows = [
            {"identifier": "2024000042", "articles": ["unique"], "aliases": {"1": "unique"},
             "historical_articles": ["2", "3"]},
            {"identifier": "2024000044", "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
        ]
        for row in rows:
            row.update(url="https://example.test/verified", sha256="a" * 64)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "evidence.json"
            path.write_text(json.dumps(rows))
            evidence = refli.read_article_evidence(path)
            rows[1]["aliases"]["M"] = "absent"
            path.write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError, "invalid article evidence"):
                refli.read_article_evidence(path)

        docket, other, decision = (legalize.dossier_code(e.dossier) for e in entries)
        relations = tuple(ArtRelation(i, 1, 0, 1, kind, target, 0, 0, label)
                          for i, (kind, target, label) in enumerate(
                              (("L", docket, "1"), ("L", docket, "2"), ("L", docket, "3"),
                               ("L", other, "1"), ("ACC", decision, "M")), 1))
        base = Snapshot("justel", "2026-12-14", (docket, other, decision), (), (), relations, 5)
        result = refli.attach_evidence(base, entries, article_evidence=evidence)
        self.assertEqual([(r.nr, bool(r.art)) for r in result.art_rels],
                         [("unique", True), ("2", True), ("3", True), ("1", False), ("dispositif", True)])
        kinds = {doc.sid: [n.kind for n in doc.nodes] for doc in result.documents}
        self.assertEqual(kinds[2024000044], ["disposition"])
        faults = classify(result)
        self.assertEqual([r.rid for r in faults["art_faults"]], [4])
        self.assertEqual([r.rid for r in faults["art_not_live"]], [3])
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_lean(result, root)
            generated = (root / "BeLaw/Justel/C/C00000.lean").read_text()
            self.assertIn('D.d2024000044, 1, 0, "dispositif", 1⟩', generated)

    def test_reviewed_article_label_applies_only_to_the_cited_host(self):
        import json
        from pathlib import Path
        import tempfile

        entry = refli.Entry("2024000042", "2024-01-05", "Law", "", "2024-01-05/03", ("21",))
        target = legalize.dossier_code(entry.dossier)
        other = legalize.dossier_code("2024-01-05/04")
        correction = {"host": "2000000001", "dossier": entry.dossier, "kind": "L", "cited": "21", "article": "29"}
        record = {"identifier": entry.identifier, "articles": ["21", "29"],
                  "url": "https://example.test/verified", "sha256": "a" * 64, "citation_aliases": [correction]}
        relations = tuple(ArtRelation(i, host, 0, 1, kind, dossier, 0, 0, "21") for i, (host, kind, dossier) in
                          enumerate(((2000000001, "L", target), (2000000002, "L", target),
                                     (2000000001, "ORD", target), (2000000001, "L", other)), 1))
        base = Snapshot("justel", "2026-12-14", (target, other), (), (), relations, 4)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "evidence.json"
            path.write_text(json.dumps([record]), encoding="utf-8")
            evidence = refli.read_article_evidence(path)
            result = refli.attach_evidence(base, (entry,), {(other, "L"): entry.sid}, article_evidence=evidence)
            self.assertEqual([(r.nr, r.art) for r in result.art_rels], [("29", 2), ("21", 1), ("21", 1), ("21", 1)])
            original = Node(7, "article", "21", 0, True, (), 0)
            primary = Document("justel", entry.sid, entry.sid, "L", "Law", entry.date, True, True, True, (original,))
            primary_base = Snapshot("justel", base.date, base.index, (primary,), (), relations[:2], 2)
            result = refli.attach_evidence(primary_base, (entry,), {(target, "L"): entry.sid}, article_evidence=evidence)
            self.assertEqual([(r.nr, r.art) for r in result.art_rels], [("29", 8), ("21", 7)])
            self.assertEqual(result.documents[0].nodes, (original, Node(8, "article", "29", 0, True, (), 0)))
            correction["article"] = "30"
            path.write_text(json.dumps([record]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid citation alias"):
                refli.read_article_evidence(path)

    def test_official_supplement_requires_the_same_numac_in_both_sources(self):
        import json
        from pathlib import Path
        import tempfile

        row = {"identifier": "2024011969", "date": "2024-12-12", "articles": ["1", "2"],
               "kind": "Brussels government order", "authority": "Région de Bruxelles-Capitale",
               "title": "Arrêté de désignation", "url": "https://www.ejustice.just.fgov.be/cgi/article_body.pl?numac=2024011969",
               "article_source": "https://etaamb.openjustice.be/fr/arrete_n2024011969.html"}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            documents = list(refli.read_official_publications(path))
            self.assertEqual(documents[0].entry.document().numac, 2024011969)
            row["article_source"] = row["article_source"].replace("2024011969", "2024011971")
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(refli.read_official_publications(path))

    def test_chrono_scan_can_verify_an_article(self):
        import json
        from pathlib import Path
        import tempfile

        row = {"identifier": "1989922378", "articles": ["1", "3"], "sha256": "a" * 64,
               "url": "http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1989/11/23/17887.pdf#page=2"}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "evidence.json"
            path.write_text(json.dumps([row]))
            record = refli.read_article_evidence(path)["1989922378"]
            self.assertEqual(record.articles, ("1", "3"))
            row["url"] = row["url"].replace("reflex.raadvst-consetat.be", "example.test")
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "invalid article evidence"):
                refli.read_article_evidence(path)

    def test_gazette_supplement_indexes_the_verified_article_text(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.search_sources import official_documents

        text = "Article 1er. Le Conseil est composé.\nArt. 2. Le mandat dure six ans."
        row = {"identifier": "2026009061", "date": "2026-11-29", "articles": ["1", "2"],
               "kind": "Royal decree", "authority": "Autorité fédérale", "title": "Arrêté royal",
               "url": "https://www.ejustice.just.fgov.be/cgi/api2.pl?lg=fr&pd=2026-12-11&numac=2026009061",
               "gazette_source": "https://www.ejustice.just.fgov.be/mopdf/2026/12/11_1.pdf#page=128",
               "gazette_sha256": "a" * 64, "body": text}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            record, = official_documents(path)
            self.assertEqual((record.numac, record.body), ("2026009061", text))
            path.write_text(json.dumps([row | {"date": "20261129"}]))
            compact, = official_documents(path)
            self.assertEqual(compact.date, record.date)
            for change in ({"articles": ["1", "3"]}, {"gazette_source": row["gazette_source"].replace("11_1", "12_1")},
                           {"body": "Article 1er. Le Conseil est composé.\nArt. 3. Le mandat dure six ans."}):
                path.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(official_documents(path))

    def test_printed_adoption_conflict_keeps_verified_articles_without_a_date(self):
        from contextlib import closing
        from datetime import date
        import json
        from pathlib import Path
        import sqlite3
        import tempfile
        from tools.search import build_index, search
        from tools.search_sources import official_documents

        row = {"identifier": "2026004882", "date": "", "printed_adoption_date": "2026-07-04", "articles": ["1"],
               "kind": "Royal decree", "authority": "Autorité fédérale", "title": "Arrêté royal",
               "url": "https://www.ejustice.just.fgov.be/cgi/api2.pl?lg=fr&pd=2026-07-01&numac=2026004882",
               "gazette_source": "https://www.ejustice.just.fgov.be/mopdf/2026/07/01_1.pdf#page=151",
               "gazette_sha256": "a" * 64, "body": "Article 1er. Le comité remplace un membre suppléant."}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "publications.json"
            database = root / "search.sqlite"
            manifest.write_text(json.dumps([row]))
            build_index(database, official_documents(manifest))
            with closing(sqlite3.connect(database)) as connection:
                result, = search(connection, row["identifier"])
                self.assertEqual((result["date"], result["url"], result["excerpt"]),
                                 ("", row["gazette_source"], row["body"]))
                self.assertIn("adoption date unresolved", result["document_type"])
                self.assertEqual(search(connection, row["identifier"], to_date=date(2026, 12, 31)), [])

            snapshot = root / "refli.json.gz"
            refli.write_catalog(refli.Catalog("2026-07-01", (), (refli.Entry("2026004881", "2026-07-01", "Law", ""),)),
                                snapshot)
            refli.main(["--out", work, "--snapshot", str(snapshot), "--official-publications", str(manifest)])
            lean = (root / "BeLaw" / "Refli" / "D" / "D00000.lean").read_text()
            self.assertIn('d2026004882 : Doc := ⟨2026004882, 2026004882, "Royal decree", ""', lean)
            self.assertIn('⟨"article", "1",', lean)

            for change in ({"date": "2026-06-30"}, {"printed_adoption_date": "2026-07-01"},
                           {"gazette_sha256": ""}, {"gazette_source": row["gazette_source"].replace("01_1", "02_1")},
                           {"url": row["url"].replace("2026004882", "2026004883")}):
                manifest.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity", msg=str(change)):
                    list(refli.read_official_publications(manifest))
            unmarked = {key: value for key, value in row.items() if key != "printed_adoption_date"}
            manifest.write_text(json.dumps([unmarked]))
            with self.assertRaises(ValueError):
                list(refli.read_official_publications(manifest))
            manifest.write_text(json.dumps([unmarked | {"date": "2026-07-04"}]))
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(refli.read_official_publications(manifest))

    def test_chrono_supplement_carries_only_verified_catalog_metadata(self):
        import json
        from pathlib import Path
        import tempfile

        row = {"identifier": "2026009067", "date": "2026-11-29", "articles": [],
               "kind": "Royal decree", "authority": "Autorité fédérale", "title": "Arrêté royal",
               "url": "https://www.ejustice.just.fgov.be/cgi/api2.pl?lg=fr&pd=2026-12-14&numac=2026009067",
               "catalog_source": "http://reflex.raadvst-consetat.be/reflex/index.reflex?docid=160351&lang=fr",
               "catalog_sha256": "a" * 64}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            record, = refli.read_official_publications(path)
            self.assertEqual((record.entry.identifier, record.entry.articles), ("2026009067", ()))
            for changes in ({"articles": ["1"]}, {"catalog_sha256": "bad-digest"},
                            {"catalog_source": "https://example.com/reflex/index.reflex?docid=160351&lang=fr"},
                            {"url": row["url"].replace("9067", "9068")}):
                path.write_text(json.dumps([row | changes]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))

    def test_signed_chrono_scan_has_an_independent_identity(self):
        import json
        from pathlib import Path
        import sqlite3
        import tempfile
        from contextlib import closing
        from tools.search import build_index, search
        from tools.search_sources import official_documents

        row = {"identifier": "REFLEX9224", "date": "1991-07-25", "articles": ["1", "2"],
               "kind": "Brussels government order", "authority": "Région de Bruxelles-Capitale",
               "title": "Arrêté instituant une commission de concertation",
               "url": "http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1991/12/04/9224.pdf#page=1",
               "gazette_sha256": "a" * 64, "gazette_date": "1991-12-04", "gazette_page": 27238,
               "catalog_source": "http://reflex.raadvst-consetat.be/reflex/index.reflex?docid=9224&lang=fr",
               "catalog_sha256": "b" * 64,
               "body": "Article 1er. Il est institué une commission.\nArt. 2. La commission organise la formation."}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            record, = refli.read_official_publications(path)
            document = record.entry.document()
            self.assertEqual(document.numac, 0)
            self.assertEqual([node.label for node in document.nodes], ["1", "2"])
            found, = official_documents(path)
            self.assertEqual((found.identifier, found.numac, found.source), ("REFLEX9224", "", "reflex-chrono"))
            self.assertEqual(found.document_type, "Brussels government order (article summary)")
            db_path = Path(work) / "search.sqlite"
            build_index(db_path, [found])
            with closing(sqlite3.connect(db_path)) as db:
                self.assertEqual(search(db, "reflex9224")[0]["match"], "exact")
                self.assertEqual(search(db, "organise la formation")[0]["url"], row["url"])
            for change in ({"url": row["url"].replace("9224.pdf", "9225.pdf")},
                           {"catalog_source": row["catalog_source"].replace("9224", "9225")},
                           {"url": row["url"].replace("9224.pdf", "9225.pdf"),
                            "catalog_source": row["catalog_source"].replace("9224", "9225")},
                           {"gazette_date": "1991-12-05"}, {"gazette_page": 0},
                           {"articles": ["1", "3"]}, {"gazette_sha256": "bad-digest"},
                           {"article_source": "https://example.test/unrelated"}):
                path.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))

            notice = row | {"kind": "Gazette notice", "articles": [], "summary": True,
                            "body": "Le Moniteur annonce la nomination des membres de la commission."}
            path.write_text(json.dumps([notice]))
            found, = official_documents(path)
            self.assertEqual(found.document_type, "Gazette notice (publication summary)")

    def test_chrono_gazette_fallback_requires_the_same_catalogue_record(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.search_sources import official_documents

        row = {"identifier": "REFLEX54872", "date": "1935-02-02", "articles": ["1", "2"],
               "kind": "Federal ministerial decree", "authority": "Ministère des Finances",
               "title": "Arrêté ministériel du 2 février 1935 fixant les dates de mise en vigueur du payement des pensions",
               "url": "https://www.ejustice.just.fgov.be/mopdf/1935/02/09_1.pdf#page=13",
               "catalog_source": "http://reflex.raadvst-consetat.be/reflex/index.reflex?docid=54872&lang=fr",
               "catalog_sha256": "a" * 64, "gazette_sha256": "b" * 64,
               "gazette_date": "1935-02-09", "gazette_page": 751, "language": "fr", "summary": True,
               "body": "Art. 1. Les dispositions relatives au paiement des pensions sont exécutoires le 1er avril 1935.\n"
                       "Art. 2. Le Directeur général de la Trésorerie est chargé de l'exécution du présent arrêté."}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            record, = refli.read_official_publications(path)
            self.assertEqual([node.label for node in record.entry.document().nodes], ["1", "2"])
            found, = official_documents(path)
            self.assertEqual((found.identifier, found.numac, found.source), ("REFLEX54872", "", "reflex-chrono"))
            self.assertEqual((found.url, found.document_type),
                             (row["url"], "Federal ministerial decree (article summary)"))
            for change in ({"catalog_source": row["catalog_source"].replace("54872", "54873")},
                           {"gazette_date": "1935-02-10"},
                           {"url": row["url"].replace("09_1", "10_1")},
                           {"gazette_page": 0},
                           {"catalog_sha256": "bad-digest"},
                           {"gazette_sha256": "bad-digest"},
                           {"articles": ["1", "3"]},
                           {"article_source": "https://example.test/unrelated"}):
                path.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))

            notice = row | {"articles": [], "summary": True,
                            "body": "Le Moniteur annonce les dates de mise en vigueur du paiement des pensions."}
            path.write_text(json.dumps([notice]))
            found, = official_documents(path)
            self.assertEqual(found.document_type, "Federal ministerial decree (publication summary)")

    def test_chrono_search_indexes_german_article_headings_in_their_language(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.search_sources import official_documents

        row = {"identifier": "REFLEX12861", "date": "1990-04-25", "articles": ["1", "2"],
               "kind": "German-speaking Community ministerial order", "authority": "Deutschsprachige Gemeinschaft",
               "title": "Ministerieller Erlass über die Prüfungsmodalitäten der Unterstufe", "language": "de",
               "url": "http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1990/06/16/12861.pdf#page=1",
               "gazette_sha256": "a" * 64, "gazette_date": "1990-06-16", "gazette_page": 12317,
               "catalog_source": "http://reflex.raadvst-consetat.be/reflex/index.reflex?docid=12861&lang=fr",
               "catalog_sha256": "b" * 64, "summary": True,
               "body": "Artikel 1. Der Erlass regelt die Prüfungen der Unterstufe.\nArt. 2. Der Ausschuss tagt in Eupen."}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            try:
                record, = refli.read_official_publications(path)
            except ValueError as error:
                self.fail(f"The verified German article headings were rejected: {error}")
            self.assertEqual(tuple(n.label for n in record.entry.document().nodes), ("1", "2"))
            hit, = official_documents(path)
            self.assertEqual((hit.language, hit.title, hit.body), ("de", row["title"], row["body"]))
            path.write_text(json.dumps([row | {"language": "unknown"}]))
            with self.assertRaisesRegex(ValueError, "publication identity"):
                list(official_documents(path))

    def test_chrono_scan_preserves_a_verified_numac_and_unnumbered_text(self):
        import json
        from pathlib import Path
        import tempfile
        from tools.search_sources import official_documents

        row = {"identifier": "1993015109", "date": "1993-06-14", "articles": ["1", "2", "3"],
               "kind": "Royal decree", "authority": "Autorité fédérale", "title": "Reconnaissance de l’Érythrée",
               "url": "https://www.ejustice.just.fgov.be/cgi/api2.pl?lg=fr&pd=1993-07-02&numac=1993015109",
               "gazette_source": "http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1993/07/02/16531.pdf#page=1",
               "gazette_sha256": "a" * 64, "gazette_date": "1993-07-02", "gazette_page": 15841,
               "catalog_source": "http://reflex.raadvst-consetat.be/reflex/index.reflex?docid=16531&lang=fr",
               "catalog_sha256": "b" * 64, "summary": True,
               "body": "Article 1er. Reconnaissance de l’Érythrée.\nArt. 2. Publication.\nArt. 3. Exécution."}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            doc, = official_documents(path)
            self.assertEqual((doc.identifier, doc.numac, doc.url),
                             (row["identifier"], row["identifier"], row["gazette_source"]))
            self.assertEqual(doc.document_type, "Royal decree (publication summary)")
            root = Path(work)
            snapshot = root / "refli.json.gz"
            catalog = refli.Catalog("1993-07-02", (), (refli.Entry("1993015110", "1993-07-01", "Law", ""),))
            refli.write_catalog(catalog, snapshot)
            refli.main(["--out", work, "--snapshot", str(snapshot), "--official-publications", str(path),
                        "--wallex-article-evidence", str(root / "no-wallex.json")])
            documents = root / "BeLaw" / "Refli" / "D"
            archive = (documents / "D00000.lean").read_text()
            self.assertIn("d1993015110", archive)
            self.assertNotIn("d1993015109", archive)
            self.assertIn("d1993015109", (documents / "S00000.lean").read_text())
            unnumbered = row | {"kind": "Council of Ministers order", "articles": [],
                                "body": "La décision de reconnaissance est publiée au Moniteur."}
            path.write_text(json.dumps([unnumbered]))
            unnumbered_entry = next(refli.read_official_publications(path)).entry
            self.assertEqual(unnumbered_entry.articles, ())
            self.assertTrue(unnumbered_entry.document().federal)
            sole = row | {"kind": "German-speaking Community order", "language": "de",
                          "articles": ["unique"], "body": "Einziger Artikel. Der Rat genehmigt die Beihilfe."}
            path.write_text(json.dumps([sole]))
            try:
                record, = refli.read_official_publications(path)
            except ValueError as error:
                self.fail(f"The verified sole article was rejected: {error}")
            self.assertEqual(tuple(n.label for n in record.entry.document().nodes), ("unique",))
            result, = official_documents(path)
            self.assertEqual((result.language, result.body), ("de", sole["body"]))
            for text in (sole["body"] + "\nArtikel 2. Neuer Absatz.",
                         sole["body"] + "\n" + sole["body"],
                         "Innerhalb des Textes steht: " + sole["body"]):
                path.write_text(json.dumps([sole | {"body": text}]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))
            for change in ({"catalog_source": row["catalog_source"].replace("16531", "16532")},
                           {"url": row["url"].replace("1993-07-02", "1993-07-03")},
                           {"gazette_page": 0}, {"articles": []}, {"gazette_sha256": "bad-digest"},
                           {"body": "", "articles": []}):
                path.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))

    def test_brussels_publisher_id_keeps_signed_articles_without_a_numac(self):
        import json
        from pathlib import Path
        import sqlite3
        import tempfile
        from contextlib import closing
        from tools.search import build_index, search
        from tools.search_sources import official_documents

        row = {"identifier": "BPL27890", "date": "2026-07-09", "articles": ["1", "2"],
               "kind": "Brussels government order", "authority": "Région de Bruxelles-Capitale",
               "title": "Arrêté accordant une subvention aux communes", "summary": True,
               "url": "https://pouvoirs-locaux.brussels/sites/default/files/legislation_pdf/order.pdf",
               "catalog_source": "https://pouvoirs-locaux.brussels/node/27890",
               "catalog_sha256": "a" * 64, "signed_sha256": "b" * 64,
               "body": "Article 1er. Une subvention est accordée.\nArt. 2. La commune réalise l’investissement."}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "publications.json"
            path.write_text(json.dumps([row]))
            publication, = refli.read_official_publications(path)
            lean = publication.entry.document()
            self.assertEqual(lean.numac, 0)
            self.assertEqual([node.label for node in lean.nodes], row["articles"])
            document, = official_documents(path)
            self.assertEqual((document.identifier, document.numac, document.source),
                             (row["identifier"], "", "brussels-local-powers"))
            db_path = Path(work) / "search.sqlite"
            build_index(db_path, [document])
            with closing(sqlite3.connect(db_path)) as db:
                result, = search(db, "bpl27890", source="brussels-local-powers", keyword=False)
                self.assertEqual((result["match"], result["url"]), ("exact", row["url"]))
            root = Path(work)
            snapshot = root / "refli.json.gz"
            base_entry = refli.Entry("2026000001", "2026-07-01", "Law", "")
            refli.write_catalog(refli.Catalog("2026-07-09", (), (base_entry,)), snapshot)
            refli.main(["--out", work, "--snapshot", str(snapshot), "--official-publications", str(path),
                        "--wallex-article-evidence", str(root / "no-wallex.json")])
            supplement = (root / "BeLaw" / "Refli" / "D" / "S00000.lean").read_text()
            self.assertIn(f'd{lean.sid} : Doc := ⟨{lean.sid}, 0, "Brussels government order"', supplement)
            for change in ({"catalog_source": row["catalog_source"].replace("27890", "27891")},
                           {"url": row["url"].replace("pouvoirs-locaux.brussels", "example.test")},
                           {"articles": ["1", "3"]}, {"summary": False}, {"signed_sha256": "unknown"}):
                path.write_text(json.dumps([row | change]))
                with self.assertRaisesRegex(ValueError, "publication identity"):
                    list(refli.read_official_publications(path))

    def test_article_evidence_belongs_to_the_publication(self):
        cited = legalize.dossier_code("2024-01-05/03")
        primary = Document("justel", 2024000005, 2024000005, "loi", "", "2024-01-05",
                           True, False, True, ())
        entries = (
            refli.Entry("2024000002", "2024-01-05", "Royal decree", "", "2024-01-05/03", ("1",)),
            refli.Entry("2024000003", "2024-01-05", "Royal decree", ""),
        )
        relations = tuple(ArtRelation(i, primary.sid, 0, 1, "AR", target, 0, 0, label)
                          for i, (target, label) in enumerate(
                              ((cited, "1"), (cited, "2"), (cited, "3"), (primary.sid, "4")), 1))
        base = Snapshot("justel", "2024-01-06", (primary.sid, cited), (primary,), (), relations, 3)
        result = refli.attach_evidence(base, entries, article_evidence={
            "2024000002": refli.ArticleEvidence(("2", "1")), "2024000003": refli.ArticleEvidence(("3",)),
            "2024000005": refli.ArticleEvidence(("4",)),
        })
        self.assertEqual(result.documents[0], primary)
        self.assertEqual([node.label for node in result.documents[1].nodes], ["1", "2"])
        self.assertEqual([(r.target, r.art) for r in result.art_rels],
                         [(2024000002, 1), (2024000002, 2), (2024000002, 0), (primary.sid, 0)])

    def test_dutch_article_page_requires_confirmed_identity(self):
        detail = """<dl><dt>Nummer</dt><dd>2024000042</dd>
<dt>Tekst</dt><dd>Geconsolideerd, volgens Justel</dd></dl>
<p id="art-1"><span class="article">Artikel 1.</span>Tekst</p>
<p id="art-2"><span class="article">Art. 2.</span>(Opgeheven)</p>"""
        self.assertEqual(refli.detail_articles("2024000042", detail, "nl"), ("1",))
        self.assertEqual(refli.detail_articles("2024000042", detail, "nl", historical=True), ("2",))
        self.assertEqual(refli.detail_articles("2024000042", detail.replace("Geconsolideerd,", "Origineel,"), "nl"), ())
        with self.assertRaisesRegex(ValueError, "does not confirm"):
            refli.detail_articles("2024000043", detail, "nl")

    def test_wallex_original_has_to_match_the_gazette_locator(self):
        from tools.sources.article_evidence import wallex_headings

        page = """<div id="title" class="header"><span class="text">05 août 1992 -</span>
<span class="text">Loi portant des dispositions relatives aux centres publics d'aide sociale</span></div>
<p class="article-title">Art. &nbsp;1<sup>er</sup>.</p><p class="article-paragraph">Voir Art. 2.</p>
<div>M.B. du 08/10/1992, p. 21595</div>"""
        metadata = {"Numéro": "1992025226", "Publication": "08-10-1992", "Page": "21595",
                    "title": "5 AOUT 1992. - Loi portant des dispositions relatives aux centres publics d'aide sociale"}
        self.assertEqual(wallex_headings("1992025226", page, metadata), ("1",))
        with self.assertRaisesRegex(ValueError, "Gazette locator"):
            wallex_headings("1992025226", page.replace("21595", "21596"), metadata)

    def test_gazette_mirror_only_accepts_the_signed_numbered_text(self):
        from tools.sources.article_evidence import etaamb_headings, etaamb_signed_act

        page = """<meta name="DC.Identifier" content="2007011174">
<main><div id="document_text" ><div class="document_text">
<p>Rapport au Roi : <span class="p_article">Art. 7.</span></p>
<p>Nous avons arrêté et arrêtons : <span class="p_article">Article 1er.</span>
Texte <span class="link"><span class="linktitle">applicable</span><span class="list">
<span class="listtitle">Documentation annexe</span><span class="close">fermer</span></span></span>.
<span class="p_article">Art. 2.</span>Texte.</p>
<p>Donné à Bruxelles, le 21 avril 2007.</p>
<p>Annexe : <span class="p_article">Art. 3.</span></p></div></div></main>"""
        self.assertEqual(etaamb_headings("2007011174", page), ("1", "2"))
        signed = etaamb_signed_act("2007011174", page)
        self.assertIn("Texte applicable.", signed.body)
        self.assertNotIn("Documentation annexe", signed.body)
        self.assertNotIn("Rapport au Roi", signed.body)
        self.assertNotIn("Donné à Bruxelles", signed.body)
        self.assertEqual(etaamb_headings("2007011174", page.replace("Art. 2.", "Art. 5.")), ())
        with self.assertRaisesRegex(ValueError, "publication identifier"):
            etaamb_headings("2007011175", page)

    def test_etaamb_uses_the_verified_signature_date_for_a_conflicting_heading(self):
        import csv
        import gzip
        import hashlib
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.search_sources import etaamb_documents
        from tools.sources.etaamb_catalog import generate_lean

        number, adopted, published = "2000022136", "1999-11-25", "2000-02-18"
        listed = "2000-11-25"
        title = "Arrêté royal portant nomination"
        url = f"https://etaamb.openjustice.be/fr/arrete-royal-du-25-novembre-2000_n{number}.html"
        page = f'''<meta name="DC.Identifier" content="{number}">
<meta property="og:url" content="{url}">
<script>{{"legislationDate": "{listed}", "datePublished": "{published}"}}</script>
<h1 class="doc_title">{title}</h1>
<main><div id="document_text"><p>Nous avons arrêté et arrêtons :
<span class="p_article">Article 1er.</span>Texte publié.</p>
<p>Donné à Bruxelles, le 25 novembre 1999.</p></div></main>'''
        record = dict(numac=number, date=listed, published=published, language="fr", kind="arrêté royal",
                      authority="service public federal", title=title, url=url, category="Royal decree",
                      status="date-conflict")
        evidence = dict(identifier=number, date=adopted, published=published, url=url,
                        catalog_date=listed, articles=["1"])
        with TemporaryDirectory() as work:
            root = Path(work)
            comparison = root / "comparison.csv.gz"
            source = root / f"{number}.html"
            manifest = root / "signed.json"
            with gzip.open(comparison, "wt", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=record)
                writer.writeheader()
                writer.writerow(record)
            source.write_text(page)
            manifest.write_text(json.dumps([{**evidence, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}]))
            hits = list(etaamb_documents(comparison, root, manifest))
            self.assertEqual(len(hits), 1)
            hit, = hits
            self.assertEqual((hit.identifier, hit.date, hit.kind), (number, adopted, "Legislation"))
            self.assertIn("Texte publié.", hit.body)
            metadata = list(etaamb_documents(comparison, signed_evidence=manifest))
            self.assertEqual(len(metadata), 1)
            self.assertEqual(metadata[0].date, adopted)
            generate_lean(comparison, root, signed_evidence=manifest)
            lean = next((root / "BeLaw/Etaamb/D").glob("D*.lean")).read_text()
            self.assertIn(f'"Royal decree", "{adopted}"', lean)
            self.assertIn('⟨"article", "1"', lean)
            source.write_text(page.replace("novembre 1999.", "octobre 1999."))
            manifest.write_text(json.dumps([{**evidence, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}]))
            with self.assertRaisesRegex(ValueError, "signature date"):
                list(etaamb_documents(comparison, root, manifest))

    def test_etaamb_signed_extract_preserves_only_the_printed_heading_numbers(self):
        from dataclasses import replace
        import hashlib
        from tools.sources.article_evidence import etaamb_signed_act
        from tools.sources.etaamb_catalog import Publication, verified_signed_copy

        number, adopted, published, listed = "2024002800", "2023-12-14", "2024-04-05", "2024-12-14"
        url = f"https://etaamb.openjustice.be/fr/arrete-du-gouvernement-wallon-du-14-decembre-2024_n{number}.html"
        title = "Arrêté du Gouvernement wallon créant une réserve naturelle. - Extrait"
        publication = Publication(number, adopted, published, "fr", "arrêté du gouvernement wallon",
                                  "service public de wallonie", title, url)
        page = f'''<meta name="DC.Identifier" content="{number}">
<meta property="og:url" content="{url}">
<script>{{"legislationDate": "{listed}", "datePublished": "{published}"}}</script>
<h1 class="doc_title">{title}</h1>
<main><div id="document_text"><p>Arrête : <span class="p_article">Article 1er.</span>Texte.
<span class="p_article">Art. 2.</span>Texte. (...) <span class="p_article">Art. 9.</span>Texte.
(...) Namur, le 14 décembre 2023.</p></div></main>'''
        evidence = dict(identifier=number, date=adopted, published=published, url=url, catalog_date=listed,
                        articles=["1", "2", "9"], extract=True)
        raw = page.encode()
        self.assertIsNotNone(etaamb_signed_act(number, page, extract=True))
        signed = verified_signed_copy(publication, {**evidence, "sha256": hashlib.sha256(raw).hexdigest()}, raw)
        self.assertEqual(signed.headings, ("1", "2", "9"))
        raw = page.replace(" - Extrait", "").encode()
        with self.assertRaisesRegex(ValueError, "extract"):
            verified_signed_copy(replace(publication, title=title.removesuffix(" - Extrait")),
                                 {**evidence, "sha256": hashlib.sha256(raw).hexdigest()}, raw)
        raw = page.replace("Art. 9.", "Art. 2.").encode()
        with self.assertRaisesRegex(ValueError, "article headings"):
            verified_signed_copy(publication, {**evidence, "articles": ["1", "2", "2"],
                                               "sha256": hashlib.sha256(raw).hexdigest()}, raw)

    def test_only_verified_dossiers_resolve(self):
        cited = legalize.dossier_code("2024-01-05/03")
        other = legalize.dossier_code("2024-01-05/04")
        host = Document("justel", 2024000001, 2024000001, "loi", "", "2024-01-05",
                        True, False, True, ())
        rels = (ArtRelation(1, host.sid, 0, 1, "AR", cited, 0, 0, "1"),
                ArtRelation(2, host.sid, 0, 1, "AR", other, 0, 0, "1"))
        base = Snapshot("justel", "2024-01-06", (host.sid, cited, other), (host,), (), rels, 2)
        entries = (
            refli.Entry("2024000001", "2024-01-05", "Royal decree", "", "2024-01-05/04"),
            refli.Entry("2024000002", "2024-01-05", "Royal decree", "", "2024-01-05/03", ("1",)),
            refli.Entry("2024000003", "2024-01-05", "Royal decree", ""),
        )
        result = refli.attach_evidence(base, entries)
        self.assertEqual(result.documents[0], host)
        self.assertEqual([r.rid for r in result.art_rels], [1, 2])
        self.assertEqual([(r.target, r.art) for r in result.art_rels], [(2024000002, 1), (other, 0)])
        self.assertEqual(result.index, (host.sid, 2024000002, other))
        self.assertEqual(result.not_fetched, 1)

    def test_index_and_detail_require_consistent_identifiers(self):
        index = """<link rel="canonical" href="https://refli.be/fr/lex/order/2024">
<div class="mb-entry"><div class="mb-grow"><p>5 JANVIER 2024. - Arrêté du Gouvernement wallon</p>
<small>Publié le 23-01-2024 SERVICE PUBLIC DE WALLONIE</small>
<a href="/fr/lex/2024000042">Voir</a>
<a href="https://www.ejustice.just.fgov.be/eli/arrete/2024/01/05/2024000042/justel">Justel</a>"""
        entry, = refli.parse_index(index, "order", 2024)
        self.assertEqual((entry.sid, entry.kind, entry.dossier), (2024000042, "Wallonia government order", ""))
        detail = """<dl><dt>Numéro</dt><dd>2024000042</dd><dt>Dossier numéro</dt><dd>2024-01-05/03</dd>
<dt>Texte</dt><dd>Consolidé, d'après la page Justel</dd></dl>
<p id="art-1"><span class="article">Article 1er.</span>Texte</p>
<p id="art-2"><span class="article">Art. 2.</span>(Abrogé)</p>"""
        enriched = refli.read_evidence(entry, detail)
        self.assertEqual((enriched.dossier, enriched.articles), ("2024-01-05/03", ("1",)))
        with self.assertRaisesRegex(ValueError, "does not confirm"):
            refli.read_evidence(entry, detail.replace("2024000042", "2024000043"))
        with self.assertRaisesRegex(ValueError, "does not confirm"):
            refli.read_evidence(entry, detail.replace("2024000042", "2024000043").replace("2024-01-05/03", ""))
        self.assertFalse(refli.read_evidence(entry, detail.replace("Consolidé,", "Original,")).articles)

    def test_named_federal_ministerial_issuers(self):
        title = "Arrêté ministériel fixant les conditions d’application"
        for issuer in ("Agence fédérale pour la sécurité de la chaîne alimentaire",
                       "Agence fédérale des médicaments et des produits de santé",
                       "Défense nationale", "Services du Premier Ministre", "Autorité fédérale"):
            self.assertEqual(refli.classify_entry("order", title, issuer), "Federal ministerial decree", issuer)
        self.assertEqual(refli.classify_entry("order", title, "Agriculture"),
                         "Ministerial order, issuer unclassified")
        self.assertEqual(refli.classify_entry("order", title, "Région wallonne, Agriculture"),
                         "Wallonia ministerial order")

    def test_shared_dossier_uses_cited_kind(self):
        cited = legalize.dossier_code("2024-01-05/03")
        rel = ArtRelation(1, 2024000001, 0, 1, "L", cited, 0, 0, "1")
        base = Snapshot("justel", "2024-01-06", (cited,), (), (), (rel,), 1)
        entries = (
            refli.Entry("2024000002", "2024-01-05", "Royal decree", "", "2024-01-05/03", ("1",)),
            refli.Entry("2024000003", "2024-01-05", "Law", "", "2024-01-05/03", ("1",)),
        )
        self.assertEqual(refli.attach_evidence(base, entries).art_rels[0].target, 2024000003)

    def test_reviewed_correction_uses_exact_citation_kind(self):
        cited = legalize.dossier_code("2024-01-05/03")
        original = Document("justel", 2024000042, 2024000042, "loi", "", "2024-01-06",
                            True, False, True, ())
        rels = (ArtRelation(1, original.sid, 0, 1, "L", cited, 0, 0, "1"),
                ArtRelation(2, original.sid, 0, 2, "AR", cited, 0, 0, "1"))
        base = Snapshot("justel", "2024-01-06", (original.sid, cited), (original,), (), rels, 2)
        corrected = refli.attach_evidence(base, (), {(cited, "L"): original.sid})
        self.assertEqual([r.target for r in corrected.art_rels], [original.sid, cited])
        self.assertEqual(corrected.documents, (original,))

    def test_reviewed_correction_outranks_a_dossier_collision(self):
        cited = legalize.dossier_code("1999-02-08/31")
        relation = ArtRelation(1, 1997029343, 0, 1, "DCFR", cited, 0, 0, "35")
        base = Snapshot("justel", "2026-12-14", (cited,), (), (), (relation,), 1)
        royal = refli.Entry("1999000118", "1999-02-08", "Royal decree", "", "1999-02-08/31", ("35",))
        school = refli.Entry("1999029177", "1999-02-08", "French Community decree", "", "1999-02-08/41", ("35",))
        checked = refli.attach_evidence(base, (royal, school), {(cited, "DCFR"): school.sid})
        self.assertEqual([(r.target, r.art) for r in checked.art_rels], [(school.sid, 1)])
        self.assertEqual([doc.sid for doc in checked.documents], [school.sid])

    def test_reviewed_publication_correction_uses_exact_host_and_article(self):
        import json
        from pathlib import Path
        import tempfile

        dossier = "1997-03-21/38"
        cited = legalize.dossier_code(dossier)
        host = 1989021219
        original = refli.Entry("1997012149", "1997-03-21", "Royal decree", "", dossier, ("3",))
        replacement = refli.Entry("1997022611", "1997-08-08", "Royal decree", "", "1997-08-08/42", ("14",))
        relations = tuple(ArtRelation(i, owner, 0, 1, kind, cited, 0, 0, label)
                          for i, (owner, kind, label) in enumerate(
                              ((host, "AR", "14"), (host, "AR", "3"), (host + 1, "AR", "14"), (host, "L", "14")), 1))
        base = Snapshot("justel", "2026-12-14", (cited,), (), (), relations, 4)
        row = {"dossier": dossier, "kind": "AR", "host": str(host), "cited": "14", "identifier": replacement.identifier,
               "evidence": ["https://example.test/gazette"], "reason": "Article 14 names the host act."}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "corrections.json"
            path.write_text(json.dumps([row]))
            corrections, _ = refli.read_corrections(path)
            corrected = refli.attach_evidence(base, (original, replacement), corrections)
            self.assertEqual([(r.target, r.art) for r in corrected.art_rels],
                             [(replacement.sid, 1), (original.sid, 1), (original.sid, 0), (original.sid, 0)])
            del row["cited"]
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "invalid citation scope"):
                refli.read_corrections(path)

    def test_browser_verified_record_must_link_the_cited_dossier(self):
        import json
        from pathlib import Path
        import tempfile

        row = {
            "dossier": "2006-10-23/38", "kind": "CN", "identifier": "2007A00177",
            "justel_record": {"type": "Cooperation agreement", "articles": ["1", "2"]},
            "evidence": ["https://www.ejustice.just.fgov.be/cgi_loi/article.pl?language=fr&lg_txt=f&cn_search=2006102338"],
            "reason": "The published dossier, number and article headings were checked together.",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "corrections.json"
            path.write_text(json.dumps([row]))
            corrections, documents = refli.read_corrections(path)
            self.assertEqual(len(documents), 1)
            doc = documents[0]
            self.assertEqual(doc.articles, ("1", "2"))
            self.assertEqual(corrections[(legalize.dossier_code(row["dossier"]), "CN")], doc.sid)
            row["evidence"][0] = row["evidence"][0].replace("2006102338", "2006102339")
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "official dossier"):
                refli.read_corrections(path)

            row["justel_record"]["dossier"] = "2006-10-23/39"
            path.write_text(json.dumps([row]))
            corrections, documents = refli.read_corrections(path)
            self.assertEqual(documents[0].articles, ("1", "2"))
            original = (legalize.dossier_code("2006-10-23/38"), "CN")
            verified = (legalize.dossier_code("2006-10-23/39"), "CN")
            self.assertEqual(corrections, {original: documents[0].sid})
            self.assertNotIn(verified, corrections)
