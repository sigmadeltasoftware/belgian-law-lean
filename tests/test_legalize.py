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
    def test_numeric_ranges_require_every_distinct_member(self):
        from dataclasses import replace

        from tools.records import ArtRelation, Node
        from tools.sources.legalize import verified_article_ranges
        from tools.sources.refli import Entry

        citation = ArtRelation(1, 42, 0, 7, "L", 2024000001, 0, 0, "1-3")
        document = Entry("2024000001", "2024-01-01", "Law", "", articles=("1", "2", "3")).document()
        found, = verified_article_ranges([citation], [document])
        self.assertEqual(found[0], citation)
        self.assertEqual([node.label for node in found[1]], ["1", "2", "3"])
        self.assertEqual(verified_article_ranges([citation], [replace(document, nodes=document.nodes[::2])]), [])
        self.assertEqual(verified_article_ranges([citation], [
            replace(document, nodes=document.nodes + (Node(4, "article", "2bis", 0, True, (), 0),))
        ]), [])
        self.assertEqual(verified_article_ranges([citation], [
            replace(document, nodes=document.nodes + (Node(4, "article", "2", 0, True, (), 0),))
        ]), [])

    def test_one_form_for_headings_and_citations(self):
        cases = {"1er.": "1", "1er": "1", "33bis.": "33bis", "120/1..": "120/1", "5.1.2.": "5.1.2",
                 "L1122-30.": "L1122-30", "1:1.": "1:1", "2 et 6": "2", "6, 1°": "6", "25 1°": "25",
                 "12_DROIT_FUTUR.": "12_DROIT_FUTUR", "10er": "10",
                 "Art. 4.3.0.0.7": "4.3.0.0.7", "Article 5": "5", "Art.4": "Art.4"}
        for raw, want in cases.items():
            self.assertEqual(legalize.norm_label(raw), want, raw)


class DoubledArticleWord(unittest.TestCase):
    def test_note_with_art_art_cites_the_number(self):
        """The real form in 1995036290.md (18 notes): the source repeats the article word."""
        _, _, notes, _ = notes_of("<Abrogé par CFF [2013-12-13/06], art. Art. 4.3.0.0.7, 022; En vigueur : 01-01-2014>")
        self.assertEqual([(c, nr) for _, c, nr in notes], [("2013-12-13/06", "4.3.0.0.7")])


def notes_of(*notes):
    body = "".join(f"##### Article {i}. Texte {n}\n\n" for i, n in enumerate(notes, 1))
    return legalize.parse_file(text("2003009042").split("##### Article")[0] + body)


class NoteForms(unittest.TestCase):
    def test_amended_article_phrase_does_not_hide_the_explicit_reference(self):
        _, _, notes, tokens = notes_of(
            "<L [2013-12-21/22](https://x), art. 65, 006; En vigueur : 10-01-2014, "
            "mais l'entrée en vigueur de l'article modifié est fixée au 01-01-2015 et 01-01-2016 : "
            "voir art. 11, 1° et 2° de l'AR [2014-08-04/15](https://x)>")
        self.assertEqual(notes, [("L", "2013-12-21/22", "65"), ("AR", "2014-08-04/15", "11")])
        self.assertEqual(tokens, 2)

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

    def test_reversed_form_does_not_join_across_a_citation(self):
        _, _, notes, tokens = notes_of(
            "<L [2003-05-22/42](https://x), art. 10, 003; En vigueur : 01-06-2003 (voir art. 6 de L [2011-12-28/01](https://x))>")
        self.assertEqual(notes, [("L", "2003-05-22/42", "10"), ("L", "2011-12-28/01", "6")])

    def test_one_dossier_number_gives_at_most_one_relation(self):
        _, _, notes, tokens = notes_of(
            "<AR 1999-01-01/01, art. 14, 002; compte tenu de l'AR 1994-11-21/33, art. 3>")
        self.assertEqual(notes, [("AR", "1999-01-01/01", "14"), ("AR", "1994-11-21/33", "3")])
        self.assertEqual(tokens, 2)
        _, _, notes, tokens = notes_of("<AR 1999-01-01/01, art. 14, compte tenu de l'AR 1994-11-21/33, art. 3>")
        self.assertEqual(notes, [("AR", "1999-01-01/01", "14"), ("AR", "1994-11-21/33", "3")],
                         "both patterns match 1994-11-21/33; it gives one relation")

    def test_plural_articles_and_space_before_period(self):
        _, _, notes, _ = notes_of("<Disposition modificative des articles 27 et 28 de la L 1935-06-15/01>",
                                  "<L 1997-05-06/38, art . 30, 014; En vigueur : 01-01-1998>")
        self.assertEqual(notes, [("L", "1935-06-15/01", "27"), ("L", "1997-05-06/38", "30")])

    def test_note_without_closing_bracket_counts(self):
        _, _, notes, tokens = notes_of("(NOTE : Confirmé par <L 2005-01-12/39, art. 169, 1°; En vigueur : 01-01-2005)")
        self.assertEqual((notes, tokens), ([("L", "2005-01-12/39", "169")], 1))

    def test_note_without_article_number_is_no_relation(self):
        _, _, notes, tokens = notes_of("<L 2003-08-05/32, art. , 044; **En vigueur :** 07-08-2003>")
        self.assertEqual((notes, tokens), ([], 1))

    def test_reference_to_an_act_without_article_is_counted_apart(self):
        _, _, notes, tokens = notes_of("<Voir CN : 1947-08-29/30>", "<voir LC 1971-06-28/03>")
        self.assertEqual((notes, tokens), ([], 2))


