"""Import the French-language Lex Iterata indexes and confirmed dossier evidence."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass, replace
from datetime import date
import gzip
from html import unescape
import io
import json
from pathlib import Path
import re
import unicodedata

from tools.generate import DOC_DECLARATION, write_all
from tools.records import Document, Node, Snapshot
from tools.sources.legalize import DOSSIER, dossier_code, norm_label

BASE = "https://refli.be/fr/lex"
SNAPSHOT = Path("data/refli.json.gz")
CATEGORIES = {"order": "arrete", "decree": "decret", "law": "loi", "ordinance": "ordonnance"}
IDENTIFIER = r"[0-9]{4}[0-9A-Z]{6}"
CODED_ID = 10**17
INDEX_ROW = re.compile(
    r'<div class="mb-grow"><p>(.*?)</p>.*?<small>Publié le \d{2}-\d{2}-\d{4}\s*(.*?)</small>', re.S)
DETAIL_LINK = re.compile(r'href="/fr/lex/(' + IDENTIFIER + r')"')
ELI_LINK = re.compile(
    r'href="https?://www\.ejustice\.just\.fgov\.be/eli/([a-z]+)/'
    r'(\d{4})/(\d\d)/(\d\d)/(' + IDENTIFIER + r')/(?:justel|moniteur)"')
DETAIL_TITLE = re.compile(r'<h1 class="mb-title">(.*?)</h1>', re.S)
FIELD = re.compile(r"<dt>([^<]+)</dt><dd>(.*?)</dd>", re.S)
ARTICLE = re.compile(r'<p id="art-[^"]+"><span class="article">Art(?:icle|\.)\s+([^<]+)</span>([^<]*)')


def plain(value: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]*>", "", value)).split())


def folded(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))


def classify_entry(category: str, title: str, authority: str) -> str:
    heading = re.sub(r"^\d{1,2}(?:er)?\s+\S+\s+\d{4}\s*\.\s*[-–—]\s*", "", folded(title))
    government_order = heading.startswith(("arrete du gouvernement", "arrete de l'executif"))
    issuer = folded(authority)
    if category == "order" and heading.startswith("arrete royal"):
        return "Royal decree"
    for label, jurisdiction in (
        ("German-speaking Community", r"communaute germanophone"),
        ("Brussels", r"(?:region de )?bruxelles.capitale|region bruxelloise|bruxellois"),
        ("Wallonia", r"gouvernement wallon|region wallonne|service public de wallonie|wallon\b"),
        ("Flanders", r"gouvernement flamand|autorite flamande|communaute flamande|flamand\b"),
        ("French Community", r"communaute francaise|federation wallonie.bruxelles"),
    ):
        if re.search(jurisdiction, issuer) or re.match(
                r"arrete (?:du gouvernement|de l'executif|ministeriel)\s+"
                r"(?:de la |de l'|de )?" + jurisdiction, heading):
            if category == "decree":
                return f"{label} decree"
            if heading.startswith("arrete ministeriel"):
                return f"{label} ministerial order"
            if government_order:
                return f"{label} government order"
            return f"{label} {category}"
    if category == "order" and heading.startswith("arrete ministeriel"):
        if (issuer.startswith(("service public federal", "ministere ", "service public de programmation"))
                or issuer in {
                    "finances", "justice", "interieur", "defense", "securite sociale",
                    "emploi et travail", "affaires economiques", "affaires etrangeres",
                }):
            return "Federal ministerial decree"
        return "Ministerial order, issuer unclassified"
    return category.capitalize()


@dataclass(frozen=True)
class Entry:
    identifier: str
    date: str
    kind: str
    authority: str
    dossier: str = ""
    articles: tuple = ()

    @property
    def sid(self) -> int:
        return int(self.identifier) if self.identifier.isdigit() else CODED_ID + int(self.identifier, 36)

    def document(self) -> Document:
        nodes = tuple(Node(i, "article", label, 0, True, (), 0) for i, label in enumerate(self.articles, 1))
        return Document("refli", self.sid, int(self.identifier) if self.identifier.isdigit() else 0,
                        self.kind, "", self.date, self.kind in ("Royal decree", "Federal ministerial decree"),
                        bool(nodes), False, nodes)


def parse_index(page: str, category: str, year: int) -> list[Entry]:
    if f'href="{BASE}/{category}/{year}"' not in page:
        raise ValueError(f"{category}/{year}: unexpected index page")
    entries = []
    for row in page.split('<div class="mb-entry">')[1:]:
        fields, link = INDEX_ROW.search(row), DETAIL_LINK.search(row)
        if not fields or not link:
            raise ValueError(f"{category}/{year}: incomplete index row {len(entries) + 1}")
        kind, identifier = CATEGORIES[category], link[1]
        dates = {"-".join(m.groups()[1:4]) for m in ELI_LINK.finditer(row) if (m[1], m[5]) == (kind, identifier)}
        if len(dates) != 1 or not next(iter(dates)).startswith(f"{year:04d}-"):
            raise ValueError(f"{category}/{year}: inconsistent ELI date for {identifier}")
        title, authority = map(plain, fields.groups())
        entries.append(Entry(identifier, date.fromisoformat(dates.pop()).isoformat(),
                             classify_entry(category, title, authority), authority))
    return entries


def read_evidence(entry: Entry, page: str) -> Entry:
    fields = {name: plain(value) for name, value in FIELD.findall(page)}
    if fields.get("Numéro") != entry.identifier:
        raise ValueError(f"{entry.identifier}: detail page does not confirm the index identifier")
    dossier = fields.get("Dossier numéro", "")
    if not DOSSIER.fullmatch(dossier) or dossier.split("/")[0] != entry.date:
        return entry
    dossier_code(dossier)
    articles = ()
    if fields.get("Texte", "").startswith("Consolidé,"):
        articles = tuple(dict.fromkeys(norm_label(label) for label, following in ARTICLE.findall(page)
                                       if norm_label(label) and not re.match(r"\s*\(?abrogé\b", following, re.I)))
    return replace(entry, dossier=dossier, articles=articles)


def entry_from_detail(identifier: str, page: str) -> Entry | None:
    """Find the act's ELI on detail pages outside the downloaded annual indexes."""
    fields = dict(FIELD.findall(page))
    title = DETAIL_TITLE.search(page)
    eli = ELI_LINK.search(fields.get("Texte", ""))
    if not title or not eli or eli[5] != identifier:
        return None
    category = next((name for name, kind in CATEGORIES.items() if kind == eli[1]), None)
    if category is None:
        return None
    authority = plain(fields.get("Source", ""))
    act_date = date.fromisoformat("-".join(eli.groups()[1:4])).isoformat()
    entry = Entry(identifier, act_date, classify_entry(category, plain(title[1]), authority), authority)
    return read_evidence(entry, page)


