"""The Lean core: the hand-written fixture must build, and each mutation of it must fail."""
import tempfile
import unittest
from pathlib import Path

from tests.leanutil import ROOT, copy_package, lake_build

MUTATIONS = [
    ("a claimed position changes", "⟨11, 5, 0, 20, 1, d20, 101, 1002, \"1.\", 2⟩",
     "⟨11, 5, 0, 20, 1, d20, 101, 1002, \"1.\", 3⟩"),
    ("an entry leaves a fault list", "artFaults index artRels = [14, 15, 19]",
     "artFaults index artRels = [14, 19]"),
    ("an entry enters a fault list", "docFaults index docRels = [2, 3]",
     "docFaults index docRels = [1, 2, 3]"),
]


class LeanCore(unittest.TestCase):
    def test_hand_fixture_builds(self):
        r = lake_build("BeLawTest", ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_mutations_fail(self):
        for name, old, new in MUTATIONS:
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                pkg = copy_package(Path(d))
                hand = pkg / "BeLawTest" / "Hand.lean"
                text = hand.read_text()
                self.assertEqual(text.count(old), 1, "the mutation target must occur one time")
                hand.write_text(text.replace(old, new))
                r = lake_build("BeLawTest", pkg)
                self.assertNotEqual(r.returncode, 0, "the mutated fixture built: " + name)


if __name__ == "__main__":
    unittest.main()
