import unittest
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from tools.sources import wallex


class Catalog(unittest.TestCase):
    def test_disputed_gazette_number_stays_local(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from tools.sources import wallex_local

        uuid = UUID(int=42)
        identifier = wallex_local.identifier_for(uuid)
        listing = wallex.BASE + "/fr/sites/wallex/contents/acts/10/10240/1.listing.html.ajax"
        path = "/eli/arrete/1997/11/20/1997027671/1997/12/05"
        url = wallex.BASE + path
        title = "Arrêté du Gouvernement wallon modifiant le plan de secteur de Huy"
        card = f'<div class="legal-text-status"><a href="{path}">{title}</a></div>'
        page = (f'<meta property="og:url" content="{url}">'
                f'<div id="title">20 novembre 1997 - {title}</div>'
                '<div class="metadatas-container">M.B. du 05/12/1997, p. 123</div>'
                '<div class="data-container"><p class="article-title">Art. 1er.</p>'
                '<p class="article-paragraph">Plan de secteur.</p></div>')
        record = dict(wallex_id=str(uuid), date="1997-11-20", listing=listing, url=url, title=title,
                      listing_sha256=sha256(card.encode()).hexdigest(), sha256=sha256(page.encode()).hexdigest(),
                      articles=["1"], archived=False, gazette_date="1997-12-05", gazette_page="123")
        with TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "orders.json"
            manifest.write_text(json.dumps([record]), encoding="utf-8")
            (root / f"{identifier}.listing.html").write_text(card, encoding="utf-8")
            (root / f"{identifier}.html").write_text(page, encoding="utf-8")
            try:
                result, = wallex_local.search_documents(manifest, root)
            except ValueError as error:
                self.fail(str(error))
            self.assertEqual((result.identifier, result.numac, result.title, result.body),
                             (identifier, "", title, "Art. 1er.\nPlan de secteur."))

    def test_local_publication_has_no_unverified_gazette_number(self):
        from contextlib import closing
        import hashlib
        import json
        from pathlib import Path
        import sqlite3
        from tempfile import TemporaryDirectory

        from tools.search import build_index, search
        from tools.sources import wallex_local

        uuid = str(UUID(int=42))
        identifier = "WALLEX" + UUID(uuid).hex.upper()
        listing = wallex.BASE + "/fr/sites/wallex/contents/acts/10/10240/1.listing.html.ajax"
        path = "/contents/acts/10/10240/1.html"
        url = wallex.BASE + path
        title = "Arrêté de l'Exécutif régional wallon relatif aux cultures"
        card = f'<div class="legal-text-status"><a href="{path}">{title}</a></div>'
        page = (f'<meta property="og:url" content="{url}">'
                f'<div id="title">30 décembre 1981 - {title}</div>'
                '<div class="metadatas-container">M.B. du 15/01/1982, p. 123</div>'
                '<div class="data-container"><p class="article-title">Art. 1er.</p>'
                '<p class="article-paragraph">Protection des céréales.</p></div>')
        record = dict(wallex_id=uuid, date="1981-12-30", listing=listing, url=url, title=title,
                      listing_sha256=hashlib.sha256(card.encode()).hexdigest(),
                      sha256=hashlib.sha256(page.encode()).hexdigest(), articles=["1"], archived=False,
                      gazette_date="1982-01-15", gazette_page="123")
        with TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "orders.json"
            manifest.write_text(json.dumps([record]), encoding="utf-8")
            (root / f"{identifier}.listing.html").write_text(card, encoding="utf-8")
            (root / f"{identifier}.html").write_text(page, encoding="utf-8")
            index = root / "search.sqlite"
            self.assertEqual(build_index(index, wallex_local.search_documents(manifest, root)), {"wallex": 1})
            with closing(sqlite3.connect(index)) as db:
                hit, = search(db, identifier)
                self.assertEqual((hit["match"], hit["numac"], hit["url"]), ("exact", "", url))
                self.assertEqual(search(db, "1982000123"), [])
            wallex_local.generate(manifest, root, "2026-12-14")
            generated = (root / "BeLaw/Wallex/D/D00000.lean").read_text()
            sid = (1 << 128) + 42
            self.assertIn(f'def d{sid} : Doc := ⟨{sid}, 0, "Walloon government order"', generated)
            record["date"] = "1981-12-29"
            manifest.write_text(json.dumps([record]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Wallex page identity"):
                list(wallex_local.search_documents(manifest, root))

    def test_splits_capped_windows_and_refuses_a_capped_day(self):
        first, last = date(2026, 12, 1), date(2026, 12, 2)
        calls = []

        def item(day, serial):
            timestamp = datetime.combine(day, time.min, tzinfo=ZoneInfo("Europe/Brussels")).timestamp()
            return {"actId": str(UUID(int=serial)), "promulgationDate": int(timestamp * 1000),
                    "path": f"/sites/wallex/contents/acts/1/{serial}/1"}

        def capped_day(start, end):
            return {"acts": {"totalCount": 100, "results": [item(start, i) for i in range(1, 101)]}}

        def page(start, end):
            calls.append((start, end))
            if start != end:
                return capped_day(start, end)
            return {"acts": {"totalCount": 1, "results": [item(start, start.day)]}}

        records = wallex.enumerate_orders(page, first, last)
        self.assertEqual(calls, [(first, last), (first, first), (last, last)])
        self.assertEqual([row.day for row in records], [first, last])

        with self.assertRaisesRegex(ValueError, "capped"):
            wallex.enumerate_orders(capped_day, first, first)

    def test_matches_the_promulgation_date_and_keeps_legacy_orders(self):
        act = wallex.Act(str(UUID(int=1)), date(2026, 12, 3), "/sites/wallex/contents/acts/143/143610/1")
        template = '<div class="legal-text-status"><a href="{}">Arrêté &amp; annexe</a></div>'
        eli = "/eli/arrete/2026/12/03/2026009166/2026/11/29"
        self.assertEqual(wallex.listing_identity(act, template.format(eli)),
                         ("2026009166", "Arrêté & annexe", wallex.BASE + eli))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(eli.replace("/12/03/", "/12/04/")))
        legacy = "/contents/acts/143/143610/2.html"
        self.assertEqual(wallex.listing_identity(act, template.format(legacy)),
                         ("", "Arrêté & annexe", wallex.BASE + legacy))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(legacy.replace("143610", "143611")))

    def test_search_links_the_same_order_and_indexes_its_provisions(self):
        from contextlib import closing
        import hashlib
        import json
        from pathlib import Path
        import sqlite3
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace

        from tools.search import build_index, search
        from tools.search_sources import wallex_documents, wallex_index_documents

        numac = "2026004596"
        url = f"{wallex.BASE}/eli/arrete/2026/06/04/{numac}/2026/06/04"
        row = {"numac": numac, "date": "2026-06-04", "url": url, "title": "Arrêté sur le permis de chasse"}

        with TemporaryDirectory() as work:
            root = Path(work)
            path = root / "orders.json"
            body = ('<p class="article-title">Art. 1<sup>er</sup>.</p>'
                    '<p class="article-paragraph">Le permis comporte un code-barres bidimensionnel.</p>')

            def save(canonical):
                html = f'<meta property="og:url" content="{canonical}"/>{body}'
                (root / f"{numac}.html").write_text(html, encoding="utf-8")
                row["sha256"] = hashlib.sha256(html.encode()).hexdigest()
                path.write_text(json.dumps([row]), encoding="utf-8")

            save(url)
            index = root / "search.sqlite"
            args = SimpleNamespace(wallex_orders=path, wallex_dir=root, wallex_local_orders=None)
            try:
                counts = build_index(index, wallex_index_documents(args, None))
            except OSError as error:
                self.fail(f"Gazette-linked Wallex pages can be indexed on their own: {error}")
            self.assertEqual(counts, {"wallex": 1})
            with closing(sqlite3.connect(index)) as db:
                hit, = search(db, "code-barres bidimensionnel")
                self.assertEqual((hit["numac"], hit["url"]), (numac, url))
                self.assertEqual(search(db, numac)[0]["match"], "exact")

            save(url.replace(numac, "2026004597"))
            with self.assertRaisesRegex(ValueError, "canonical"):
                list(wallex_documents(path, root))

    def test_numbered_versions_share_the_original_gazette_number(self):
        act = wallex.Act(str(UUID(int=1)), date(1997, 11, 20), "/sites/wallex/contents/acts/10/10177/1")
        template = '<div class="legal-text-status"><a href="{}">Arrêté</a></div>'
        eli = "/eli/arrete/1997/11/20/1997027676/1997/12/23"
        for variant in ("1", "2", "3"):
            path = f"{eli}-{variant}"
            details = wallex.compare_order(act, "listing", lambda _: template.format(path),
                                           {"1997027676": "1997-11-20"})
            self.assertEqual(details, ("1997027676", "Arrêté", wallex.BASE + path, "present"))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(eli + "-other"))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(eli.replace("/11/20/", "/11/21/") + "-2"))

    def test_catalog_overlap_requires_the_gazette_number_and_date(self):
        day = date(2026, 12, 3)
        act = wallex.Act(str(UUID(int=1)), day, "/sites/wallex/contents/acts/143/143610/1")
        self.assertEqual(wallex.catalog_status(act, "2026009166", {"2026009166": "2026-12-03"}), "present")
        self.assertEqual(wallex.catalog_status(act, "2026009166", {"2026009166": "2026-12-04"}), "unverified-date")
        self.assertEqual(wallex.catalog_status(act, "2026009166", {}), "absent")
        self.assertEqual(wallex.catalog_status(act, "", {}), "without-numac")

    def test_search_keeps_numbered_extracts_under_one_gazette_number(self):
        from contextlib import closing
        import hashlib
        import json
        from pathlib import Path
        import sqlite3
        from tempfile import TemporaryDirectory

        from tools.search import build_index, search
        from tools.search_sources import wallex_documents

        numac = "1997027676"
        with TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "orders.json"
            rows = []
            for part, place in (("1", "Bastogne"), ("2", "Libramont")):
                url = f"{wallex.BASE}/eli/arrete/1997/11/20/{numac}/1997/12/23-{part}"
                html = (f'<meta property="og:url" content="{url}"/>'
                        f'<p class="article-paragraph">Révision du plan de secteur de {place}.</p>')
                (root / f"{numac}-{part}.html").write_text(html, encoding="utf-8")
                rows.append({"numac": numac, "part": part, "date": "1997-11-20", "url": url, "title": place,
                             "extract": True, "sha256": hashlib.sha256(html.encode()).hexdigest()})
            manifest.write_text(json.dumps(rows), encoding="utf-8")
            docs = list(wallex_documents(manifest, root))
            self.assertEqual([doc.identifier for doc in docs], [f"{numac}-1", f"{numac}-2"])
            self.assertEqual({doc.document_type for doc in docs}, {"Walloon government order extract"})
            index = root / "search.sqlite"
            self.assertEqual(build_index(index, docs), {"wallex": 2})
            with closing(sqlite3.connect(index)) as db:
                self.assertEqual([hit["title"] for hit in search(db, numac)], ["Bastogne", "Libramont"])
            rows[1]["part"] = "1"
            manifest.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inconsistent Wallex order link"):
                list(wallex_documents(manifest, root))

    def test_unavailable_listing_has_its_own_status(self):
        from contextlib import redirect_stderr
        from io import StringIO

        from tools.fetch import FetchError

        act = wallex.Act(str(UUID(int=1)), date(2026, 12, 3), "/sites/wallex/contents/acts/143/143610/1")
        url = wallex.BASE + "/fr" + act.path + ".listing.html.ajax"

        def missing(url):
            raise FetchError("listing returned 404")

        log = StringIO()
        with redirect_stderr(log):
            self.assertEqual(wallex.compare_order(act, url, missing, {}), ("", "", "", "listing-error"))
        self.assertIn("listing returned 404", log.getvalue())

    def test_short_wallex_eli_is_a_locator_without_a_gazette_number(self):
        day = date(1984, 9, 19)
        act = wallex.Act(str(UUID(int=1)), day, "/sites/wallex/contents/acts/3/3450/11")
        path = "/eli/arrete/1984/09/19/19840246/2021/03/11"
        card = f'<div class="legal-text-status"><a href="{path}">Arrêté</a></div>'
        self.assertEqual(wallex.listing_identity(act, card), ("", "Arrêté", wallex.BASE + path))
        for local_number in ("1111111111", "0000027127"):
            local_path = path.replace("19840246", local_number)
            details = wallex.listing_identity(act, card.replace(path, local_path))
            self.assertEqual(details, ("", "Arrêté", wallex.BASE + local_path))
            self.assertEqual(wallex.catalog_status(act, details[0], {}), "without-numac")
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, card.replace("/09/19/", "/09/20/"))
