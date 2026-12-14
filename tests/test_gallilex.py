"""The Gallilex adapter. No test calls the network."""
import unittest
from pathlib import Path

from tools.sources import gallilex

B = gallilex.BASE


class FakeText:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get_text(self, url):
        from tools.fetch import FetchError
        self.asked.append(url)
        if url not in self.pages:
            raise FetchError(f"{url}: not in the cache")
        return self.pages[url]


def index_xml(n):
    return ('<?xml version="1.0"?><sitemapindex>' +
            "".join(f"<sitemap><loc>{B}/sitemap.xml?page={i}</loc></sitemap>" for i in range(1, n + 1)) +
            "</sitemapindex>")


def page_xml(*paths):
    return "<urlset>" + "".join(f"<url><loc>{B}/{p}</loc></url>" for p in paths) + "</urlset>"


class Sitemap(unittest.TestCase):
    def test_ids_by_kind_from_all_pages(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(2),
                      f"{B}/sitemap.xml?page=1": page_xml("", "textes-normatifs/22251", "circulaires/7", "contact"),
                      f"{B}/sitemap.xml?page=2": page_xml("textes-normatifs/8", "actes-de-delegation/38930")})
        self.assertEqual(gallilex.sitemap_ids(f), {"textes-normatifs": [8, 22251], "circulaires": [7],
                                                   "actes-de-delegation": [38930]})

    def test_empty_sitemap_raises(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(1), f"{B}/sitemap.xml?page=1": page_xml("contact")})
        with self.assertRaises(gallilex.GallilexError):
            gallilex.sitemap_ids(f)

    def test_one_id_under_two_kinds_raises(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(1),
                      f"{B}/sitemap.xml?page=1": page_xml("textes-normatifs/5", "circulaires/5")})
        with self.assertRaises(gallilex.GallilexError):
            gallilex.sitemap_ids(f)

    def test_act_url(self):
        self.assertEqual(gallilex.act_url(22251), f"{B}/textes-normatifs/22251")


FIX = Path(__file__).parent / "fixtures" / "gallilex"


def page(sid=22251):
    return (FIX / f"{sid}.html").read_text(encoding="utf-8")


def tiny(sid, fields, date="2001-11-08", title="Arrêté test"):
    """A minimal page in the Gallilex markup. `fields` is [(label, [(kind, id)])]."""
    out = [f'<h1 class="node-title"><time datetime="{date}T12:00:00Z">x</time>\n - {title}</h1>',
           f"<p>Document n° {sid}</p>"]
    for label, links in fields:
        rows = "".join(f'<div class="views-row"><a href="/{k}/{i}" hreflang="fr">{i}</a> [01/01/2000]</div>'
                       for k, i in links) or "<p>-</p>"
        out.append(f'<div class="col-lg-3 col-md-4 node-data-label">{label}</div>'
                   f'<div class="col-lg-9 col-md-8">{rows}</div>')
    return "\n".join(out)


