"""Compare the generated Lean text with `results/counts.json` and `results/theorems.csv.gz`.

The generator can omit a relation and still give a build that passes. This check counts the
relations, the theorems, and the fault entries in the Lean text, and compares the totals.

Usage: python3 -m tools.check_counts SOURCE [ROOT]
"""
import csv
import gzip
import io
import json
import re
import sys
from pathlib import Path

from tools.generate import ART_CHECKS, DOC_CHECKS, source_dir

DOC_ROW = re.compile(r"^  ⟨\d+, \d+, \d+, \d+⟩[,\]]$", re.M)
ART_ROW = re.compile(r"^  ⟨\d+, \d+, \d+, \d+, \d+, \S+, \d+, \d+, \".*\", \d+⟩[,\]]$", re.M)
THEOREM = re.compile(r"^theorem \w+ : (\w+) index \w+ = \[([\d, ]*)\] := by$", re.M)


def problems(root: Path, results: Path, source: str) -> list:
    counts = json.loads((Path(results) / "counts.json").read_text())
    with gzip.open(Path(results) / "theorems.csv.gz") as z:
        rows = list(csv.DictReader(io.TextIOWrapper(z, "utf-8")))
    text = "\n".join(p.read_text() for p in sorted((Path(root) / "BeLaw" / source_dir(source) / "C").glob("*.lean")))
    faults = {}
    theorems = THEOREM.findall(text)
    for fn, items in theorems:
        faults[fn] = faults.get(fn, 0) + (len(items.split(",")) if items.strip() else 0)
    seen = {"doc_rels": len(DOC_ROW.findall(text)), "art_rels": len(ART_ROW.findall(text)),
            "theorems": len(theorems), **{key: faults.get(fn, 0) for key, fn in DOC_CHECKS + ART_CHECKS}}
    found = [f"{key}: Lean text has {n}, counts.json has {counts.get(key)}"
             for key, n in seen.items() if counts.get(key) != n]
    if len(rows) != seen["theorems"]:
        found.append(f"theorems: Lean text has {seen['theorems']}, theorems.csv.gz has {len(rows)}")
    if len(re.findall(r"^theorem\b", text, re.M)) != seen["theorems"]:
        found.append("a theorem does not have the expected form")
    return found


def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    source = args[0]
    root = Path(args[1]) if len(args) > 1 else Path(".")
    found = problems(root, root / "results" / source, source)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
