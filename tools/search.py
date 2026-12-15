"""Build and query the local Belgian legal search index."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import chain
from dataclasses import astuple, dataclass
from datetime import date
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from uuid import uuid4

DEFAULT_INDEX = Path("cache/search.sqlite")
DEFAULT_MODEL = Path("cache/search-model")
DEFAULT_PUBLICATIONS = Path("data/official-publications.json")
DEFAULT_ETAAMB = Path("data/etaamb-orders.csv.gz")
DEFAULT_ETAAMB_SIGNED = Path("data/etaamb-signed-texts.json")
KINDS = ("Legislation", "Ruling", "Gazette notice", "Other")
PASSAGE_LEGISLATION = (
    "((d.kind = 'Legislation' AND (d.source IN ('wallex', 'etaamb', 'reflex-chrono', 'pdg-gazette', 'brussels-local-powers') "
    "OR (d.source = 'refli' AND (d.url LIKE '%/mopdf/%' OR d.url LIKE '%/reflex/pdf/Mbbs/%')))) "
    "OR (d.kind = 'Gazette notice' AND d.source = 'reflex-chrono' "
    "AND d.url LIKE 'http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/%'))"
)
# Refli alternate numbers keep their own identifier and point at the signed order's NUMAC.
REFLI_ALIAS = "(d.source = 'refli' AND d.numac <> '' AND d.identifier <> d.numac)"
EXACT = re.compile(r"(?:[0-9]{4}[0-9A-Z]{6}|[0-9]{4}-[0-9]{2}-[0-9]{2}/[0-9A-Z]+|[0-9]{4}/[A-Z]{1,4}/[0-9]+|"
                   r"[0-9]+(?:/[0-9]{4})?|ECLI:[A-Z0-9:.]+|(?:REFLEX|BPL)[1-9][0-9]*|WALLEX[0-9A-F]{32}|"
                   r"[A-Z]\.[0-9]{2}\.[0-9]{4}\.[A-Z]@[0-9]{4}-[0-9]{2}-[0-9]{2})")
LABOUR_DOCKET = re.compile(r"\b([0-9]{4})\s*/\s*([A-Z]{1,4})\s*/\s*"
                           r"([0-9]{1,3}(?:[. ][0-9]{3})+|[0-9]+)\b(?![./]\s*[0-9])", re.I)
STOP_WORDS = set("""a an and are as at by for from in is of on or the to with
                       au aux dans de des du en et la le les ou par pour sur un une
                       aan de den een en het in met naar of op te tot uit van voor""".split())
SCHEMA = """
CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE documents (
    source TEXT NOT NULL, identifier TEXT NOT NULL, numac TEXT NOT NULL, dossier TEXT NOT NULL,
    date TEXT NOT NULL, kind TEXT NOT NULL, language TEXT NOT NULL, title TEXT NOT NULL,
    url TEXT NOT NULL, document_type TEXT NOT NULL, ecli TEXT NOT NULL,
    UNIQUE (source, identifier, language)
);
CREATE INDEX documents_numac ON documents(numac);
CREATE INDEX documents_dossier ON documents(dossier);
CREATE INDEX documents_identifier ON documents(identifier);
CREATE INDEX documents_ecli ON documents(ecli);
CREATE VIRTUAL TABLE document_text USING fts5(title, body, tokenize='unicode61 remove_diacritics 2');
"""


@dataclass(frozen=True)
class SearchDocument:
    source: str
    identifier: str
    numac: str
    dossier: str
    date: str
    kind: str
    language: str
    title: str
    url: str
    body: str
    document_type: str = ""
    ecli: str = ""


def canonical_labour_docket(match):
    serial = re.sub(r"[. ]", "", match[3])
    return f"{match[1]}/{match[2].upper()}/{serial}"


def build_index(path, documents):
    """Build on the same filesystem and publish only a complete index."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".search-") as directory:
        temporary = Path(directory) / "index.sqlite"
        with sqlite3.connect(temporary) as connection:
            connection.executescript(SCHEMA)
            counts = insert_documents(connection, documents)
            if not counts:
                raise ValueError("the supplied sources contain no searchable documents")
            connection.execute("INSERT INTO document_text(document_text) VALUES ('optimize')")
            connection.executemany("INSERT INTO metadata VALUES (?, ?)",
                                   [("generation", uuid4().hex), ("schema", "1")])
        connection.close()
        temporary.replace(path)
    return dict(counts)


