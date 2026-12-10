"""The reader of the legalize-be copy of Justel. It reads local files; nothing calls the network."""
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.sources import legalize

FIX = Path(__file__).parent / "fixtures" / "legalize"
SNAP = "2026-12-09"


def text(numac):
    return (FIX / f"{numac}.md").read_text(encoding="utf-8")


class Labels(unittest.TestCase):
    def test_one_form_for_headings_and_citations(self):
        cases = {"1er.": "1", "1er": "1", "33bis.": "33bis", "120/1..": "120/1", "5.1.2.": "5.1.2",
                 "L1122-30.": "L1122-30", "1:1.": "1:1", "2 et 6": "2", "6, 1°": "6", "25 1°": "25",
                 "12_DROIT_FUTUR.": "12_DROIT_FUTUR", "10er": "10"}
        for raw, want in cases.items():
            self.assertEqual(legalize.norm_label(raw), want, raw)


def notes_of(*notes):
    body = "".join(f"##### Article {i}. Texte {n}\n\n" for i, n in enumerate(notes, 1))
    return legalize.parse_file(text("2003009042").split("##### Article")[0] + body)


class NoteForms(unittest.TestCase):
    def test_real_forms_of_the_copy(self):
        _, _, notes, tokens = notes_of(
            "<L [2015-12-18/12](https://x), art. 87, 054; En vigueur : 01-11-2016 (AR [2016-09-26/05](https://x), art. 35, 1°)>",
            "<disposition modificative de l'art. 12 de L 1963-08-09/01>",
            "<Disposition modificative de l'article 43, § 1 de la L 1935-06-15/01>",
            "<disposition modificative de l'art. 12bis de l'ARN208 1983-09-23/37>",
            "<Disposition modificative de l'art. 13 du DCFL 1985-06-27/35>",
            "<DCFL %%2008-05-23/45%%, art. 104, §2, 006; **En vigueur :** 04-08-2008>",
            "<ARN465 1986-10-01/30, art. 9, 002>",
            "<Abrogé par DCFL [2010-12-23/39](https://x), art. 61, 11°, 028; En vigueur : 22-07-2011 (voir AGF [2011-05-27/12](https://x), art. 45)>")
        self.assertEqual(notes, [("L", "2015-12-18/12", "87"), ("AR", "2016-09-26/05", "35"),
                                 ("L", "1963-08-09/01", "12"), ("L", "1935-06-15/01", "43"),
                                 ("ARN208", "1983-09-23/37", "12bis"), ("DCFL", "1985-06-27/35", "13"),
                                 ("DCFL", "2008-05-23/45", "104"), ("ARN465", "1986-10-01/30", "9"),
                                 ("DCFL", "2010-12-23/39", "61"), ("AGF", "2011-05-27/12", "45")])
        self.assertEqual(tokens, 10)

    def test_decree_number_apostrophe_and_insertion_forms(self):
        _, _, notes, tokens = notes_of(
            "<Disposition modificative de l'art. 26 de l'AR 80 1967-11-10/36>",
            "<Inséré par AR 46 [2020-06-26/12](https://x), art. 1, 096; En vigueur : 01-07-2020>",
            "<AR [2011-03-03/01](https://x), art. 222 et 331, 045; voir détails à l'AR [2011-03-03/01](https://x), art. 351>",
            "<insertion d'un article 51bis dans L 1980-12-15/30>",
            "<Insertion d'un art. 18bis dans le CPM 1870-05-27/30>")
        self.assertEqual(notes, [("AR", "1967-11-10/36", "26"), ("AR", "2020-06-26/12", "1"),
                                 ("AR", "2011-03-03/01", "222"), ("AR", "2011-03-03/01", "351"),
                                 ("L", "1980-12-15/30", "51bis"), ("CPM", "1870-05-27/30", "18bis")])
        self.assertEqual(tokens, 6)

    def test_reference_to_an_act_without_article_is_counted_apart(self):
        _, _, notes, tokens = notes_of("<Voir CN : 1947-08-29/30>", "<voir LC 1971-06-28/03>")
        self.assertEqual((notes, tokens), ([], 2))


class DossierCode(unittest.TestCase):
    def test_codes_are_distinct_and_never_a_numac(self):
        self.assertEqual(legalize.dossier_code("2000-07-20/71"), 200007200071)
        self.assertEqual(legalize.dossier_code("2025-12-19/B5"), 202512191000 + int("B5", 36))
        self.assertNotEqual(legalize.dossier_code("2025-12-19/0A"), legalize.dossier_code("2025-12-19/10"))
        self.assertGreater(legalize.dossier_code("1831-02-07/01"), 9999999999, "a NUMAC has ten digits")


