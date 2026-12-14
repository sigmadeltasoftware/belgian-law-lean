"""The guards: forbidden Lean constructs, count agreement, and the README numbers."""
import re
import tempfile
import json
import unittest
from pathlib import Path

from tests.leanutil import ROOT, copy_package
from tests.test_generate import hand_snapshot
from tools import check_counts, check_lean_source, generate, render_readme


class SourceCheck(unittest.TestCase):
    def check(self, text, name="BeLaw/C/C00000.lean"):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / name
            p.parent.mkdir(parents=True)
            p.write_text(text)
            return check_lean_source.problems(Path(d))

    def test_source_check_rejects_each_forbidden_word(self):
        cases = [("def n : Nat := by native_decide\n", "forbidden: native_decide"),
                 ("def n : Nat := sorry\n", "forbidden: sorry"),
                 ("axiom cheat : 1 = 2\n", "forbidden: axiom"),
                 ("import Mathlib\n", "outside the package: Mathlib"),
                 ("import Mathlib.Data.Nat.Basic\n", "outside the package: Mathlib.Data.Nat.Basic")]
        for bad, message in cases:
            with self.subTest(bad):
                found = self.check("import BeLaw.Basic\n" + bad)
                self.assertEqual(len(found), 1, found)
                self.assertIn(message, found[0])

    def test_source_check_rejects_a_foreign_import(self):
        self.assertTrue(self.check("import BeLaw.Basic\nimport Std.Data.HashMap\n"))

    def test_source_check_rejects_another_proof_method(self):
        self.assertTrue(self.check("import BeLaw.Basic\ntheorem t : 1 = 1 := by\n  rfl\n"))

    def test_words_in_comments_and_strings_are_not_code(self):
        text = ('import BeLaw.Basic\n/-! no sorry, no axiom /- nested native_decide -/ here -/\n'
                '-- sorry\ndef s : String := "sorry \\" axiom -- native_decide"\n')
        self.assertEqual(self.check(text), [])

    def test_source_check_accepts_basic(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d), with_test_lib=False)
            self.assertEqual(check_lean_source.problems(pkg), [])

    def test_source_check_accepts_generated_code(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            generate.write_all(hand_snapshot(), pkg, Path(d) / "r", block=4, docs_per_module=2)
            self.assertEqual(check_lean_source.problems(pkg), [])


class CountsCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pkg = copy_package(Path(self.tmp.name) / "p", with_test_lib=False)
        self.results = Path(self.tmp.name) / "r"
        generate.write_all(hand_snapshot(), self.pkg, self.results, block=4, docs_per_module=2)

    def tearDown(self):
        self.tmp.cleanup()

    def test_counts_check_accepts_generated_output(self):
        self.assertEqual(check_counts.problems(self.pkg, self.results, "test"), [])

    def test_counts_check_detects_dropped_relation(self):
        p = next(q for q in sorted((self.pkg / "BeLaw" / "Test" / "C").glob("*.lean")) if "⟨1, 6, 10," in q.read_text())
        p.write_text(re.sub(r"  ⟨1, 6, 10, \d+⟩,\n", "", p.read_text()))
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))

    def test_counts_check_detects_dropped_theorem(self):
        p = sorted((self.pkg / "BeLaw" / "Test" / "C").glob("*.lean"))[0]
        p.write_text(re.sub(r"theorem \w+_doc_faults_\d+ : .*?decide \+kernel\n", "", p.read_text(), flags=re.S))
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))

    def test_counts_check_detects_relation_lost_before_the_generator(self):
        import dataclasses
        snap = hand_snapshot()
        lost = dataclasses.replace(snap, doc_rels=snap.doc_rels[:-1], source_doc_rels=3, source_art_rels=11)
        generate.write_all(lost, self.pkg, self.results, block=4, docs_per_module=2)
        found = check_counts.problems(self.pkg, self.results, "test")
        self.assertTrue(any("source" in line for line in found), found)

    def test_counts_check_accepts_matching_source_totals(self):
        import dataclasses
        snap = dataclasses.replace(hand_snapshot(), source_doc_rels=3, source_art_rels=11)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertEqual(check_counts.problems(self.pkg, self.results, "test"), [])

    def test_counts_check_takes_references_without_article_into_account(self):
        import dataclasses, json
        snap = dataclasses.replace(hand_snapshot(), source_doc_rels=3, source_art_rels=13, source_without_article=2)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2, extra={"source_commit": "abc"})
        counts = json.loads((self.results / "counts.json").read_text())
        self.assertEqual((counts["source_without_article"], counts["source_commit"]), (2, "abc"))
        self.assertEqual(check_counts.problems(self.pkg, self.results, "test"), [])
        snap = dataclasses.replace(snap, source_without_article=1)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))

    def test_counts_check_takes_self_mirrors_into_account(self):
        import dataclasses, json
        snap = dataclasses.replace(hand_snapshot(), source_doc_rels=5, source_art_rels=11, self_mirrors=2)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertEqual(json.loads((self.results / "counts.json").read_text())["self_mirrors"], 2)
        self.assertEqual(check_counts.problems(self.pkg, self.results, "test"), [])
        snap = dataclasses.replace(snap, self_mirrors=1)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))

    def test_counts_check_takes_empty_rows_into_account(self):
        import dataclasses, json
        snap = dataclasses.replace(hand_snapshot(), source_doc_rels=6, source_art_rels=11, self_mirrors=2, empty_rows=1)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertEqual(json.loads((self.results / "counts.json").read_text())["empty_rows"], 1)
        self.assertEqual(check_counts.problems(self.pkg, self.results, "test"), [])
        snap = dataclasses.replace(snap, empty_rows=0)
        generate.write_all(snap, self.pkg, self.results, block=4, docs_per_module=2)
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))

    def test_generator_rejects_a_wrong_not_fetched_count(self):
        import dataclasses
        with self.assertRaises(ValueError):
            generate.write_all(dataclasses.replace(hand_snapshot(), not_fetched=0), self.pkg, self.results)

    def test_counts_check_detects_changed_fault_total(self):
        p = self.results / "counts.json"
        p.write_text(p.read_text().replace('"art_faults": 3', '"art_faults": 2'))
        self.assertTrue(check_counts.problems(self.pkg, self.results, "test"))


