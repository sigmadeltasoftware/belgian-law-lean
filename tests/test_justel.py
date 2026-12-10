"""The Justel adapter. It reads saved pages; no test and no code calls the network."""
import tempfile
import unittest
from pathlib import Path

from tools.sources import justel

FIX = Path(__file__).parent / "fixtures" / "justel"
SNAP = "2026-12-10"


def page(cn):
    return (FIX / f"{cn}.html").read_text(encoding="iso-8859-1")


def tiny(cn, body, title="1 JANUARI 2000. - Wet test."):
    """A minimal page in the Justel markup."""
    return (f'<nav><span class="item">Dossiernummer : {cn}</span></nav>'
            f'<p class="list-item--title"> {title} </p><p><strong>Nummer: </strong>2000000001</p>'
            f'<div id="list-title-3"><h2 id="text" class="list-title">Tekst</h2> {body}\n</div>')


class ParsePage(unittest.TestCase):
    def setUp(self):
        self.doc, self.notes, self.tokens = justel.parse_page(page("1867060801"), SNAP)

    def test_document_fields(self):
        d = self.doc
        self.assertEqual((d.source, d.sid, d.numac, d.type, d.date), ("justel", 1867060801, 1867060850, "wet", "1867-06-08"))
        self.assertTrue(d.federal)
        self.assertTrue(d.has_content)

    def test_repealed_title_sets_in_force(self):
        self.assertFalse(self.doc.in_force, "repealed on 01-09-2026, before the snapshot date")
        self.assertTrue(justel.parse_page(page("1867060801"), "2026-08-31")[0].in_force)
        self.assertFalse(justel.parse_page(page("1867060801"), "2026-09-01")[0].in_force)
        self.assertTrue(justel.parse_page(page("2014050511"), SNAP)[0].in_force)

    def test_nodes_in_page_order_with_parents(self):
        got = [(n.sid, n.kind, n.label, n.parent) for n in self.doc.nodes]
        self.assertEqual(got, [
            (1, "heading", "BOEK 1. - DE MISDRIJVEN EN DE BESTRAFFING IN HET ALGEMEEN.", 0),
            (2, "heading", "HOOFDSTUK I. - MISDRIJVEN.", 1),
            (3, "article", "1", 2),
            (4, "article", "2", 2),
            (5, "heading", "HOOFDSTUK II. - STRAFFEN.", 1),
            (6, "heading", "AFDELING I. - VERSCHILLENDE SOORTEN VAN STRAFFEN.", 5),
            (7, "article", "7", 6),
            (8, "article", "7bis", 6),
            (9, "article", "33bis", 6),
            (10, "heading", "HOOFDSTUK VIII. - RECHTVAARDIGINGS- EN VERSCHONINGSGRONDEN.", 1),
            (11, "article", "70", 10),
            (12, "article", "71", 10),
            (13, "article", "566", 10),
        ])

    def test_nodes_carry_no_version_data(self):
        self.assertTrue(all(n.live and n.versions == () and n.cur == 0 for n in self.doc.nodes))

    def test_article_labels(self):
        labels = [n.label for n in justel.parse_page(page("2014050511"), SNAP)[0].nodes if n.kind == "article"]
        self.assertEqual(labels, ["1", "2", "3", "22/1", "87", "130/1", "136"])

    def test_notes_old_and_footnote_forms(self):
        self.assertIn(("W", 2003080532, "3"), self.notes, "old inline form")
        self.assertIn(("W", 2014050511, "87"), self.notes, "footnote form with a link")

    def test_note_in_title_attribute_counts_once(self):
        self.assertEqual(self.notes.count(("W", 2014050511, "87")), 1)
        self.assertEqual(len(self.notes), 18)

    def test_several_citations_in_one_note(self):
        for cited in (("W", 2014041080, "2"), ("W", 2014050855, "6"), ("W", 2015112302, "13"), ("W", 2016020511, "48")):
            self.assertIn(cited, self.notes)

    def test_ingevoegd_bij_note(self):
        _, notes, _ = justel.parse_page(tiny(2000010101, "<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst "
                                             "&lt;Ingevoegd bijW 2002-04-17/33, art. 3; <b> Inwerkingtreding : </b> 07-05-2002&gt;"), SNAP)
        self.assertEqual(notes, [("W", 2002041733, "3")])

    def test_norm_label(self):
        self.assertEqual(justel.norm_label("33bis."), "33bis")
        self.assertEqual(justel.norm_label(" 129,4°"), "129")
        self.assertEqual(justel.norm_label("130/1"), "130/1")
        self.assertEqual(justel.norm_label("7bis "), "7bis")
        self.assertEqual(justel.norm_label("N1"), "N1")

    def test_page_without_articles_raises(self):
        with self.assertRaises(justel.JustelError):
            justel.parse_page(tiny(2000010101, "<a name='art.1'></a>artikel 1. tekst"), SNAP)

    def test_heading_without_line_end_raises(self):
        with self.assertRaises(justel.JustelError):
            justel.parse_page(tiny(2000010101, "<A NAME='Art.1'></A>Artikel 1. <A NAME='LNK0001' HREF='#LNKR0001'>TITEL I.</A> - x"), SNAP)

    def test_not_a_justel_page_raises(self):
        with self.assertRaises(justel.JustelError):
            justel.parse_page("<html><body>hello</body></html>", SNAP)

    def test_page_without_eli_takes_the_date_from_the_dossier_number(self):
        doc, _, _ = justel.parse_page(tiny(2000010101, "<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst"), SNAP)
        self.assertEqual((doc.type, doc.date, doc.numac), ("", "2000-01-01", 2000000001))