class ParseFile(unittest.TestCase):
    def setUp(self):
        self.doc, self.dossier, self.notes, self.tokens = legalize.parse_file(text("1867060850"))

    def test_document_fields(self):
        d = self.doc
        self.assertEqual((d.source, d.sid, d.numac, d.type, d.date), ("justel", 1867060850, 1867060850, "loi", "1867-06-08"))
        self.assertTrue(d.federal and d.has_content and d.in_force)
        self.assertEqual(self.dossier, "1867-06-08/01")

    def test_articles_only_flat_in_file_order(self):
        got = [(n.sid, n.kind, n.label, n.parent) for n in self.doc.nodes]
        self.assertEqual(got, [(1, "article", "1", 0), (2, "article", "43bis", 0), (3, "article", "5.1.2", 0),
                               (4, "article", "120/1", 0), (5, "article", "43bis", 0),
                               (6, "article", "L1122-30", 0), (7, "article", "1:1", 0)])
        self.assertTrue(all(n.live and n.versions == () and n.cur == 0 for n in self.doc.nodes))

    def test_citations_one_for_each_note_with_a_dossier_number(self):
        self.assertEqual(self.notes, [("L", "2003-01-23/42", "62"), ("L", "2003-01-23/42", "3"),
                                      ("AR", "2000-07-20/71", "7"), ("L", "2003-01-23/42", "99"),
                                      ("DRW", "2025-12-19/B5", "2"), ("DRW", "2025-12-19/B5", "6")])

    def test_token_count_is_separate_from_the_citation_pattern(self):
        self.assertEqual(self.tokens, 6, "the title note and the old form without dossier number do not count")
        _, _, notes, tokens = legalize.parse_file(text("2003009042").replace(
            "Texte.", "<L 2003-01-23/42, 040; En vigueur : 13-03-2003>", 1))
        self.assertEqual((len(notes), tokens), (0, 1))

    def test_decree_is_not_federal_and_repealed_is_not_in_force(self):
        d = legalize.parse_file(text("2025205555"))[0]
        self.assertEqual((d.type, d.date, d.federal, d.in_force), ("decret", "2025-12-19", False, False))

    def test_missing_front_matter_raises(self):
        with self.assertRaises(legalize.LegalizeError):
            legalize.parse_file("# Titre\n\n##### Article 1. x\n")

    def test_incomplete_dossier_number_keeps_the_act_without_a_key(self):
        doc, dossier, _, _ = legalize.parse_file(text("2003009042").replace('"2003-01-23/42"', '"2003-01-23/"'))
        self.assertEqual((doc.sid, doc.date, dossier), (2003009042, "2003-01-23", None))

    def test_missing_dossier_number_raises(self):
        with self.assertRaises(legalize.LegalizeError):
            legalize.parse_file(text("2003009042").replace('dossier_number: "2003-01-23/42"\n', ""))

    def test_act_repealed_in_full_has_no_content(self):
        d = legalize.parse_file(text("2003009042").split("##### Article")[0] + "(Abrogé) <L 2005-02-13/31, art. 4, 002>\n")[0]
        self.assertEqual((d.nodes, d.has_content), ((), False))

    def test_directory_without_any_article_raises(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(legalize.LegalizeError):
            Path(d, "2003009042.md").write_text(text("2003009042").split("##### Article")[0], encoding="utf-8")
            legalize.load(Path(d), SNAP)


class Load(unittest.TestCase):
    def setUp(self):
        self.snap = legalize.load(FIX, SNAP)

    def test_documents_and_index(self):
        self.assertEqual([d.sid for d in self.snap.documents], [1867060850, 2003009042, 2025205555])
        self.assertEqual(self.snap.index, (1867060850, 2003009042, 2025205555, 200007200071),
                         "an act outside the copy is in the index, without data")
        self.assertEqual((self.snap.source, self.snap.date), ("justel", SNAP))

    def test_relations_resolve_by_dossier_number(self):
        got = [(r.rid, r.host, r.rtype_name, r.target, r.art, r.nr) for r in self.snap.art_rels]
        self.assertEqual(got, [(1, 1867060850, "L", 2003009042, 3, "62"),
                               (2, 1867060850, "L", 2003009042, 2, "3"),
                               (3, 1867060850, "AR", 200007200071, 0, "7"),
                               (4, 1867060850, "L", 2003009042, 0, "99"),
                               (5, 1867060850, "DRW", 2025205555, 1, "2"),
                               (6, 1867060850, "DRW", 2025205555, 2, "6")])
        self.assertTrue(all(r.host_ver == 0 and r.ver == 0 and r.rtype == 1 for r in self.snap.art_rels))

    def test_counts(self):
        s = self.snap
        self.assertEqual((s.not_fetched, s.source_art_rels, s.doc_rels), (1, 6, ()))
        self.assertEqual(legalize.repeated_labels(s), 1, "43bis twice in the Code pénal")

    def test_two_files_with_one_dossier_number_raise(self):
        with tempfile.TemporaryDirectory() as d:
            for f in FIX.glob("*.md"):
                shutil.copy(f, d)
            Path(d, "2003009043.md").write_text(text("2003009042").replace('"2003009042"', '"2003009043"'), encoding="utf-8")
            with self.assertRaises(legalize.LegalizeError) as e:
                legalize.load(Path(d), SNAP)
            self.assertIn("2003009043", str(e.exception))

    def test_empty_directory_raises(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(legalize.LegalizeError):
            legalize.load(Path(d), SNAP)

    def test_adapter_has_no_network_code(self):
        src = Path(legalize.__file__).read_text()
        for word in ("urllib", "http.client", "socket", "requests", "Fetcher"):
            self.assertNotIn(word, src)
