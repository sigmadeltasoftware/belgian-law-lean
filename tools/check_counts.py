"""Compare the generated Lean text with `results/counts.json` and `results/theorems.csv.gz`.

A relation can get lost and the build still passes. This check counts the relations, the
theorems, and the fault entries in the Lean text. It compares them with `counts.json`, and with
the number of relations that the source states (`source_doc_rels`, `source_art_rels`). The
adapter takes that number from the source before it parses a relation.

Usage: python3 -m tools.check_counts SOURCE [ROOT]
"""
import csv
import gzip
import io
import json
import re
import sys
from pathlib import Path

from tools.generate import ART_CHECKS, DOC_CHECKS, DOC_DECLARATION, source_dir

DOC_ROW = re.compile(r"^  ⟨\d+, \d+, \d+, \d+⟩[,\]]$", re.M)
ART_ROW = re.compile(r"^  ⟨\d+, \d+, \d+, \d+, \d+, \S+, \d+, \d+, \".*\", \d+⟩[,\]]$", re.M)
THEOREM = re.compile(r"^theorem \w+ : (\w+) index \w+ = \[([\d, ]*)\] := by$", re.M)


def problems(root: Path, results: Path, source: str) -> list:
    counts = json.loads((Path(results) / "counts.json").read_text())
    with gzip.open(Path(results) / "theorems.csv.gz") as z:
        rows = list(csv.DictReader(io.TextIOWrapper(z, "utf-8")))
    library = Path(root) / "BeLaw" / source_dir(source)
    documents = [sid for path in (library / "D").glob("*.lean")
                 for sid, _ in DOC_DECLARATION.findall(path.read_text(encoding="utf-8"))]
    text = "\n".join(p.read_text() for p in sorted((library / "C").glob("*.lean")))
    faults = {}
    theorems = THEOREM.findall(text)
    for fn, items in theorems:
        faults[fn] = faults.get(fn, 0) + (len(items.split(",")) if items.strip() else 0)
    seen = {"documents_with_data": len(documents),
            "doc_rels": len(DOC_ROW.findall(text)), "art_rels": len(ART_ROW.findall(text)),
            "theorems": len(theorems), **{key: faults.get(fn, 0) for key, fn in DOC_CHECKS + ART_CHECKS}}
    found = [f"{key}: Lean text has {n}, counts.json has {counts.get(key)}"
             for key, n in seen.items() if counts.get(key) != n]
    if len(set(documents)) != len(documents):
        found.append("document identifiers are repeated in the generated declarations")
    doc_all = seen["doc_rels"] + counts.get("self_mirrors", 0) + counts.get("empty_rows", 0)
    if counts.get("source_doc_rels", -1) >= 0 and doc_all != counts["source_doc_rels"]:
        found.append(f"doc_rels: Lean text, self mirrors and empty rows have {doc_all}, the source states {counts['source_doc_rels']}")
    in_all = seen["art_rels"] + counts.get("art_rels_target_not_fetched", 0) + counts.get("source_without_article", 0)
    if counts.get("source_art_rels", -1) >= 0 and in_all != counts["source_art_rels"]:
        found.append(f"art_rels: Lean text, not-fetched and without-article have {in_all}, the source states {counts['source_art_rels']}")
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