def attach_evidence(snapshot: Snapshot, entries: tuple[Entry, ...]) -> Snapshot:
    """Resolve existing citation targets, leaving unverified dossier codes untouched."""
    primary = {doc.sid for doc in snapshot.documents}
    missing = {relation.target for relation in snapshot.art_rels if relation.target not in primary}
    evidence = {}
    for entry in entries:
        if not entry.dossier or entry.sid in primary:
            continue
        key = dossier_code(entry.dossier)
        if key in missing:
            evidence.setdefault(key, []).append(entry)

    documents, labels, relations = {}, {}, []
    for relation in snapshot.art_rels:
        matches = evidence.get(relation.target)
        if matches and len(matches) == 1:
            entry = matches[0]
            if entry.sid not in documents:
                documents[entry.sid] = entry.document()
                labels[entry.sid] = {node.label: node.sid for node in documents[entry.sid].nodes}
            relation = replace(relation, target=entry.sid, art=labels[entry.sid].get(relation.nr, 0))
        relations.append(relation)
    all_docs = primary | documents.keys()
    replaced = {before.target for before, after in zip(snapshot.art_rels, relations)
                if before.target != after.target}
    index = tuple(sorted((set(snapshot.index) - replaced) | all_docs | {r.target for r in relations}))
    return replace(snapshot, documents=snapshot.documents + tuple(documents.values()), index=index,
                   art_rels=tuple(relations), not_fetched=sum(r.target not in all_docs for r in relations))