def insert_documents(connection, documents, *, append=False):
    insert = "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    if append:
        insert += " ON CONFLICT(source, identifier, language) DO NOTHING"
    counts = Counter()
    for doc in documents:
        metadata = astuple(doc)[:9] + (doc.document_type, doc.ecli)
        row = connection.execute(insert + " RETURNING rowid", metadata).fetchone()
        if row is not None:
            connection.execute("INSERT INTO document_text(rowid, title, body) VALUES (?, ?, ?)",
                               (row[0], doc.title, doc.body))
            counts[doc.source] += 1
    return counts


def append_index(path, documents):
    """Keep row ownership stable so a verified embedding sidecar can be extended."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        generation = connection.execute("SELECT value FROM metadata WHERE name='generation'").fetchone()[0]
        previous_end = connection.execute("SELECT max(rowid) FROM documents").fetchone()[0]
        counts = insert_documents(connection, documents, append=True)
        if counts:
            next_generation = uuid4().hex
            new_ruling = connection.execute(
                "SELECT 1 FROM documents d JOIN document_text t ON d.rowid=t.rowid "
                "WHERE d.rowid > ? AND d.kind='Ruling' AND t.body <> '' LIMIT 1", (previous_end,),
            ).fetchone()
            set_ruling_generation(connection, next_generation if new_ruling else ruling_generation(connection))
            new_legislation = connection.execute(
                "SELECT 1 FROM documents d JOIN document_text t ON d.rowid=t.rowid "
                f"WHERE d.rowid > ? AND {PASSAGE_LEGISLATION} AND t.body <> '' LIMIT 1", (previous_end,),
            ).fetchone()
            set_passage_generation(connection, "legislation_generation",
                                   next_generation if new_legislation else legislation_generation(connection))
            connection.execute("INSERT INTO metadata VALUES (?, ?)", (f"append:{generation}", str(previous_end)))
            connection.execute("UPDATE metadata SET value=? WHERE name='generation'", (next_generation,))
    return dict(counts)


def passage_generation(connection, key):
    return connection.execute(
        "SELECT value FROM metadata WHERE name IN ('generation', ?) ORDER BY name = ? DESC LIMIT 1", (key, key),
    ).fetchone()[0]


def ruling_generation(connection):
    return passage_generation(connection, "ruling_generation")


def legislation_generation(connection):
    return passage_generation(connection, "legislation_generation")


def set_passage_generation(connection, key, generation):
    connection.execute(
        "INSERT INTO metadata VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
        (key, generation),
    )


def set_ruling_generation(connection, generation):
    set_passage_generation(connection, "ruling_generation", generation)


def refresh_gallilex(path, documents):
    """Update Gazette links and topic metadata from the verified Gallilex cards."""
    return refresh_metadata(path, "gallilex", documents)


def refresh_metadata(path, source, documents):
    """Update text and publication metadata while preserving each row's title vector."""
    updated = 0
    ruling_text_changed = False
    legislation_text_changed = False
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        for doc in documents:
            row = connection.execute(
                "SELECT d.rowid, d.title, d.date, d.url, d.numac, d.document_type, t.body, d.kind, "
                f"({PASSAGE_LEGISLATION}) FROM documents d JOIN document_text t ON d.rowid=t.rowid "
                "WHERE source=? AND identifier=? AND language=?",
                (source, doc.identifier, doc.language),
            ).fetchone()
            if doc.source != source or row is None or row[1:4] != (doc.title, doc.date, doc.url):
                raise ValueError(f"{source} document identity changed for {doc.identifier}")
            if row[4:7] != (doc.numac, doc.document_type, doc.body):
                connection.execute("UPDATE documents SET numac=?, document_type=? WHERE rowid=?",
                                   (doc.numac, doc.document_type, row[0]))
                connection.execute("UPDATE document_text SET body=? WHERE rowid=?", (doc.body, row[0]))
                ruling_text_changed |= row[7] == "Ruling" and row[6] != doc.body
                legislation_text_changed |= bool(row[8]) and row[6] != doc.body
                updated += 1
        if ruling_text_changed:
            set_ruling_generation(connection, uuid4().hex)
        if legislation_text_changed:
            set_passage_generation(connection, "legislation_generation", uuid4().hex)
    return {source: updated}


