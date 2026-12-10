#!/bin/sh
# Run the full pipeline: download and generate, check the source, build, check the counts, render.
# The script stops at the first failure.
set -eu
cd "$(dirname "$0")/.."
PATH="$HOME/.elan/bin:$PATH"
SLICE="${1:-slice/codex-slice.json}"

t0=$(date +%s)
mkdir -p results/codex
python3 -m tools.generate --slice "$SLICE" --cache cache --out . --results results/codex 2> results-generate.log || { cat results-generate.log >&2; exit 1; }
t1=$(date +%s)
requests=$(python3 -c "import json,sys; print(json.loads(open('results-generate.log').read().strip().splitlines()[-1])['requests_this_run'])")
rm -f results-generate.log

# Justel: only from saved pages in justel-html/. This project has no Justel download.
if [ -d justel-html ]; then
  python3 -m tools.sources.justel --html-dir justel-html --date "${JUSTEL_DATE:?set JUSTEL_DATE to the day the pages were saved}" --out . --results results/justel
fi

python3 -m tools.check_lean_source .
lake build
t2=$(date +%s)
python3 -m tools.check_counts codex .
if [ -d BeLaw/Justel ]; then python3 -m tools.check_counts justel .; fi

# Keep the download numbers of the last run that made requests.
python3 - "$requests" "$((t1 - t0))" "$((t2 - t1))" <<'PY'
import json, subprocess, sys
from pathlib import Path
requests, download, build = map(int, sys.argv[1:])
path = Path("results/codex/build.json")
old = json.loads(path.read_text()) if path.exists() else {}
if requests == 0 and "requests" in old:
    requests, download = old["requests"], old["download_seconds"]
version = subprocess.run(["lean", "--version"], capture_output=True, text=True).stdout.split("version ")[1].split(",")[0]
path.write_text(json.dumps({"requests": requests, "download_seconds": download,
                            "build_seconds": build, "lean_version": version}, indent=1) + "\n")
PY
python3 -m tools.render_readme .
echo "done: $(python3 -c "import json; c=json.load(open('results/codex/counts.json')); print(c['theorems'], 'theorems,', c['doc_rels'] + c['art_rels'], 'relation views')")"
