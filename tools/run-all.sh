#!/bin/sh
# Run the full pipeline: download and generate, check the source, build, check the counts, render.
# The script stops at the first failure.
set -eu
cd "$(dirname "$0")/.."
PATH="$HOME/.elan/bin:$PATH"
SLICE="${1:-slice/codex-slice.json}"

# Justel: from the legalize-be copy in cache/legalize-be if it exists, else from saved pages in
# justel-html/. This project has no download from the Justel site.
COPY=cache/legalize-be
if [ ! -d "$COPY/be" ] && [ -d justel-html ]; then
  : "${JUSTEL_DATE:?set JUSTEL_DATE to the day the pages in justel-html/ were saved (YYYY-MM-DD)}"
fi

mkdir -p results/codex
python3 -m tools.generate --slice "$SLICE" --cache cache --out . --results results/codex
if [ -d "$COPY/be" ]; then
  if [ -d justel-html ]; then echo "note: Justel comes from $COPY; justel-html/ is not used" >&2; fi
  if [ -f data/refli.json.gz ]; then
    set -- --refli data/refli.json.gz
  else
    set --
  fi
  python3 -m tools.sources.legalize --dir "$COPY/be" --out . --results results/justel "$@"
elif [ -d justel-html ]; then
  python3 -m tools.sources.justel --html-dir justel-html --date "$JUSTEL_DATE" --out . --results results/justel
fi

if [ -f data/refli.json.gz ]; then
  python3 -m tools.sources.refli
fi

# Gallilex: from its cache only. The download is a separate step (see REPRODUCE.md).
if [ -f cache/gallilex/snapshot-date ]; then
  python3 -m tools.sources.gallilex --generate --cache cache/gallilex --out . --results results/gallilex
fi

python3 -m tools.check_lean_source .

# Build from a clean state, so that the time is the time of a full kernel check.
rm -rf .lake/build
t0=$(date +%s)
lake build
t1=$(date +%s)

python3 -m tools.check_counts codex .
if [ -d BeLaw/Justel ]; then python3 -m tools.check_counts justel .; fi
if [ -d BeLaw/Gallilex ]; then python3 -m tools.check_counts gallilex .; fi
if [ -d BeLaw/Refli ]; then python3 -m tools.check_counts refli .; fi

python3 - "$((t1 - t0))" <<'PY'
import json, subprocess, sys
from pathlib import Path
from tools.fetch import cached_replies
version = subprocess.run(["lean", "--version"], capture_output=True, text=True).stdout.split("version ")[1].split(",")[0]
Path("results/codex/build.json").write_text(json.dumps(
    {"cached_replies": cached_replies(Path("cache")), "build_seconds": int(sys.argv[1]), "lean_version": version},
    indent=1) + "\n")
PY
python3 -m tools.render_readme .
echo "done: $(python3 -c "import json; c=json.load(open('results/codex/counts.json')); print(c['theorems'], 'theorems,', c['doc_rels'] + c['art_rels'], 'relation views')")"