class DossierCode(unittest.TestCase):
    def test_codes_are_distinct_and_never_a_numac(self):
        self.assertEqual(legalize.dossier_code("2000-07-20/71"), 200007200071)
        self.assertEqual(legalize.dossier_code("2025-12-19/B5"), 202512191000 + int("B5", 36))
        self.assertNotEqual(legalize.dossier_code("2025-12-19/0A"), legalize.dossier_code("2025-12-19/10"))
        self.assertGreater(legalize.dossier_code("1831-02-07/01"), 9999999999, "a NUMAC has ten digits")

    def test_sequence_that_can_collide_raises(self):
        for seq in ("A", "ABC"):
            with self.assertRaises(legalize.LegalizeError, msg=seq):
                legalize.dossier_code(f"2025-12-19/{seq}")
        self.assertEqual(legalize.dossier_code("2025-12-19/5"), legalize.dossier_code("2025-12-19/05"),
                         "one digit and the same digit with a zero are one dossier number")

    def test_error_in_a_file_names_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            for f in FIX.glob("*.md"):
                shutil.copy(f, d)
            p = Path(d, "1867060850.md")
            p.write_text(p.read_text(encoding="utf-8").replace("2025-12-19/B5", "2025-12-19/ABC"), encoding="utf-8")
            with self.assertRaises(legalize.LegalizeError) as e:
                legalize.load(Path(d), SNAP)
            self.assertIn("1867060850.md", str(e.exception))
            shutil.copy(FIX / "1867060850.md", d)
            Path(d, "2025205555.md").write_bytes(b"\xff\xfe")
            with self.assertRaises(legalize.LegalizeError) as e:
                legalize.load(Path(d), SNAP)
            self.assertIn("2025205555.md", str(e.exception))

    def test_main_refuses_a_copy_that_is_not_a_git_clone(self):
        with tempfile.TemporaryDirectory() as d:
            for f in FIX.glob("*.md"):
                shutil.copy(f, d)
            self.assertEqual(legalize.main(["--dir", d, "--date", SNAP, "--out", d, "--results", d]), 1)


def git(*args, cwd):
    """Git with an isolated environment: no global or system config of the user."""
    import os, subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE="2026-11-30T12:00:00Z",
               GIT_COMMITTER_DATE="2026-11-30T12:00:00Z")
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


class CopyCommit(unittest.TestCase):
    def test_copy_inside_another_repository_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            git("init", "-q", cwd=d)
            git("commit", "-q", "--allow-empty", "-m", "parent", cwd=d)
            be = Path(d) / "cache" / "legalize-be" / "be"
            be.mkdir(parents=True)
            for f in FIX.glob("*.md"):
                shutil.copy(f, be)
            self.assertIsNone(legalize.copy_commit(be.parent))
            self.assertEqual(legalize.main(["--dir", str(be), "--out", d, "--results", d]), 1)

    def test_clone_gives_its_commit_and_date(self):
        with tempfile.TemporaryDirectory() as d:
            be = Path(d) / "be"
            be.mkdir()
            shutil.copy(FIX / "1867060850.md", be)
            git("init", "-q", cwd=d)
            git("add", ".", cwd=d)
            git("commit", "-q", "-m", "copy", cwd=d)
            commit, date = legalize.copy_commit(Path(d))
            self.assertEqual((len(commit), date), (40, "2026-11-30"))


class ParseFile(unittest.TestCase):
    def setUp(self):
        self.doc, self.dossier, self.notes, self.tokens = legalize.parse_file(text("1867060850"))

    def test_document_fields(self):
        d = self.doc
        self.assertEqual((d.source, d.sid, d.numac, d.type, d.date), ("justel", 1867060850, 1867060850, "loi", "1867-06-08"))
        self.assertTrue(d.federal and d.has_content and d.in_force)
        self.assertEqual(self.dossier, "1867-06-08/01")

    def test_article_heading_of_any_level_and_plain_lines_counted_apart(self):
        doc = legalize.parse_file(text("2003009042") + "\n## Art. 47/1. Texte.\n\nArticle 99. Texte en ligne.\n")[0]
        self.assertEqual([n.label for n in doc.nodes], ["1", "3", "62", "47/1"])
        self.assertEqual(legalize.plain_labels(text("2003009042") + "\nArticle 99. Texte.\nArticle 3. x\n"), {"99", "3"})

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
        self.assertTrue(all(r.host_ver == 0 and r.ver == 0 for r in self.snap.art_rels))
        self.assertEqual({(r.rtype_name, r.rtype) for r in self.snap.art_rels},
                         {(k, legalize.kind_id(k)) for k in ("AR", "DRW", "L")},
                         "the type id of a kind does not depend on the other kinds of the copy")

    def test_kind_id_is_fixed_and_keeps_case(self):
        self.assertEqual((legalize.kind_id("L"), legalize.kind_id("AR")), (21, 10 * 62 + 27))
        ids = {legalize.kind_id(k) for k in ("CCOM", "CCom", "DCFL", "DCFl", "CJUD", "Cjud", "AR114", "ARN")}
        self.assertEqual(len(ids), 8, "kinds that differ only in case get two ids")

    def test_faults_on_a_plain_line_are_counted(self):
        with tempfile.TemporaryDirectory() as d:
            for f in FIX.glob("*.md"):
                shutil.copy(f, d)
            p = Path(d, "2003009042.md")
            p.write_text(p.read_text(encoding="utf-8") + "\nArticle 99. Texte en ligne.\n", encoding="utf-8")
            s = legalize.load(Path(d), SNAP)
            self.assertEqual(legalize.cited_plain_lines(s, Path(d)), 1, "art. 99 of 2003-01-23/42 is a plain line")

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
