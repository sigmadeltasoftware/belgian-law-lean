"""Reject Lean constructs that the project forbids.

Under `BeLaw/`: no `native_decide`, no `sorry`, no `axiom`, no Mathlib, no import from outside
the package. In a generated file, each theorem must be proved by `decide +kernel`.

Usage: python3 -m tools.check_lean_source [ROOT]
"""
import re
import sys
from pathlib import Path

FORBIDDEN = ("native_decide", "sorry", "axiom")


def code_only(text: str) -> str:
    """The text without comments and without the content of string literals."""
    out, i, n = [], 0, len(text)
    while i < n:
        if text.startswith("--", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/-", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if text.startswith("/-", i):
                    depth, i = depth + 1, i + 2
                elif text.startswith("-/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
        elif text[i] == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
            out.append('""')
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def problems(root: Path) -> list:
    found = []
    for path in sorted((Path(root) / "BeLaw").rglob("*.lean")):
        code = code_only(path.read_text())
        rel = path.relative_to(root)
        for word in FORBIDDEN:
            if re.search(rf"\b{word}\b", code):
                found.append(f"{rel}: forbidden: {word}")
        for module in re.findall(r"^import\s+(\S+)", code, re.M):
            if module != "BeLaw" and not module.startswith("BeLaw."):
                found.append(f"{rel}: import from outside the package: {module}")
        if path.name != "Basic.lean":
            theorems = len(re.findall(r"^theorem\b", code, re.M))
            proved = len(re.findall(r":= by\s+decide \+kernel\s*$", code, re.M))
            if theorems != proved:
                found.append(f"{rel}: {theorems} theorems, {proved} proved by decide +kernel")
    return found


def main(argv=None) -> int:
    root = Path((argv or sys.argv[1:] or ["."])[0])
    found = problems(root)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
