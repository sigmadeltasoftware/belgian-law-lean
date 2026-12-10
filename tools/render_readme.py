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


def values(counts: dict, build: dict) -> dict:
    out = {k: v for k, v in counts.items() if not isinstance(v, dict)}
    out.update(build)
    names = {"doc": "document", "ver": "article version", "art": "article"}
    rows = [f"| {names[kind.split('_')[0]]} | {names[kind.split('_')[1]]} | {tid} | {t['name']} | {t['count']:,} |"
            for kind, types in counts.get("relation_types", {}).items() for tid, t in types.items()]
    out["relation_types_table"] = "\n".join(
        ["| Host | Target | Type id | Name | Views |", "|---|---|---:|---|---:|"] + rows)
    return out


def main(argv=None) -> int:
    root = Path((argv or sys.argv[1:] or ["."])[0])
    counts = json.loads((root / "results" / "codex" / "counts.json").read_text())
    build = json.loads((root / "results" / "codex" / "build.json").read_text())
    template = (root / "tools" / "README.template.md").read_text()
    note = "<!-- Generated from tools/README.template.md by tools/render_readme.py. Edit the template. -->\n"
    (root / "README.md").write_text(note + render(template, values(counts, build)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