class Readme(unittest.TestCase):
    def test_render_plain_and_thousands(self):
        self.assertEqual(render_readme.render("a {{n}} b {{n|,}} c {{s}}", {"n": 1234567, "s": "x"}),
                         "a 1234567 b 1,234,567 c x")

    def test_render_unknown_key_raises(self):
        with self.assertRaises(KeyError):
            render_readme.render("{{nope}}", {"n": 1})

    def test_relation_type_table(self):
        types = {"doc_doc": {"1": {"name": "Wijzigt", "count": 1200}}, "ver_art": {"7": {"name": "Zie ook", "count": 3}}}
        values = render_readme.values({"relation_types": types, "n": 1}, {})
        self.assertIn("| document | document | 1 | Wijzigt | 1,200 |", values["relation_types_table"])
        self.assertIn("| article version | article | 7 | Zie ook | 3 |", values["relation_types_table"])

    def test_codex_scope_follows_the_data(self):
        full = render_readme.values({"documents_indexed": 40010, "documents_with_data": 40010}, {})["codex_scope"]
        part = render_readme.values({"documents_indexed": 40010, "documents_with_data": 200}, {})["codex_scope"]
        self.assertIn("The full Codex", full)
        self.assertIn("40,010", full)
        self.assertNotIn("slice is a breadth-first walk", full)
        self.assertIn("A slice, not the full Codex", part)
        self.assertIn("deep", full)
        self.assertIn("deep", part)

    def test_template_states_only_what_the_data_holds(self):
        """Each phrase here was false of the data of 2026-12-14 (final review)."""
        text = " ".join((ROOT / "tools" / "README.template.md").read_text().split())
        for false in ("No number is typed by hand", "The table counts each view that was downloaded",
                      "It holds the decrees and the orders of its government.",
                      "|,}} texts of the sitemap are not downloaded", "they show no text and no link",
                      "A relation is shown on the pages of both texts"):
            self.assertNotIn(false, text)
        for true in ("No count is typed by hand", "{{self_mirrors|,}} second views",
                     "federal texts", "court", "normative texts of the sitemap are not downloaded",
                     "circular", "The Codex cache holds", "open data of the Vlaamse Codex, on a copy of Justel and on Gallilex"):
            self.assertIn(true, text)
        full = render_readme.values({"documents_indexed": 1, "documents_with_data": 1}, {})["codex_scope"]
        self.assertNotIn("is thus not in the data", full)
        self.assertIn("only for the documents of\n  the `deep` list", full)

    def test_hand_check_text_shows_only_for_the_faults_it_checked(self):
        record = {"faults": [[1, 2], [3, 4]], "text": "Checked: both targets are new."}
        self.assertEqual(render_readme.hand_check({(3, 4), (1, 2)}, record), "Checked: both targets are new.")
        other = render_readme.hand_check({(1, 2), (5, 6)}, record)
        self.assertNotIn("Checked", other)
        self.assertIn("2 document faults of this run are not checked by hand", other)
        self.assertIn("not checked by hand", render_readme.hand_check({(1, 2)}, None))
        self.assertEqual(render_readme.hand_check(set(), None), "This run reported no document fault.")

    def test_fault_pairs_read_the_document_faults(self):
        import gzip, tempfile
        with tempfile.TemporaryDirectory() as d:
            with gzip.open(Path(d) / "faults.csv.gz", "wt") as z:
                z.write("class,rid,host,host_ver,rtype,target,art,ver,nr\n"
                        "doc_faults,9,1,0,6,2,,,\nart_faults,8,3,0,5,4,7,7,1\n")
            self.assertEqual(render_readme.fault_pairs(Path(d)), {(1, 2)})

    def test_rates_and_hand_checks_are_not_template_text(self):
        text = " ".join((ROOT / "tools" / "README.template.md").read_text().split())
        for fixed in ("10 seconds", "one request for each second", "four weeks", "The full run reported",
                      "The faults were read by hand"):
            self.assertNotIn(fixed, text)
        for key in ("{{codex_hand_check}}", "{{gallilex_hand_check}}", "{{codex_interval}}", "{{gallilex_interval}}"):
            self.assertIn(key, text)
        checks = json.loads((ROOT / "docs" / "hand-checks.json").read_text())
        self.assertEqual(set(checks), {"codex", "gallilex"})

    def test_justel_keys_have_prefix(self):
        values = render_readme.values({"n": 1}, {}, {"justel": {"art_rels": 7, "relation_types": {}}})
        self.assertEqual(values["justel_art_rels"], 7)
        self.assertEqual(values["n"], 1)
        self.assertNotIn("justel_relation_types", values)

    def test_generated_justel_package_builds(self):
        from tests.leanutil import lake_build
        from tools.sources import justel
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            snap = justel.load(ROOT / "tests" / "fixtures" / "justel", "2026-12-10")
            counts = generate.write_all(snap, pkg, Path(d) / "r")
            self.assertEqual((counts["art_rels"], counts["art_faults"], counts["art_rels_target_not_fetched"]), (1, 0, 24))
            self.assertEqual(check_counts.problems(pkg, Path(d) / "r", "justel"), [])
            self.assertEqual(check_lean_source.problems(pkg), [])
            r = lake_build("BeLaw", pkg)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_justel_fault_is_proved(self):
        from tests.leanutil import lake_build
        from tools.sources import justel
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "html"
            src.mkdir()
            for p in (ROOT / "tests" / "fixtures" / "justel").glob("*.html"):
                text = p.read_text(encoding="iso-8859-1")
                (src / p.name).write_text(text.replace("art. 87, 109", "art. 88, 109"), encoding="iso-8859-1")
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            counts = generate.write_all(justel.load(src, "2026-12-10"), pkg, Path(d) / "r")
            self.assertEqual((counts["art_rels"], counts["art_faults"]), (1, 1))
            r = lake_build("BeLaw", pkg)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_generated_legalize_package_builds(self):
        from tests.leanutil import lake_build
        from tools.sources import legalize
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            snap = legalize.load(ROOT / "tests" / "fixtures" / "legalize", "2026-12-09")
            counts = generate.write_all(snap, pkg, Path(d) / "r")
            self.assertEqual((counts["art_rels"], counts["art_faults"], counts["art_rels_target_not_fetched"]), (5, 1, 1))
            self.assertEqual(check_counts.problems(pkg, Path(d) / "r", "justel"), [])
            self.assertEqual(check_lean_source.problems(pkg), [])
            r = lake_build("BeLaw", pkg)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_generated_gallilex_package_builds(self):
        from tests.leanutil import lake_build
        from tests.test_gallilex import FakeText, tiny
        from tools.sources import gallilex
        sm = {"textes-normatifs": [5, 8, 9], "circulaires": [7]}
        pages = {gallilex.act_url(5): tiny(5, [("Modifie", [("circulaires", 7), ("textes-normatifs", 8)]),
                                               ("Textes connexes", [("textes-normatifs", 404)])]),
                 gallilex.act_url(8): tiny(8, [("Est modifié par", [("textes-normatifs", 5)])])}
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            counts = generate.write_all(gallilex.load(FakeText(pages), sm, "2026-12-11"), pkg, Path(d) / "r")
            self.assertEqual((counts["doc_rels"], counts["doc_faults"], counts["documents_with_data"]), (4, 1, 2))
            self.assertEqual(check_counts.problems(pkg, Path(d) / "r", "gallilex"), [])
            self.assertEqual(check_lean_source.problems(pkg), [])
            r = lake_build("BeLaw", pkg)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_template_has_no_digit_run_outside_placeholders(self):
        text = (ROOT / "tools" / "README.template.md").read_text()
        text = re.sub(r"\{\{.*?\}\}", "", text)
        text = re.sub(r"https?://\S+", "", text)
        text = re.sub(r"`[^`\n]*`", "", text)
        text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", text)
        months = "January|February|March|April|May|June|July|August|September|October|November|December"
        text = re.sub(rf"\b\d{{1,2}} (?:{months}) \d{{4}}\b", "", text)   # the date in the name of an act
        self.assertEqual(re.findall(r"\d{3,}", text), [])

    def test_template_renders_with_generated_counts(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = copy_package(Path(d) / "p", with_test_lib=False)
            counts = generate.write_all(hand_snapshot(), pkg, Path(d) / "r", block=4, docs_per_module=2)
            build = {"build_seconds": 12, "cached_replies": 34, "lean_version": "4.36.0"}
            justel_counts = dict(counts, snapshot_date="2026-12-10", source_commit="8092d7344a39",
                                 repeated_labels=3, cited_plain_lines=2, source_copy_documents=2,
                                 refli_documents=1, refli_restored_relations=1,
                                 refli_restored_article_matches=1, unresolved_cited_dossiers=1,
                                 reviewed_correction_relations=1)
            refli_counts = dict(counts, mirror_index_pages=1, matched_codex_numacs=1,
                                verified_dossiers=1, documents_with_articles=1, archive_records=1,
                                archive_unidentified=0, archive_revision="test-revision")
            out = render_readme.render((ROOT / "tools" / "README.template.md").read_text(),
                                       render_readme.values(counts, build, {"justel": justel_counts,
                                                                            "gallilex": dict(counts, texts_not_downloaded=0),
                                                                            "refli": refli_counts},
                                                    {"codex": "checked", "gallilex": "checked"}))
            justel = out.split("## Justel")[1].split("\n## ")[0]
            self.assertIn("legalize-be", justel)
            self.assertIn("8092d7344a39", justel, "the commit of the copy")
            self.assertIn("amending articles", justel, "the README explains the art_faults class of Justel")
            self.assertIn("plain line", justel, "the README names the entries that come from the copy")
            self.assertIn("0 restored relations still awaiting a verified provision", justel)
            self.assertIn("**0** to an article range", justel)
            with_range = dict(justel_counts, refli_restored_relations=2, refli_restored_article_ranges=1)
            range_values = render_readme.values(counts, build, {"justel": with_range})
            self.assertEqual(range_values["justel_refli_unmatched_article_relations"], 0)
            self.assertNotIn("cannot tell", justel)
            gallilex = out.split("## Gallilex")[1].split("\n## ")[0]
            self.assertIn("10 seconds", gallilex)
            self.assertIn("PDF", gallilex, "the README says that the text is not in Lean")
            self.assertIn("does not search", out.split("## What it does not prove")[1].split("\n## ")[0])
            self.assertNotIn("{{", out)
            self.assertIn("not an official version", out.split("\n## ")[0])
            self.assertIn("https://codex.vlaanderen.be", out.split("\n## ")[0])


if __name__ == "__main__":
    unittest.main()
