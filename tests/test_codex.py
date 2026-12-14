"""The Codex adapter. All replies come from fixtures; no test calls the network."""
import json
import unittest
from pathlib import Path

from tools.fetch import FetchError
from tools.sources import codex

FIX = Path(__file__).parent / "fixtures" / "codex"
SNAP = "2026-12-09"


def fx(name):
    return json.loads((FIX / name).read_text())


class FakeFetcher:
    """Answers from a dict of URL → payload and records each URL."""

    def __init__(self, replies):
        self.replies = replies
        self.urls = []

    def get_json(self, url):
        self.urls.append(url)
        if url not in self.replies:
            raise FetchError(url)
        return self.replies[url]


def page(items, total=None):
    return {"TotaalAantal": len(items) if total is None else total, "ResultatenLijst": items}


class InForce(unittest.TestCase):
    def test_in_force_boundaries(self):
        self.assertTrue(codex.in_force(None, None, SNAP))
        self.assertTrue(codex.in_force("2026-12-09T00:00:00", None, SNAP), "a start on the snapshot date is in force")
        self.assertFalse(codex.in_force("2026-12-10T00:00:00", None, SNAP))
        self.assertFalse(codex.in_force("3000-01-01T00:00:00", None, SNAP))
        self.assertFalse(codex.in_force(None, "2026-12-09T00:00:00", SNAP), "an end on the snapshot date is not in force")
        self.assertTrue(codex.in_force(None, "2026-12-10T00:00:00", SNAP))
        self.assertTrue(codex.in_force("2011-01-01T00:00:00", "2030-01-01T00:00:00", SNAP))


class ParseDocument(unittest.TestCase):
    def setUp(self):
        self.doc = codex.parse_document(fx("full_1018092.json"), SNAP)

    def test_document_fields(self):
        d = self.doc
        self.assertEqual((d.source, d.sid, d.type, d.date), ("codex", 1018092, "Decreet", "2009-05-08"))
        self.assertEqual(d.numac, 2009035580)
        self.assertFalse(d.federal)
        self.assertTrue(d.has_content)
        self.assertTrue(d.in_force)

    def test_reviewed_numac_requires_the_same_codex_document(self):
        from dataclasses import replace

        full = fx("full_1018092.json")
        document = full["Document"]
        row = codex.GazetteLink(1018092, 2009035580, 2009035581, self.doc.date, document["Opschrift"])
        self.assertEqual(codex.parse_document(full, SNAP, {row.identifier: row}).numac, 2009035581)
        with self.assertRaisesRegex(ValueError, "identity"):
            codex.parse_document(full, SNAP, {row.identifier: replace(row, title="Een ander decreet")})

    def test_parse_document_tree_parents(self):
        got = [(n.kind, n.sid, n.label, n.parent) for n in self.doc.nodes]
        self.assertEqual(got, [
            ("heading", 1045597, "TITEL I. ALGEMENE BEPALINGEN", 0),
            ("article", 1111457, "1.1.1", 1),
            ("article", 1111458, "1.1.2", 1),
            ("heading", 1045599, "TITEL III. INSTELLINGEN", 0),
            ("heading", 1045600, "HOOFDSTUK 1. De Vlaamse Regulator van de Elektriciteits- en Gasmarkt", 4),
            ("heading", 1045601, "Afdeling I. Oprichting", 5),
            ("article", 1111461, "3.1.1", 6),
            ("article", 1340656, "4.1.11/9", 0),
        ])

    def test_article_cur_is_version_in_force(self):
        a = self.doc.nodes[1]
        self.assertEqual((a.versions, a.cur, a.live), ((1135858,), 1135858, True))

    def test_article_without_live_version(self):
        a = self.doc.nodes[7]
        self.assertEqual((a.versions, a.cur, a.live), ((), 0, False))

    def test_version_that_starts_after_the_snapshot_is_not_cur(self):
        a = codex.parse_document(fx("full_1018092.json"), "2026-05-06").nodes[2]
        self.assertEqual((a.versions, a.cur, a.live), ((1542356,), 0, False))

    def test_heading_is_live_and_has_no_versions(self):
        h = self.doc.nodes[0]
        self.assertEqual((h.live, h.versions, h.cur), (True, (), 0))

    def test_empty_structure_gives_no_nodes(self):
        d = codex.parse_document(fx("full_empty.json"), SNAP)
        self.assertEqual(d.nodes, ())
        self.assertFalse(d.has_content)
        self.assertEqual(d.sid, 1006784)

    def test_missing_contents_table_gives_no_nodes(self):
        full = fx("full_empty.json")
        full["Inhoudstafel"] = None
        self.assertEqual(codex.parse_document(full, SNAP).nodes, ())

    def test_missing_numac_is_zero(self):
        full = fx("full_empty.json")
        full["Document"]["Numac"] = None
        self.assertEqual(codex.parse_document(full, SNAP).numac, 0)