def read_snapshot(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        data = json.load(file)
    entries = tuple(Entry(**{**row, "articles": tuple(row.get("articles", ()))}) for row in data["entries"])
    for entry in entries:
        if not re.fullmatch(IDENTIFIER, entry.identifier) or entry.date != date.fromisoformat(entry.date).isoformat():
            raise ValueError(f"{path}: invalid identity for {entry.identifier}")
        if entry.dossier and (not DOSSIER.fullmatch(entry.dossier) or entry.dossier.split("/")[0] != entry.date):
            raise ValueError(f"{path}: invalid dossier for {entry.identifier}")
    if not entries or len(entries) != len({entry.sid for entry in entries}):
        raise ValueError(f"{path}: empty catalog or duplicate identifier")
    return data["date"], data["indexes"], entries


def freeze(cache: Path, output: Path, snapshot_date: str):
    indexes, entries = [], {}
    for path in sorted((cache / "index").glob("*.html")):
        category, year = path.stem.split("-")
        rows = parse_index(path.read_text(encoding="utf-8"), category, int(year))
        indexes.append((f"{category}/{year}", len(rows)))
        for entry in rows:
            previous = entries.setdefault(entry.identifier, entry)
            if previous != entry:
                raise ValueError(f"conflicting index entries for {entry.identifier}")
    for path in sorted((cache / "detail").glob("*.html")):
        page = path.read_text(encoding="utf-8")
        index_entry = entries.get(path.stem)
        entry = read_evidence(index_entry, page) if index_entry else entry_from_detail(path.stem, page)
        if entry:
            entries[path.stem] = entry
    if not entries:
        raise ValueError(f"{cache}: no indexed publications")
    rows = []
    for entry in sorted(entries.values(), key=lambda entry: entry.identifier):
        row = {key: value for key, value in asdict(entry).items() if value}
        row.setdefault("authority", "")
        rows.append(row)
    data = {"date": snapshot_date, "indexes": indexes, "entries": rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as file:
        with gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped:
            zipped.write((json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


def numac_ids(directory: Path) -> dict[int, list[int]]:
    by_numac = defaultdict(list)
    for path in sorted(directory.glob("D*.lean")):
        for sid, numac in DOC_DECLARATION.findall(path.read_text(encoding="utf-8")):
            if numac != "0":
                by_numac[int(numac)].append(int(sid))
    return by_numac


def write_codex_links(root: Path, entries: tuple[Entry, ...]) -> int:
    codex_ids = numac_ids(root / "BeLaw/Codex/D")
    path = root / "results/refli/codex_links.csv.gz"
    matched = 0
    with path.open("wb") as file, gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("numac", "codex_id", "dossier"))
            for entry in entries:
                if not entry.identifier.isdigit():
                    continue
                ids = codex_ids.get(entry.sid, ())
                matched += bool(ids)
                writer.writerows((entry.identifier, sid, entry.dossier) for sid in ids)
    return matched


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("."))
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--freeze", type=Path, help="directory with saved index/ and detail/ HTML")
    parser.add_argument("--date", type=date.fromisoformat)
    args = parser.parse_args(argv)
    if args.freeze:
        if not args.date:
            parser.error("--freeze requires --date")
        freeze(args.freeze, args.snapshot, args.date.isoformat())
        return
    snapshot_date, indexes, entries = read_snapshot(args.snapshot)
    primary_ids = numac_ids(args.out / "BeLaw/Justel/D")
    additional = tuple(entry for entry in entries if entry.sid not in primary_ids)
    documents = tuple(entry.document() for entry in additional)
    snapshot = Snapshot("refli", snapshot_date, tuple(sorted(doc.sid for doc in documents)),
                        documents, (), (), 0)
    results = args.out / "results/refli"
    results.mkdir(parents=True, exist_ok=True)
    codex_matches = write_codex_links(args.out, additional)
    counts = write_all(snapshot, args.out, results, docs_per_module=500,
                       extra={"mirror_index_pages": len(indexes),
                              "mirror_index_rows": sum(count for _, count in indexes),
                              "matched_primary_numacs": len(entries) - len(additional),
                              "matched_codex_numacs": codex_matches,
                              "verified_dossiers": sum(bool(entry.dossier) for entry in additional),
                              "documents_with_articles": sum(bool(entry.articles) for entry in additional),
                              "categories": dict(sorted(Counter(entry.kind for entry in additional).items()))})
    print(f"Refli: {counts['documents_with_data']:,} additional identifiers")


if __name__ == "__main__":
    main()