class Load(unittest.TestCase):
    def setUp(self):
        self.snap = justel.load(FIX, SNAP)

    def test_snapshot_fields(self):
        s = self.snap
        self.assertEqual((s.source, s.date), ("justel", SNAP))
        self.assertEqual([d.sid for d in s.documents], [1867060801, 2014050511])
        self.assertEqual(s.doc_rels, ())
        self.assertEqual(len(s.art_rels), 18 + 7)
        self.assertEqual([r.rid for r in s.art_rels], list(range(1, 26)))
        self.assertEqual(s.source_art_rels, 25, "each dossier-number token in the text is one citation")

    def test_citation_that_the_pattern_misses_is_counted(self):
        with tempfile.TemporaryDirectory() as d:
            body = ("<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst "
                    "&lt;W 2000-02-02/02, Art 9; x&gt; &lt;W 2000-02-02/02, art. 3, 001; x&gt;")
            (Path(d) / "a.html").write_text(tiny(2000010101, body), encoding="iso-8859-1")
            s = justel.load(Path(d), SNAP)
            self.assertEqual((len(s.art_rels), s.source_art_rels), (1, 2))

    def test_load_resolves_article_in_other_act(self):
        r = next(r for r in self.snap.art_rels if (r.host, r.target, r.nr) == (1867060801, 2014050511, "87"))
        target = next(d for d in self.snap.documents if d.sid == 2014050511)
        node = next(n for n in target.nodes if n.sid == r.art)
        self.assertEqual((node.kind, node.label), ("article", "87"))
        self.assertEqual((r.rtype, r.rtype_name, r.ver, r.host_ver), (1, "W", 0, 0))

    def test_target_not_read_is_in_index_and_counted(self):
        self.assertIn(2016050403, self.snap.index)
        self.assertIn(1867060801, self.snap.index)
        self.assertEqual(self.snap.index, tuple(sorted(self.snap.index)))
        self.assertEqual(self.snap.not_fetched, 24, "all notes but the one into 2014050511")

    def test_load_missing_article_gets_zero(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.html").write_text(tiny(2000010101, "<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst "
                                                 "&lt;W 2000-02-02/02, art. 9, 001; x&gt;"), encoding="iso-8859-1")
            (Path(d) / "b.html").write_text(tiny(2000020202, "<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst"),
                                            encoding="iso-8859-1")
            s = justel.load(Path(d), SNAP)
            self.assertEqual([(r.target, r.nr, r.art) for r in s.art_rels], [(2000020202, "9", 0)])
            self.assertEqual(s.not_fetched, 0)

    def test_load_self_reference(self):
        with tempfile.TemporaryDirectory() as d:
            body = ("<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>. tekst<BR>"
                    "<A NAME='Art.2' HREF='#Art.1'>Art.</A> <A HREF='#Art.3'> 2</A>. tekst &lt;W 2000-01-01/01, art. 2, 001; x&gt;")
            (Path(d) / "a.html").write_text(tiny(2000010101, body), encoding="iso-8859-1")
            s = justel.load(Path(d), SNAP)
            self.assertEqual([(r.host, r.target, r.nr, r.art) for r in s.art_rels], [(2000010101, 2000010101, "2", 2)])

    def test_not_a_justel_page_raises_with_file_name(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "notes.html").write_text("<html>hello</html>", encoding="iso-8859-1")
            with self.assertRaises(justel.JustelError) as e:
                justel.load(Path(d), SNAP)
            self.assertIn("notes.html", str(e.exception))

    def test_same_act_two_times_raises(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.html", "b.html"):
                (Path(d) / name).write_text(tiny(2000010101, "<A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>."),
                                            encoding="iso-8859-1")
            with self.assertRaises(justel.JustelError) as e:
                justel.load(Path(d), SNAP)
            self.assertIn("2000010101", str(e.exception))

    def test_empty_directory_raises(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(justel.JustelError):
                justel.load(Path(d), SNAP)

    def test_latin1_letters_survive(self):
        with tempfile.TemporaryDirectory() as d:
            body = "<A NAME='LNK0001' HREF='#LNKR0001'>HOOFDSTUK I.</A> - Coördinatie één § 2<BR><A NAME='Art.1'></A>Artikel <A HREF='#Art.2'> 1</A>."
            (Path(d) / "a.html").write_text(tiny(2000010101, body), encoding="iso-8859-1")
            s = justel.load(Path(d), SNAP)
            self.assertEqual(s.documents[0].nodes[0].label, "HOOFDSTUK I. - Coördinatie één § 2")

    def test_module_has_no_network_code(self):
        text = Path(justel.__file__).read_text()
        for word in ("urllib", "http.client", "socket", "requests", "Fetcher", "urlopen"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
