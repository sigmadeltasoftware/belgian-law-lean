"""The generator: positions, escaping, expected fault lists, and a true kernel build."""
import csv
import gzip
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from tests.leanutil import copy_package, lake_build
from tools import generate
from tools.records import ArtRelation, DocRelation, Document, Node, Snapshot


def reference_at(tree, code):
    """A Python copy of `T.at`. A tree is None or (left, value, right)."""
    while tree is not None:
        left, value, right = tree
        if code == 0:
            return None
        if code == 1:
            return value
        tree, code = (left, code // 2) if code % 2 == 0 else (right, code // 2)
    return None


def hand_snapshot():
    nodes = (
        Node(100, "heading", 'TITEL "I" \\ a\nb\tc', 0, True, (), 0),
        Node(101, "article", "1.", 1, True, (1001, 1002), 1002),
        Node(102, "article", "2.", 1, False, (1003,), 0),
        Node(103, "article", "3.", 0, True, (1004,), 1004),
    )
    docs = (
        Document("test", 20, 2000000020, "Decreet", "t", "2009-05-08", False, True, True, nodes),
        Document("test", 30, 0, "Wet", "t", "1967-10-10", True, False, True, ()),
        Document("test", 50, 0, "Decreet", "t", "2001-01-01", False, True, False, ()),
    )
    doc_rels = (
        DocRelation(1, 20, 0, 6, "Gewijzigd bij", 10),
        DocRelation(2, 20, 0, 6, "Gewijzigd bij", 99),
        DocRelation(3, 20, 1002, 1, "Wijzigt", 30),
    )
    art_rels = (
        ArtRelation(11, 30, 0, 5, "Zie ook", 20, 101, 1002, "1."),
        ArtRelation(12, 30, 0, 5, "Zie ook", 99, 101, 1002, "1."),
        ArtRelation(13, 20, 0, 5, "Zie ook", 30, 5, 6, "1."),
        ArtRelation(14, 30, 0, 5, "Zie ook", 20, 999, 1002, "1."),
        ArtRelation(15, 30, 0, 5, "Zie ook", 20, 100, 0, "x"),
        ArtRelation(16, 30, 0, 5, "Zie ook", 20, 101, 1002, "1bis."),
        ArtRelation(17, 30, 0, 5, "Zie ook", 20, 102, 1003, "2."),
        ArtRelation(18, 30, 555, 7, "Zie ook", 20, 101, 1001, "1."),
        ArtRelation(19, 20, 0, 5, "Zie ook", 40, 1, 2, "1."),
        ArtRelation(20, 20, 0, 5, "Zie ook", 50, 1, 2, "1."),
        ArtRelation(21, 30, 0, 5, "Zie ook", 20, 101, 1002, ""),
    )
    return Snapshot("test", "2026-12-09", (10, 20, 30, 40, 50), docs, doc_rels, art_rels, 1)


EXPECTED = {
    "doc_faults": [2], "art_doc_faults": [12], "art_no_content": [13], "art_faults": [14, 15, 20],
    "art_nr_faults": [16], "art_not_live": [17], "art_old_ver": [18],
}


class Pure(unittest.TestCase):
    def test_heap_code_matches_reference_lookup(self):
        for n in range(1, 41):
            tree = generate.build_tree(list(range(n)))
            codes = [generate.heap_code(i, n) for i in range(n)]
            self.assertEqual(len(set(codes)), n)
            for i in range(n):
                self.assertEqual(reference_at(tree, codes[i]), i, f"n={n} i={i}")
            self.assertIsNone(reference_at(tree, 0))

    def test_lean_str_escapes(self):
        self.assertEqual(generate.lean_str('a"b'), '"a\\"b"')
        self.assertEqual(generate.lean_str("a\\b"), '"a\\\\b"')
        self.assertEqual(generate.lean_str("a\nb"), '"a\\nb"')
        self.assertEqual(generate.lean_str("a\tb"), '"a\\tb"')
        self.assertEqual(generate.lean_str("a\x01b"), '"a\\x01b"')
        self.assertEqual(generate.lean_str("é§"), '"é§"')

    def test_tree_defs_keeps_the_shape_of_lean_tree(self):
        items = [str(i) for i in range(300)]
        defs, top = generate.tree_defs("t", "Nat", items, chunk=16)
        names = dict(re.findall(r"def (\w+) : T Nat :=\n  (.*)\n", defs))
        self.assertGreater(len(names), 10)

        def expand(term):
            return re.sub(r"\bt_\d+_\d+\b", lambda m: "(" + expand(names[m.group(0)]) + ")", term)
        self.assertEqual(expand(top), generate.lean_tree(items))

    def test_tree_defs_of_a_small_tree_has_no_definitions(self):
        self.assertEqual(generate.tree_defs("t", "Nat", ["1", "2", "3"]), ("", generate.lean_tree(["1", "2", "3"])))

    def test_lean_tree_of_nothing_is_leaf(self):
        self.assertEqual(generate.lean_tree([]), ".leaf")

    def test_classify_seeded_faults(self):
        got = generate.classify(hand_snapshot())
        self.assertEqual({k: [r.rid for r in v] for k, v in got.items()}, EXPECTED)


class Written(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pkg = copy_package(Path(self.tmp.name) / "pkg", with_test_lib=False)
        self.results = Path(self.tmp.name) / "results"
        self.counts = generate.write_all(hand_snapshot(), self.pkg, self.results, block=4, docs_per_module=2)

    def tearDown(self):
        self.tmp.cleanup()

    def lean_text(self):
        return "\n".join(p.read_text() for p in sorted((self.pkg / "BeLaw" / "Test").rglob("*.lean")))

    def test_missing_target_gets_position_zero_and_is_listed(self):
        text = self.lean_text()
        self.assertIn("⟨2, 6, 99, 0⟩", text)
        self.assertRegex(text, r"docFaults index \w+ = \[2\]")

    def test_empty_document_renders_leaf(self):
        self.assertRegex(self.lean_text(), r"def d50 : Doc := ⟨50, 0, \"Decreet\", \"2001-01-01\", false, true, false,\s*\.leaf⟩")

    def test_relation_to_document_without_data_is_not_emitted(self):
        self.assertNotIn("⟨19,", self.lean_text())
        self.assertEqual(self.counts["art_rels_target_not_fetched"], 1)

    def test_counts_agree_with_snapshot(self):
        c = self.counts
        self.assertEqual(c["documents_indexed"], 5)
        self.assertEqual(c["documents_with_data"], 3)
        self.assertEqual((c["nodes"], c["articles"], c["articles_live"]), (4, 3, 2))
        self.assertEqual(c["doc_rels"], 3)
        self.assertEqual(c["art_rels"], 10)
        self.assertEqual({k: c[k] for k in EXPECTED}, {k: len(v) for k, v in EXPECTED.items()})
        self.assertEqual(c["relation_types"]["doc_doc"]["6"], {"name": "Gewijzigd bij", "count": 2})
        self.assertEqual(c["relation_types"]["ver_doc"]["1"], {"name": "Wijzigt", "count": 1})
        self.assertEqual(c["relation_types"]["ver_art"]["7"], {"name": "Zie ook", "count": 1})
        self.assertEqual(c["relation_types"]["doc_art"]["5"]["count"], 10, "also the relation that is not emitted")
        self.assertEqual(json.loads((self.results / "counts.json").read_text()), c)
        text = self.lean_text()
        self.assertEqual(len(re.findall(r"^  ⟨\d+, \d+, \d+, \d+⟩[,\]]$", text, re.M)), c["doc_rels"])
        self.assertEqual(len(re.findall(r"^theorem ", text, re.M)), c["theorems"])

    def test_blocks_hold_at_most_block_relations(self):
        rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(self.results / "theorems.csv.gz"), "utf-8")))
        self.assertEqual(len(rows), self.counts["theorems"])
        self.assertTrue(all(int(r["relations"]) <= 4 for r in rows))
        self.assertEqual(sum(int(r["relations"]) for r in rows if r["check"] == "art_faults"), 10)
        self.assertEqual(sum(int(r["faults"]) for r in rows if r["check"] == "art_faults"), 3)

    def test_faults_csv_lists_each_case(self):
        rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(self.results / "faults.csv.gz"), "utf-8")))
        self.assertEqual(sorted((r["class"], int(r["rid"])) for r in rows),
                         sorted((k, rid) for k, v in EXPECTED.items() for rid in v))
        row = next(r for r in rows if r["rid"] == "18")
        self.assertEqual((row["host"], row["host_ver"], row["target"], row["art"], row["ver"], row["nr"]),
                         ("30", "555", "20", "101", "1001", "1."))

    def test_output_is_the_same_on_a_second_run(self):
        before = {p.name: p.read_bytes() for p in self.results.iterdir()}
        text = self.lean_text()
        generate.write_all(hand_snapshot(), self.pkg, self.results, block=4, docs_per_module=2)
        self.assertEqual({p.name: p.read_bytes() for p in self.results.iterdir()}, before)
        self.assertEqual(self.lean_text(), text)

    def test_stale_generated_modules_are_removed(self):
        stale = self.pkg / "BeLaw" / "Test" / "C" / "C99999.lean"
        stale.write_text("theorem stale : True := trivial\n")
        generate.write_all(hand_snapshot(), self.pkg, self.results, block=4, docs_per_module=2)
        self.assertFalse(stale.exists())

    def test_two_sources_live_side_by_side(self):
        import dataclasses
        other = dataclasses.replace(hand_snapshot(), source="other", index=(20, 30), doc_rels=(), art_rels=(), not_fetched=0)
        generate.write_all(other, self.pkg, Path(self.tmp.name) / "results-other", block=4, docs_per_module=2)
        self.assertTrue((self.pkg / "BeLaw" / "Test" / "Index.lean").exists())
        self.assertTrue((self.pkg / "BeLaw" / "Other" / "Index.lean").exists())
        root = (self.pkg / "BeLaw.lean").read_text()
        self.assertIn("import BeLaw.Test.Index", root)
        self.assertIn("import BeLaw.Other.Index", root)
        self.assertIn("import BeLaw.Test.C.C00000", root)
        r = lake_build("BeLaw", self.pkg)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_large_index_and_large_document_build(self):
        """The true index has 40,010 ids, and one document can have 1,000 nodes."""
        import dataclasses
        nodes = tuple(Node(i + 1, "article", f"{i + 1}.", 0, True, (9000 + i,), 9000 + i) for i in range(1500))
        big = Document("test", 20, 0, "Decreet", "t", "2009-05-08", False, True, True, nodes)
        snap = dataclasses.replace(
            hand_snapshot(), index=tuple(range(10, 40010)), documents=(big,), doc_rels=(DocRelation(1, 20, 0, 6, "x", 39999),),
            art_rels=(ArtRelation(11, 30, 0, 5, "Zie ook", 20, 1500, 10499, "1500."),
                      ArtRelation(12, 30, 0, 5, "Zie ook", 20, 7777, 1, "1."),), not_fetched=0)
        counts = generate.write_all(snap, self.pkg, self.results)
        self.assertEqual((counts["doc_faults"], counts["art_faults"], counts["art_old_ver"]), (0, 1, 0))
        r = lake_build("BeLaw", self.pkg)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1500:])

    def test_generated_package_builds(self):
        r = lake_build("BeLaw", self.pkg)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_generated_mutation_fails(self):
        files = sorted((self.pkg / "BeLaw" / "Test" / "C").glob("*.lean"))
        target = next(p for p in files if re.search(r"artFaults index \w+ = \[14\]", p.read_text()))
        target.write_text(re.sub(r"(artFaults index \w+ = )\[14\]", r"\1[]", target.read_text()))
        r = lake_build("BeLaw", self.pkg)
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