def refresh_codex(path, links):
    """Apply reviewed publication numbers without changing the indexed title or its row ID."""
    updated = 0
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        for identifier, link in links.items():
            row = connection.execute(
                "SELECT rowid, numac, date, title FROM documents WHERE source='codex' AND identifier=? AND language='nl'",
                (str(identifier),),
            ).fetchone()
            if row is None:
                raise ValueError(f"Vlaamse Codex document {identifier} is missing from the index")
            rowid, current_numac, day, title = row
            number = str(link.verified_numac(int(current_numac or 0), day, title))
            if number != current_numac:
                connection.execute("UPDATE documents SET numac=? WHERE rowid=?", (number, rowid))
                updated += 1
    return {"codex": updated}


def tokens(query):
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))
    return ([word for word in words if word not in STOP_WORDS] or words)[:16]


def exact_identifier(query):
    lookup = query.strip().upper()
    if docket := LABOUR_DOCKET.fullmatch(lookup):
        lookup = canonical_labour_docket(docket)
    return lookup if EXACT.fullmatch(lookup) else None


def search(connection, query, *, limit=10, kind=None, source=None, language=None, from_date=None, to_date=None,
           semantic=None, keyword=True):
    """Resolve identifiers exactly, and fuse keyword and semantic ranks for free text."""
    connection.row_factory = sqlite3.Row
    condition, filters = [], []
    for field, value in (("kind", kind), ("source", source), ("language", language)):
        if value is not None:
            condition.append(f"d.{field} = ?")
            filters.append(value)
    if from_date or to_date:
        start, end = from_date or date.min, to_date or date.max
        if start > end:
            raise ValueError("start date must be on or before the end date")
        condition.append("d.date BETWEEN ? AND ?")
        filters.extend((start.isoformat(), end.isoformat()))
    where = (" AND " + " AND ".join(condition)) if condition else ""
    if lookup := exact_identifier(query):
        exact = connection.execute(
            "SELECT d.*, substr(coalesce(original_text.body, t.body), 1, 420) AS excerpt "
            "FROM documents d JOIN document_text t ON d.rowid=t.rowid "
            f"LEFT JOIN documents original ON {REFLI_ALIAS} AND original.source=d.source "
            "AND original.identifier=d.numac AND original.language=d.language "
            "LEFT JOIN document_text original_text ON original_text.rowid=original.rowid "
            f"WHERE (d.identifier=? OR (d.numac=? AND NOT {REFLI_ALIAS}) OR d.dossier=? OR d.ecli=?)"
            + where + " ORDER BY (d.numac = ? AND t.body = ''), d.source, d.identifier LIMIT ?",
            [lookup] * 4 + filters + [lookup, limit],
        )
        return [dict(row, match="exact") for row in exact]

    candidates = max(limit * 5, 40)
    words = tokens(query)
    by_id, keyword_rank = {}, []
    complete_keyword_count = 0
    if keyword and words:
        for operator in (" AND ", " OR ") if len(words) > 1 else (" AND ",):
            phrase = operator.join(f'"{word}"' for word in words)
            rows = connection.execute(
                "SELECT d.rowid, d.*, snippet(document_text, 1, '', '', ' … ', 32) AS excerpt "
                "FROM document_text JOIN documents d ON document_text.rowid=d.rowid "
                f"WHERE document_text MATCH ? AND NOT {REFLI_ALIAS}" + where
                + " ORDER BY bm25(document_text, 7.0, 1.0), d.rowid LIMIT ?",
                [phrase, *filters, candidates],
            )
            for row in rows:
                if row["rowid"] not in by_id:
                    by_id[row["rowid"]] = dict(row)
                    keyword_rank.append(row["rowid"])
            if operator == " AND ":
                complete_keyword_count = len(keyword_rank)
            if len(keyword_rank) >= candidates:
                break

    semantic_rank = []
    if semantic and words:
        allowed = None
        if where:
            allowed = [row[0] for row in connection.execute(
                f"SELECT d.rowid FROM documents d WHERE NOT {REFLI_ALIAS}" + where, filters)]
        semantic_rank = semantic(query, candidates, allowed)

    passage_offsets = semantic_rank if isinstance(semantic_rank, dict) else {}
    complete_matches = set(keyword_rank[:complete_keyword_count])
    scores = Counter()
    for rank, rowid in enumerate(keyword_rank, 1):
        # Partial matches may reflect only a common word or a cross-language homograph.
        weight = 1.0 if rank <= complete_keyword_count else 0.2
        scores[rowid] += weight / (60 + rank)
    for rank, rowid in enumerate(semantic_rank, 1):
        scores[rowid] += 1 / (60 + rank)
    result = []
    for rowid, _ in scores.most_common():
        if len(result) >= limit:
            break
        hit = by_id.get(rowid)
        if hit is None:
            selected = connection.execute(
                "SELECT d.*, substr(t.body, 1, 420) AS excerpt "
                "FROM documents d JOIN document_text t ON d.rowid=t.rowid "
                f"WHERE d.rowid=? AND NOT {REFLI_ALIAS}", (rowid,),
            ).fetchone()
            if selected is None:
                continue
            hit = dict(selected, match="semantic")
        else:
            hit.pop("rowid")
            hit["match"] = "hybrid" if rowid in semantic_rank else "keyword"
        offset = passage_offsets.get(rowid)
        if offset is not None and rowid not in complete_matches:
            from tools.search_vectors import PASSAGE_CHARS
            hit["excerpt"] = connection.execute(
                "SELECT substr(body, ?, ?) FROM document_text WHERE rowid=?", (offset + 1, PASSAGE_CHARS, rowid),
            ).fetchone()[0]
        result.append(hit)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_INDEX)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="index local source files")
    build.add_argument("--archive", required=True, type=Path)
    build.add_argument("--catalog", type=Path, default=Path("data/refli.json.gz"))
    build.add_argument("--justel-dir", type=Path)
    build.add_argument("--codex-cache", type=Path)
    build.add_argument("--gallilex-cache", type=Path)
    build.add_argument("--official-publications", type=Path, default=DEFAULT_PUBLICATIONS)
    notices = commands.add_parser("append-publications", help="add verified publications to the existing index")
    notices.add_argument("--official-publications", type=Path, default=DEFAULT_PUBLICATIONS)
    notices.add_argument("--wallex-archive", type=Path, help="Lex Iterata archive for verifying legacy Wallex pages")
    refresh = commands.add_parser("refresh-gallilex", help="add verified Gazette links and Gallilex topics in place")
    refresh.add_argument("--gallilex-cache", required=True, type=Path)
    refresh.add_argument("--archive", required=True, type=Path)
    commands.add_parser("refresh-codex", help="apply reviewed Gazette identifiers to the existing index")
    etaamb_text = commands.add_parser("refresh-etaamb", help="add signed Gazette provisions to existing Etaamb titles")
    append = commands.add_parser("append-rulings", help="add new rulings to the existing index")
    for command in (build, notices, etaamb_text):
        command.add_argument("--etaamb-catalog", type=Path, default=DEFAULT_ETAAMB)
        command.add_argument("--etaamb-signed-evidence", type=Path, default=DEFAULT_ETAAMB_SIGNED)
        command.add_argument("--etaamb-text-dir", type=Path, required=command is etaamb_text)
    for command in (build, notices):
        command.add_argument("--pdg-gazette", type=Path, default=Path("data/pdg-gazette.json"))
        command.add_argument("--wallex-orders", type=Path, default=Path("data/wallex-search-orders.json"))
        command.add_argument("--wallex-local-orders", type=Path, help="manifest for cached local Wallex listings")
        command.add_argument("--wallex-dir", type=Path, help="directory with the saved Wallex order pages")
    for command in (build, append):
        command.add_argument("--court-catalog", type=Path, action="append", default=[],
                             help="local Constitutional Court judgment metadata (can be repeated)")
        command.add_argument("--court-press", type=Path, action="append", default=[],
                             help="local English or German Constitutional Court press catalog (can be repeated)")
        command.add_argument("--cassation-dir", type=Path, help="directory with extracted Court of Cassation abstracts")
        command.add_argument("--competition-catalog", type=Path, help="competition authority's public ZIP catalog")
        command.add_argument("--council-dir", type=Path, help="Curia case-law page and cached Council of State text")
        command.add_argument("--unia-dir", type=Path, help="cached Unia case-law catalog pages")
        command.add_argument("--labour-dir", type=Path, help="cached Terra Laboris decision topic pages")
    for name, description in (("model", "download the pinned encoder"), ("embed", "embed the indexed titles"),
                              ("embed-rulings", "embed passages from indexed rulings"),
                              ("embed-legislation", "embed passages from Wallex and verified Gazette legislation")):
        command = commands.add_parser(name, help=description)
        command.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
        if name != "model":
            command.add_argument("--threads", type=int, default=6)
    query = commands.add_parser("query", help="return ranked evidence as JSON")
    query.add_argument("query")
    query.add_argument("--limit", type=int, choices=range(1, 101), default=10, metavar="1..100")
    query.add_argument("--kind", choices=KINDS)
    query.add_argument("--source", choices=("refli", "reflex-chrono", "brussels-local-powers", "justel", "codex", "gallilex", "wallex", "etaamb", "pdg-gazette",
                                           "constitutional-court", "court-of-cassation", "brussels-court-of-appeal",
                                           "council-of-state", "unia", "terra-laboris"))
    query.add_argument("--language", choices=("fr", "nl", "en", "de"))
    query.add_argument("--from-date", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="include acts adopted or rulings decided on or after this date")
    query.add_argument("--to-date", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="include acts adopted or rulings decided on or before this date")
    query.add_argument("--mode", choices=("auto", "hybrid", "semantic", "keyword"), default="auto")
    query.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    commands.add_parser("status", help="show indexed sources and vector availability")
    args = parser.parse_args()
    try:
        if args.command == "build":
            from tools.search_sources import local_documents
            result = build_index(args.db, local_documents(args))
        elif args.command == "refresh-gallilex":
            from tools.search_sources import gallilex_documents
            documents = list(gallilex_documents(args.gallilex_cache, args.archive))
            result = refresh_gallilex(args.db, documents)
        elif args.command == "refresh-codex":
            from tools.sources.codex import read_gazette_links
            result = refresh_codex(args.db, read_gazette_links())
        elif args.command == "refresh-etaamb":
            from tools.search_sources import etaamb_documents
            documents = etaamb_documents(args.etaamb_catalog, args.etaamb_text_dir, args.etaamb_signed_evidence)
            result = refresh_metadata(args.db, "etaamb", (document for document in documents if document.body))
        elif args.command == "append-rulings":
            from tools.search_sources import ruling_documents
            if not (args.court_catalog or args.court_press or args.cassation_dir or args.competition_catalog
                    or args.council_dir or args.unia_dir or args.labour_dir):
                raise ValueError("specify at least one source of rulings")
            result = append_index(args.db, ruling_documents(args))
        elif args.command == "append-publications":
            from tools.search_sources import etaamb_documents, official_documents, pdg_gazette_documents, wallex_index_documents
            regional = wallex_index_documents(args, args.wallex_archive)
            etaamb = (etaamb_documents(args.etaamb_catalog, args.etaamb_text_dir, args.etaamb_signed_evidence)
                      if args.etaamb_catalog.is_file() else ())
            pdg = pdg_gazette_documents(args.pdg_gazette)
            result = append_index(args.db, chain(official_documents(args.official_publications), regional, etaamb, pdg))
        elif args.command == "model":
            from tools.search_vectors import download_model
            result = download_model(args.model_dir)
        else:
            result = open_index(args)
    except (OSError, sqlite3.Error, ValueError, ImportError) as error:
        parser.exit(1, f"search: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def open_index(args):
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("BEGIN")
        generation = connection.execute("SELECT value FROM metadata WHERE name='generation'").fetchone()[0]
        if args.command == "status":
            return {"documents": dict(connection.execute("SELECT source, count(*) FROM documents GROUP BY source")),
                    "rulings": connection.execute("SELECT count(*) FROM documents WHERE kind='Ruling'").fetchone()[0],
                    "with_body": connection.execute("SELECT count(*) FROM document_text WHERE body != ''").fetchone()[0],
                    "vector_file": str(args.db.with_suffix(".npz")),
                    "ruling_vector_file": str(args.db.with_suffix(".rulings.npz")),
                    "legislation_vector_file": str(args.db.with_suffix(".legislation.npz"))}
        if args.command in ("embed", "embed-rulings", "embed-legislation"):
            from tools.search_vectors import embed_index
            if args.command == "embed-rulings":
                return embed_index(connection, ruling_generation(connection), args.db.with_suffix(".rulings.npz"),
                                   args.model_dir, args.threads, rulings=True)
            if args.command == "embed-legislation":
                return embed_index(connection, legislation_generation(connection), args.db.with_suffix(".legislation.npz"),
                                   args.model_dir, args.threads, legislation=True)
            return embed_index(connection, generation, args.db.with_suffix(".npz"), args.model_dir, args.threads)
        semantic = None
        vector_path = args.db.with_suffix(".npz")
        use_vectors = args.mode in ("hybrid", "semantic") or (args.mode == "auto" and vector_path.exists())
        if exact_identifier(args.query) is None and use_vectors:
            from tools.search_vectors import semantic_search
            try:
                ruling_path = args.db.with_suffix(".rulings.npz") if args.kind in (None, "Ruling") else None
                legislation_path = (args.db.with_suffix(".legislation.npz")
                                    if args.kind in (None, "Legislation", "Gazette notice") else None)
                semantic = semantic_search(vector_path, generation, args.model_dir, ruling_path=ruling_path,
                                           ruling_generation=ruling_generation(connection) if ruling_path else None,
                                           legislation_path=legislation_path,
                                           legislation_generation=legislation_generation(connection) if legislation_path else None)
            except (OSError, ValueError, ImportError) as error:
                if args.mode != "auto":
                    raise
                print(f"search: keyword search only ({error})", file=sys.stderr)
        return search(connection, args.query, limit=args.limit, kind=args.kind, source=args.source,
                      language=args.language, from_date=getattr(args, "from_date", None),
                      to_date=getattr(args, "to_date", None), semantic=semantic, keyword=args.mode != "semantic")


if __name__ == "__main__":
    main()
