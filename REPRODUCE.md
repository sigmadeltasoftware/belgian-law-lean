# Reproduce the results

## What you need

- Python 3.11 or later. No package from outside the standard library.
- [`elan`](https://github.com/leanprover/elan). It installs the Lean version that `lean-toolchain` names.
- Network access to `https://codex.opendata.api.vlaanderen.be`.

## The slice

```sh
tools/run-all.sh
```

The script does these steps and stops at the first failure:

1. `python3 -m tools.generate` downloads each missing reply to `cache/`, then writes `BeLaw/Codex/`,
   `BeLaw.lean`, and `results/codex/`.
2. `python3 -m tools.check_lean_source` rejects `native_decide`, `sorry`, `axiom`, and foreign imports.
3. `lake build` lets the Lean kernel check each theorem.
4. `python3 -m tools.check_counts` compares the Lean text with `results/codex/counts.json`.
5. `python3 -m tools.render_readme` writes `README.md` from `tools/README.template.md`.

The download is polite: one request for each second, and no second request for a cached URL.
If the download stops, start the script again. It continues from the cache.

The Codex changes each day. A new run on a later day gives a later snapshot date and can give
other numbers. To repeat the committed numbers exactly, you need the cache of that day.

## The Justel sample

This project does not download Justel. The site disallows that in `robots.txt`.

To repeat the sample, save the Dutch Justel page of each act by hand to `justel-html/`, one
`.html` file for each act. Then run:

```sh
JUSTEL_DATE=2026-12-10 tools/run-all.sh
```

`JUSTEL_DATE` is the day you saved the pages. Without `justel-html/`, the script keeps the
committed Justel results.

## The tests

```sh
python3 -m unittest discover -s tests -t .
```

No test calls the network. Some tests run `lake build` on a small package in a temporary directory.

## A new slice

```sh
python3 -m tools.make_slice --seed 1018092 --limit 200 --budget 2400 --out slice/codex-slice.json
```

- `--seed`: the document id where the walk starts.
- `--limit`: the number of documents.
- `--budget`: the maximum number of requests for article-hosted relations. Each article version
  in force costs two requests.

## The full Codex

The full run is not done yet. It needs these decisions from the owner of the project:

1. The licence of the Codex open data must permit the release of the generated data.
2. The download makes about three requests for each document, and two more for each article
   version in force. The measured numbers of the slice are in the design document:
   `docs/recurse/specs/2026-12-10-belgian-law-lean-design.md`.

To start the full run, make a slice file that holds all document ids in `docs`, and the ids
that must get article-hosted relations in `deep`. Then run `tools/run-all.sh <that file>`.