class ParseAct(unittest.TestCase):
    def test_document_fields(self):
        doc, rels, rows = gallilex.parse_act(page(), 22251)
        self.assertEqual((doc.source, doc.sid, doc.numac, doc.date), ("gallilex", 22251, 0, "1998-07-28"))
        self.assertEqual(doc.type, "Arrêté du Gouvernement de la Communauté française")
        self.assertEqual((doc.federal, doc.has_content, doc.in_force, doc.nodes), (False, False, True, ()))

    def test_federal_level_as_the_site_writes_it(self):
        level = ':25647">Communauté française</a>'
        self.assertEqual(page().count(level), 1)
        doc, _, _ = gallilex.parse_act(page().replace(level, ':1">Fédéral</a>'), 22251)
        self.assertTrue(doc.federal, "the site writes the federal level as 'Fédéral'")
        doc, _, _ = gallilex.parse_act(page().replace(level, ':2">Inconnu</a>'), 22251)
        self.assertFalse(doc.federal)

    def test_relations_of_the_real_page(self):
        _, rels, rows = gallilex.parse_act(page(), 22251)
        self.assertEqual(rels, [("Est modifié par", 26285), ("Est référencé par", 41760)])
        self.assertEqual(rows, 2)

    def test_abrogated_text_is_not_in_force_and_links_of_all_kinds_count(self):
        doc, rels, rows = gallilex.parse_act(tiny(5, [("Est abrogé par", [("textes-normatifs", 9)]),
                                                     ("Modifie", [("circulaires", 7), ("textes-normatifs", 8)]),
                                                     ("Thèmes", [("taxonomy", 3)])]), 5)
        self.assertFalse(doc.in_force)
        self.assertEqual(rels, [("Est abrogé par", 9), ("Modifie", 7), ("Modifie", 8)])
        self.assertEqual(rows, 3, "a link outside a relation field is no relation")

    def test_modification_row_with_a_paragraph_around_the_link(self):
        row = ('<div class="views-row"><div class="paragraph paragraph--type--modification paragraph--view-mode--default">'
               ' <span><a href="/textes-normatifs/788" hreflang="fr">788</a></span> [14/12/1976] <div>Arrêté royal</div></div></div>')
        page = tiny(28, []) + ('\n<div class="col-lg-3 col-md-4 node-data-label">Est modifié par</div>'
                               f'<div class="col-lg-9 col-md-8">{row}</div>')
        _, rels, rows = gallilex.parse_act(page, 28)
        self.assertEqual((rels, rows), ([("Est modifié par", 788)], 1))

    def test_wrong_document_number_raises(self):
        with self.assertRaises(gallilex.GallilexError):
            gallilex.parse_act(page(), 22252)

    def test_page_without_header_raises(self):
        with self.assertRaises(gallilex.GallilexError):
            gallilex.parse_act("<html>Page introuvable</html>", 5)


class Load(unittest.TestCase):
    def test_snapshot(self):
        sm = {"textes-normatifs": [5, 8, 9], "circulaires": [7]}
        pages = {gallilex.act_url(5): tiny(5, [("Modifie", [("circulaires", 7), ("textes-normatifs", 8)]),
                                               ("Textes connexes", [("textes-normatifs", 404)])]),
                 gallilex.act_url(8): tiny(8, [("Est modifié par", [("textes-normatifs", 5)])])}
        snap = gallilex.load(FakeText(pages), sm, "2026-12-11")
        self.assertEqual(snap.index, (5, 7, 8, 9))
        self.assertEqual([d.sid for d in snap.documents], [5, 8], "text 9 was not downloaded")
        got = [(r.rid, r.host, r.host_ver, r.rtype, r.rtype_name, r.target) for r in snap.doc_rels]
        self.assertEqual(got, [(1, 5, 0, 1, "Modifie", 7), (2, 5, 0, 1, "Modifie", 8),
                               (3, 5, 0, 8, "Textes connexes", 404), (4, 8, 0, 2, "Est modifié par", 5)])
        self.assertEqual((snap.source_doc_rels, snap.art_rels, snap.source), (4, (), "gallilex"))
        self.assertEqual(gallilex.not_downloaded(snap, sm), 1)


EMPTY_ROW = ('<div class="views-row"><div class="paragraph paragraph--type--modification '
             'paragraph--view-mode--default"> </div></div>')


class LinkGuard(unittest.TestCase):
    def test_links_outside_the_row_pattern_raise(self):
        """If the site renames the row class, the rows and the relations both fall to zero.
        A second count of the links in the relation fields must catch that."""
        p = tiny(5, [("Modifie", [("textes-normatifs", 8)])]).replace('class="views-row"', 'class="views-row odd"')
        with self.assertRaises(gallilex.GallilexError) as e:
            gallilex.parse_act(p, 5)
        self.assertIn("Modifie", str(e.exception))

    def test_real_page_passes(self):
        gallilex.parse_act(page(), 22251)


