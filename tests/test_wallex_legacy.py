import unittest

from tools.sources import wallex_legacy


class LegacyWallex(unittest.TestCase):
    def test_requires_a_unique_same_title_and_gazette_locator(self):
        day = "1981-12-30"
        title = "Arrêté de l’Exécutif régional wallon portant création de trois cellules provisoires"
        source = "https://wallex.wallonie.be/contents/acts/10/10240/1.html"
        html = (f'<meta property="og:url" content="{source}">'
                '<div id="title"><span>30 décembre 1981 - </span><span>'
                f'{title}</span></div>'
                '<p>M.B. du 05/02/1982, p. 1000</p>'
                '<div class="metadatas-container"><div>M.B. du 28/01/1982, p. 663</div>'
                '</div><div class="data-container">')
        candidates = (
            wallex_legacy.GazetteOrder("1982000104", "1982-01-28", "663"),
            wallex_legacy.GazetteOrder("1982000105", "1982-01-28", "664"),
            wallex_legacy.GazetteOrder("1982000149", "1982-02-05", "1000"),
        )
        key = (day, wallex_legacy.order_title(title))

        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, html, {key: candidates}),
                         ("1982000104", "1982-01-28", "663", "present"))
        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, html, {key: candidates[1:]}),
                         ("", "1982-01-28", "663", "unmatched"))
        conflict = wallex_legacy.GazetteOrder("1982000106", "1982-01-28", "663")
        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, html, {key: (*candidates, conflict)}),
                         ("", "1982-01-28", "663", "ambiguous"))
        different = html.replace("10240/1.html", "10241/1.html", 1)
        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, different, {key: candidates})[-1],
                         "page-identity-error")
        different = html.replace("30 décembre 1981", "29 décembre 1981", 1)
        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, different, {key: candidates})[-1],
                         "page-identity-error")
        different = html.replace("cellules provisoires", "comités provisoires", 1)
        self.assertEqual(wallex_legacy.resolve_legacy(day, title, source, different, {key: candidates})[-1],
                         "page-identity-error")

    def test_search_rechecks_the_archive_identity_of_a_legacy_page(self):
        import hashlib
        import json
        from pathlib import Path
        import tarfile
        from tempfile import TemporaryDirectory

        from tools.search_sources import wallex_documents

        numac = "1982000104"
        title = "Arrêté de l’Exécutif régional wallon portant création de trois cellules provisoires"
        source = "https://wallex.wallonie.be/contents/acts/10/10240/1.html"
        html = (f'<meta property="og:url" content="{source}">'
                f'<div id="title">30 décembre 1981 - {title}</div>'
                '<div class="metadatas-container">M.B. du 28/01/1982, p. 663</div>'
                '<div class="data-container"><p class="article-paragraph">Cellules provisoires.</p></div>')
        row = {"numac": numac, "date": "1981-12-30", "url": source, "title": title,
               "sha256": hashlib.sha256(html.encode()).hexdigest()}
        with TemporaryDirectory() as work:
            root = Path(work)
            citation = root / f"{numac}.md"
            citation.write_text(f'---\nnumber: {numac}\ndate: 1981-12-30\n'
                                f'url: https://www.ejustice.just.fgov.be/eli/arrete/1981/12/30/{numac}/justel\n'
                                f'title-fr: "{title}"\npublication: 1982-01-28\npage: 663\n---\n',
                                encoding="utf-8")
            archive = root / "archive.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(citation, arcname=f"texts/1982/00/{numac}.md")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps([row]), encoding="utf-8")
            (root / f"{numac}.html").write_text(html, encoding="utf-8")
            document, = wallex_documents(manifest, root, archive)
            self.assertEqual((document.numac, document.url, document.body),
                             (numac, source, "Cellules provisoires."))

            wrong = "1982000149"
            manifest.write_text(json.dumps([{**row, "numac": wrong}]), encoding="utf-8")
            (root / f"{wrong}.html").write_text(html, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Gazette identity"):
                list(wallex_documents(manifest, root, archive))

    def test_title_matching_ignores_only_archive_notes_and_walloon_executive_wording(self):
        title = "Arrêté de l'Exécutif régional wallon portant règlement du fonctionnement"
        short = "Arrêté de l'Exécutif portant règlement du fonctionnement"
        annotated = title + ". (NOTE : Consultation des versions antérieures à partir du 20-08-1982)"
        self.assertEqual(wallex_legacy.order_title(title), wallex_legacy.order_title(short))
        self.assertEqual(wallex_legacy.order_title(title), wallex_legacy.order_title(annotated))
        notes = annotated + "(NOTE : abrogé à partir du 23-01-1983)."
        annulled = title + " <Annulé partiellement par l’arrêt n° 12 du Conseil d’Etat>"
        self.assertEqual(wallex_legacy.order_title(title), wallex_legacy.order_title(notes))
        self.assertEqual(wallex_legacy.order_title(title), wallex_legacy.order_title(annulled))
        self.assertNotEqual(wallex_legacy.order_title(title),
                            wallex_legacy.order_title(title + " portant abrogation du décret"))
        self.assertNotEqual(wallex_legacy.order_title(title),
                            wallex_legacy.order_title("Arrêté ministériel portant règlement du fonctionnement"))
        self.assertNotEqual(wallex_legacy.order_title(title),
                            wallex_legacy.order_title(title.replace("portant", "ne portant pas")))
