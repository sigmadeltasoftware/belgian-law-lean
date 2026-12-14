"""Fill the README template from `results/codex/counts.json` and `results/codex/build.json`.

`{{key}}` gives the value. `{{key|,}}` gives a number with a thousands separator.
An unknown key raises `KeyError`, so a README number cannot exist without a source.

Usage: python3 -m tools.render_readme [ROOT]
"""
import json
import re
import sys
from pathlib import Path


def render(template: str, values: dict) -> str:
    def fill(m):
        value = values[m.group(1)]
        return f"{value:,}" if m.group(2) else str(value)
    return re.sub(r"\{\{(\w+)(\|,)?\}\}", fill, template)


def codex_scope(counts: dict) -> str:
    """The Limits line about the scope of the Codex data. It follows the data, not a hand edit."""
    deep = ("Article-hosted relations come only from the documents of the `deep` list in\n"
            "  [`slice/codex-slice.json`](slice/codex-slice.json), and only for versions in force.")
    if "documents_indexed" in counts and counts.get("documents_with_data") == counts["documents_indexed"]:
        return (f"- **The full Codex, at document level.** Each of the {counts['documents_indexed']:,} documents\n"
                f"  of the index is in the data, with its document relations. {deep}\n"
                "  A relation from an article to an article is thus in the data only for the documents of\n"
                "  the `deep` list.")
    return ("- **A slice, not the full Codex.** The slice is a breadth-first walk over document relations\n"
            "  from one seed document ([`slice/codex-slice.json`](slice/codex-slice.json)). The full run\n"
            f"  needs a download of more than one day. See [REPRODUCE.md](REPRODUCE.md). {deep}")


def values(counts: dict, build: dict, extra: dict = None) -> dict:
    """The template values. The counts of each source in `extra` enter with the prefix `<source>_`."""
    out = {k: v for k, v in counts.items() if not isinstance(v, dict)}
    out.update(build)
    for source, other in (extra or {}).items():
        out.update({f"{source}_{k}": v for k, v in other.items() if not isinstance(v, dict)})
    names = {"doc": "document", "ver": "article version", "art": "article"}
    rows = [f"| {names[kind.split('_')[0]]} | {names[kind.split('_')[1]]} | {tid} | {t['name']} | {t['count']:,} |"
            for kind, types in counts.get("relation_types", {}).items() for tid, t in types.items()]
    out["codex_scope"] = codex_scope(counts)
    out["relation_types_table"] = "\n".join(
        ["| Host | Target | Type id | Name | Views |", "|---|---|---:|---|---:|"] + rows)
    return out


def main(argv=None) -> int:
    root = Path((argv or sys.argv[1:] or ["."])[0])
    counts = json.loads((root / "results" / "codex" / "counts.json").read_text())
    build = json.loads((root / "results" / "codex" / "build.json").read_text())
    template = (root / "tools" / "README.template.md").read_text()
    note = "<!-- Generated from tools/README.template.md by tools/render_readme.py. Edit the template. -->\n"
    extra = {p.parent.name: json.loads(p.read_text())
             for p in sorted((root / "results").glob("*/counts.json")) if p.parent.name != "codex"}
    (root / "README.md").write_text(note + render(template, values(counts, build, extra)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