class Numbers(unittest.TestCase):
    def test_one_trailing_period_is_dropped(self):
        self.assertEqual(codex.article_number("10."), "10")
        self.assertEqual(codex.article_number("10"), "10")
        self.assertEqual(codex.article_number(" 4.1.11/9. "), "4.1.11/9")
        self.assertEqual(codex.article_number("1.."), "1.")
        self.assertEqual(codex.article_number(None), "")

    def test_heading_keeps_its_period(self):
        doc = codex.parse_document(fx("full_1018092.json"), SNAP)
        self.assertEqual(doc.nodes[0].label, "TITEL I. ALGEMENE BEPALINGEN")


class ParseRelations(unittest.TestCase):
    def test_doc_rels_fields(self):
        rels = codex.parse_doc_rels(1018092, 0, fx("docrels_1018092.json")["ResultatenLijst"])
        self.assertEqual([(r.rid, r.host, r.host_ver, r.rtype, r.rtype_name, r.target) for r in rels], [
            (1017093, 1018092, 0, 1, "Wijzigt", 1006784),
            (1017094, 1018092, 0, 1, "Wijzigt", 1005163),
            (1017095, 1018092, 0, 2, "Heft op", 1007112),
        ])

    def test_art_rels_fields(self):
        rels = codex.parse_art_rels(1018092, 0, fx("artrels_1018092.json")["ResultatenLijst"])
        self.assertEqual([(r.rid, r.host, r.host_ver, r.rtype, r.target, r.art, r.ver, r.nr) for r in rels],
                         [(1001278, 1018092, 0, 5, 1019755, 1129658, 1162426, "12.4.1")])

    def test_art_rel_with_version_host(self):
        rels = codex.parse_art_rels(1019755, 1162426, fx("av_1162426_artrels.json")["ResultatenLijst"])
        self.assertEqual([(r.rid, r.host, r.host_ver, r.rtype, r.target, r.ver, r.nr) for r in rels],
                         [(1041866, 1019755, 1162426, 7, 1018092, 1136056, "15.3.8")])


B = codex.BASE


def replies_for_load():
    full = fx("full_1018092.json")
    r = {
        f"{B}/WetgevingDocument/BijgewerktTot": "2026-12-09T00:00:00",
        f"{B}/WetgevingDocument?take=500&skip=0": page(
            [{"Id": 1018092, "HeeftInhoud": True}, {"Id": 1000001, "HeeftInhoud": True}], total=2),
        f"{B}/WetgevingDocument/1018092/VolledigDocument": full,
        f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0": fx("docrels_1018092.json"),
        f"{B}/WetgevingDocument/1018092/ArtikelversieRelaties?take=500&skip=0": fx("artrels_1018092.json"),
    }
    for ver in (1135858, 1542356, 1507282):
        r[f"{B}/WetgevingArtikelVersie/{ver}/DocumentRelaties?take=500&skip=0"] = page([])
        r[f"{B}/WetgevingArtikelVersie/{ver}/ArtikelversieRelaties?take=500&skip=0"] = page([])
    r[f"{B}/WetgevingArtikelVersie/1135858/DocumentRelaties?take=500&skip=0"] = fx("av_1162426_docrels.json")
    return r