class EmptyRows(unittest.TestCase):
    def test_empty_row_is_counted_apart(self):
        sm = {"textes-normatifs": [5, 8]}
        p5 = tiny(5, [("Modifie", [("textes-normatifs", 8)])]).replace(
            '[01/01/2000]</div>', '[01/01/2000]</div>' + EMPTY_ROW, 1)
        snap = gallilex.load(FakeText({gallilex.act_url(5): p5}), sm, "2026-12-11")
        self.assertEqual([r.target for r in snap.doc_rels], [8])
        self.assertEqual((snap.source_doc_rels, snap.empty_rows), (2, 1))

    def test_row_with_only_an_empty_label_is_empty(self):
        """The real form on text 53373: a label "Type" without a value, and no link."""
        sm = {"textes-normatifs": [5]}
        row = '<div class="views-row"><div></div> <div> <b>Type</b> : </div> </div>'
        p5 = tiny(5, [("Abroge", [])]).replace("<p>-</p>", row, 1)
        snap = gallilex.load(FakeText({gallilex.act_url(5): p5}), sm, "2026-12-11")
        self.assertEqual((snap.source_doc_rels, snap.empty_rows), (1, 1))

    def test_row_with_a_label_and_a_value_is_not_empty(self):
        sm = {"textes-normatifs": [5]}
        row = '<div class="views-row"><div> <b>Type</b> : Abrogation </div> </div>'
        p5 = tiny(5, [("Abroge", [])]).replace("<p>-</p>", row, 1)
        snap = gallilex.load(FakeText({gallilex.act_url(5): p5}), sm, "2026-12-11")
        self.assertEqual((snap.source_doc_rels, snap.empty_rows), (1, 0))

    def test_row_with_text_and_no_link_is_not_empty(self):
        sm = {"textes-normatifs": [5]}
        p5 = tiny(5, [("Modifie", [])]).replace(
            "<p>-</p>", '<div class="views-row">Arrêté sans lien [01/01/2000]</div>', 1)
        snap = gallilex.load(FakeText({gallilex.act_url(5): p5}), sm, "2026-12-11")
        self.assertEqual((snap.source_doc_rels, snap.empty_rows, len(snap.doc_rels)), (1, 0, 0),
                         "the guard must still see this row")

    def test_empty_row_outside_a_relation_field_is_not_counted(self):
        sm = {"textes-normatifs": [5]}
        p5 = tiny(5, [("Thèmes", [])]).replace("<p>-</p>", EMPTY_ROW, 1)
        snap = gallilex.load(FakeText({gallilex.act_url(5): p5}), sm, "2026-12-11")
        self.assertEqual((snap.source_doc_rels, snap.empty_rows), (0, 0))


class SnapshotDate(unittest.TestCase):
    def test_first_day_is_kept(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(gallilex.snapshot_date(Path(d), "2026-12-11"), "2026-12-11")
            self.assertEqual(gallilex.snapshot_date(Path(d), "2026-12-14"), "2026-12-11")

    def test_no_date_and_no_today_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, self.assertRaises(gallilex.GallilexError):
            gallilex.snapshot_date(Path(d))


class Download(unittest.TestCase):
    def test_page_that_is_not_a_text_page_leaves_the_cache(self):
        """A bot-challenge page arrives with status 200. It must not stay in the cache,
        because the download never asks for a cached page again."""
        import tempfile
        from tests.test_fetch import make
        good = tiny(5, [("Modifie", [("textes-normatifs", 8)])]).encode("utf-8")
        challenge = b"<html><script>TSPD challenge</script></html>"
        with tempfile.TemporaryDirectory() as d:
            f, _, _ = make(d, [(200, good), (200, challenge)], min_interval=0.0)
            failed = gallilex.download(f, [5, 8])
            self.assertEqual(failed, [8])
            self.assertTrue(f.cached_text(gallilex.act_url(5)))
            self.assertFalse(f.cached_text(gallilex.act_url(8)), "a later attempt must ask for it again")


class Offline(unittest.TestCase):
    def test_offline_fetcher_never_waits_and_never_downloads(self):
        import tempfile
        from tools.fetch import FetchError
        with tempfile.TemporaryDirectory() as d:
            f = gallilex.offline_fetcher(Path(d))
            f._sleep = lambda s: self.fail(f"the offline fetcher waited {s} s")
            for i in range(3):
                with self.assertRaises(FetchError):
                    f.get_text(gallilex.act_url(i))
