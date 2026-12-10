"""The slice selection: a breadth-first walk over document relations."""
import unittest

from tests.test_codex import FakeFetcher, page
from tools import make_slice
from tools.sources.codex import BASE as B


def rels(*targets):
    return page([{"Id": 900 + i, "RelatieTypeId": 5, "RelatieType": "Zie ook",
                  "WetgevingDocumentId": t, "HeeftInhoud": c} for i, (t, c) in enumerate(targets)])


def graph():
    def u(i):
        return f"{B}/WetgevingDocument/{i}/DocumentRelaties?take=500&skip=0"
    return {u(1): rels((30, True), (20, True), (40, False)), u(20): rels((1, True), (50, True)),
            u(30): rels((20, True)), u(50): rels()}


class Walk(unittest.TestCase):
    def test_breadth_first_in_ascending_order(self):
        self.assertEqual(make_slice.walk(FakeFetcher(graph()), 1, 10), [1, 20, 30, 50])

    def test_skips_targets_without_content(self):
        self.assertNotIn(40, make_slice.walk(FakeFetcher(graph()), 1, 10))

    def test_stops_at_the_limit(self):
        f = FakeFetcher(graph())
        self.assertEqual(make_slice.walk(f, 1, 2), [1, 20])
        self.assertEqual(len(f.urls), 1, "no request after the limit is reached")


class DeepPrefix(unittest.TestCase):
    def test_longest_prefix_within_budget(self):
        self.assertEqual(make_slice.deep_prefix([(1, 3), (2, 4), (3, 10)], budget=14), [1, 2])

    def test_first_document_over_budget_gives_empty(self):
        self.assertEqual(make_slice.deep_prefix([(1, 30)], budget=14), [])

    def test_two_requests_for_each_version(self):
        self.assertEqual(make_slice.deep_prefix([(1, 7), (2, 1)], budget=14), [1])


if __name__ == "__main__":
    unittest.main()


class Full(unittest.TestCase):
    def test_full_slice_holds_every_indexed_document_and_keeps_deep(self):
        base = {"source": "codex", "seed": 1, "docs": [5, 3], "deep": [5]}
        s = make_slice.full_slice([9, 3, 5, 7], base)
        self.assertEqual(s["docs"], [3, 5, 7, 9])
        self.assertEqual(s["deep"], [5])
        self.assertEqual(s["source"], "codex")

    def test_full_slice_drops_a_deep_id_that_is_not_indexed(self):
        s = make_slice.full_slice([3], {"source": "codex", "seed": 1, "docs": [3, 8], "deep": [8, 3]})
        self.assertEqual(s["deep"], [3])