class Load(unittest.TestCase):
    def test_load_snapshot(self):
        f = FakeFetcher(replies_for_load())
        s = codex.load(f, [1018092], [1018092])
        self.assertEqual((s.source, s.date), ("codex", "2026-12-09"))
        self.assertEqual(s.index, (1000001, 1018092), "the index holds all ids, sorted")
        self.assertEqual([d.sid for d in s.documents], [1018092])
        self.assertEqual(len(s.doc_rels), 4)
        self.assertEqual(len(s.art_rels), 1)
        self.assertEqual(s.not_fetched, 1, "the target 1019755 is not in doc_ids")

    def test_load_requests_deep_only_for_versions_in_force(self):
        f = FakeFetcher(replies_for_load())
        codex.load(f, [1018092], [1018092])
        asked = sorted(u.split("/WetgevingArtikelVersie/")[1].split("/")[0]
                       for u in f.urls if "/WetgevingArtikelVersie/" in u)
        self.assertEqual(asked, ["1135858"] * 2 + ["1507282"] * 2 + ["1542356"] * 2)

    def test_no_deep_requests_without_deep_ids(self):
        f = FakeFetcher(replies_for_load())
        s = codex.load(f, [1018092], [])
        self.assertFalse([u for u in f.urls if "/WetgevingArtikelVersie/" in u])
        self.assertEqual(len(s.doc_rels), 3)

    def test_version_host_is_recorded(self):
        f = FakeFetcher(replies_for_load())
        s = codex.load(f, [1018092], [1018092])
        hosted = [r for r in s.doc_rels if r.host_ver]
        self.assertEqual([(r.rid, r.host, r.host_ver) for r in hosted], [(1001278, 1018092, 1135858)])

    def test_duplicate_view_stored_once(self):
        replies = replies_for_load()
        doubled = fx("docrels_1018092.json")
        doubled["ResultatenLijst"] = doubled["ResultatenLijst"] + doubled["ResultatenLijst"][:1]
        doubled["TotaalAantal"] = 4
        replies[f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0"] = doubled
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual(sorted(r.rid for r in s.doc_rels), [1017093, 1017094, 1017095])

    def test_self_relation_mirror_is_counted_apart(self):
        """A document that amends itself: the source gives one relation id as "Wijzigt" and as
        "Gewijzigd bij". Lean keeps one; the other view is a mirror, not a second relation."""
        replies = replies_for_load()
        rels = fx("docrels_1018092.json")
        own = dict(rels["ResultatenLijst"][0], WetgevingDocumentId=1018092, Id=1099999)
        mirror = dict(own, RelatieType="Gewijzigd bij", RelatieTypeId=6)
        rels["ResultatenLijst"] = rels["ResultatenLijst"] + [own, mirror]
        rels["TotaalAantal"] = len(rels["ResultatenLijst"])
        replies[f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0"] = rels
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual([r.rtype for r in s.doc_rels if r.rid == 1099999], [1])
        self.assertEqual((s.source_doc_rels, s.self_mirrors), (5, 1))

    def test_exact_repeat_of_a_self_relation_is_not_a_mirror(self):
        replies = replies_for_load()
        rels = fx("docrels_1018092.json")
        own = dict(rels["ResultatenLijst"][0], WetgevingDocumentId=1018092, Id=1099999)
        rels["ResultatenLijst"] = rels["ResultatenLijst"] + [own, dict(own)]
        rels["TotaalAantal"] = len(rels["ResultatenLijst"])
        replies[f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0"] = rels
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual((s.source_doc_rels, s.self_mirrors), (5, 0), "a page overlap must still fail the guard")

    def test_article_relation_mirror_is_not_a_document_mirror(self):
        """self_mirrors is added to the document count only; an article view must not enter it."""
        replies = replies_for_load()
        rels = fx("artrels_1018092.json")
        own = dict(rels["ResultatenLijst"][0], WetgevingDocumentId=1018092, Id=1099998)
        rels["ResultatenLijst"] = rels["ResultatenLijst"] + [own, dict(own, RelatieType="Gewijzigd bij", RelatieTypeId=6)]
        rels["TotaalAantal"] = len(rels["ResultatenLijst"])
        replies[f"{B}/WetgevingDocument/1018092/ArtikelversieRelaties?take=500&skip=0"] = rels
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual(s.self_mirrors, 0)

    def test_other_repeat_is_not_a_mirror(self):
        replies = replies_for_load()
        doubled = fx("docrels_1018092.json")
        doubled["ResultatenLijst"] = doubled["ResultatenLijst"] + doubled["ResultatenLijst"][:1]
        doubled["TotaalAantal"] = 4
        replies[f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0"] = doubled
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual((s.source_doc_rels, s.self_mirrors), (4, 0), "the guard must still see this repeat")

    def test_repeat_with_another_type_to_another_document_is_not_a_mirror(self):
        replies = replies_for_load()
        rels = fx("docrels_1018092.json")
        other = dict(rels["ResultatenLijst"][0], RelatieType="Gewijzigd bij", RelatieTypeId=6)
        rels["ResultatenLijst"] = rels["ResultatenLijst"] + [other]
        rels["TotaalAantal"] = 4
        replies[f"{B}/WetgevingDocument/1018092/DocumentRelaties?take=500&skip=0"] = rels
        s = codex.load(FakeFetcher(replies), [1018092], [])
        self.assertEqual((s.source_doc_rels, s.self_mirrors), (4, 0))

    def test_paging_reads_all_pages(self):
        items = [{"Id": i, "HeeftInhoud": False} for i in range(1, 1202)]
        r = {f"{B}/WetgevingDocument?take=500&skip={s}": page(items[s:s + 500], total=1201) for s in (0, 500, 1000)}
        f = FakeFetcher(r)
        self.assertEqual(len(codex.list_ids(f)), 1201)
        self.assertEqual(len(f.urls), 3)

    def test_short_paging_raises(self):
        r = {f"{B}/WetgevingDocument?take=500&skip=0": page([{"Id": 1, "HeeftInhoud": False}], total=900),
             f"{B}/WetgevingDocument?take=500&skip=1": page([], total=900)}
        with self.assertRaises(codex.CodexError) as e:
            codex.list_ids(FakeFetcher(r))
        self.assertIn("WetgevingDocument", str(e.exception))

    def test_reply_without_a_result_list_raises(self):
        r = {f"{B}/WetgevingDocument?take=500&skip=0": {"Message": "An error has occurred."}}
        with self.assertRaises(codex.CodexError):
            codex.list_ids(FakeFetcher(r))

    def test_snapshot_carries_the_totals_of_the_source(self):
        s = codex.load(FakeFetcher(replies_for_load()), [1018092], [1018092])
        self.assertEqual((s.source_doc_rels, s.source_art_rels), (4, 1))
        self.assertEqual((len(s.doc_rels), len(s.art_rels)), (4, 1))


if __name__ == "__main__":
    unittest.main()
