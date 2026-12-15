"""Read dated publication cards from the public Etaamb Gazette mirror."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from dataclasses import astuple, dataclass, fields, replace
from datetime import date, datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from tools.fetch import FetchError, Fetcher
from tools.sources.refli import Entry, IDENTIFIER, WALLEX_ARTICLE_EVIDENCE, classify_entry, folded, plain, read_article_evidence


HOST = "https://etaamb.openjustice.be"
SIGNED_EVIDENCE = Path("data/etaamb-signed-texts.json")
CARD = re.compile(r'<a href="(' + re.escape(HOST) + r'/(fr|nl)/[^"/]+_n(' + IDENTIFIER
                  + r')\.html)" class="doclink day_list">(.*?)</a>', re.S)
TYPE_COUNT = re.compile(r'<li><a href="#[^"]+">(.*?) \(([1-9][0-9]*)\)</a></li>')
MONTH_LINK = re.compile(r'<a href="' + re.escape(HOST) + r'/fr/pub/(\d{4})/(\d{2})\.html">')
DAY_LINK = re.compile(r'<a href="' + re.escape(HOST) + r'/fr/pub/(\d{4})/(\d{2})/(\d{2})\.html">')
AUDITED_SCOPES = {
    "Royal decree", "Federal ministerial decree", "Brussels government order",
    "Wallonia government order", "German-speaking Community government order", "German-speaking Community decree",
}
AUDIT_STATUSES = {"new-order", "new-undated", "date-conflict", "present", "present-identifier", "incomplete-title"}


@dataclass(frozen=True)
class Publication:
    numac: str
    date: str
    published: str
    language: str
    kind: str
    authority: str
    title: str
    url: str


@dataclass(frozen=True)
class Comparison:
    publication: Publication
    category: str
    status: str


def publication_url(day, language):
    return f"{HOST}/{language}/pub/{day.replace('-', '/')}.html"


def day_publications(page, day, language):
    url = publication_url(day, language)
    if f'<a href="{url}" class="selected_lang">' not in page or '<div id="day_table">' not in page:
        raise ValueError(f"{url}: unexpected publication listing")
    expected = Counter({plain(kind): int(count) for kind, count in TYPE_COUNT.findall(page)})
    observed, identifiers, results = Counter(), set(), []
    for link, lang, number, card in CARD.findall(page):
        serials = re.findall(r'<span class="cell numac firstcol">(.*?)</span>', card)
        dates = re.findall(r'<span class="cell date firstcol">(.*?)</span>', card)
        kind = re.search(r'<span class="cell type firstcol">(.*?)</span>', card)
        authority = re.search(r'<span class="source">(.*?)</span>', card)
        title = re.search(r'<span class="cell maintitle">(.*?)</span>', card, re.S)
        if (lang != language or number in identifiers or serials != [number]
                or f'id="d_{number}"' not in card or len(dates) != 2 or not (kind and authority and title)):
            raise ValueError(f"{url}: inconsistent publication card for {number}")
        promulgation, publication = dates
        if datetime.strptime(publication, "%d/%m/%Y").date().isoformat() != day:
            raise ValueError(f"{url}: wrong publication date for {number}")
        adopted = "" if promulgation == "--" else datetime.strptime(promulgation, "%d/%m/%Y").date().isoformat()
        document_type = plain(kind[1])
        identifiers.add(number)
        observed[document_type] += 1
        results.append(Publication(number, adopted, day, language, document_type, plain(authority[1]),
                                   plain(title[1]), link))
    if not results or expected != observed or page.count('class="doclink day_list"') != len(results):
        raise ValueError(f"{url}: listing counts differ from the displayed totals ({expected} / {observed})")
    return results


def publication_days(fetcher, start, through):
    home = fetcher.get_text(f"{HOST}/fr/")
    months = sorted({(int(year), int(month)) for year, month in MONTH_LINK.findall(home)
                     if (start.year, start.month) <= (int(year), int(month)) <= (through.year, through.month)})
    for year, month in months:
        prefix = f"{year:04d}/{month:02d}"
        page = fetcher.get_text(f"{HOST}/fr/pub/{prefix}.html")
        for day in sorted({date(*map(int, parts)) for parts in DAY_LINK.findall(page)}):
            if (day.year, day.month) == (year, month) and start <= day <= through:
                yield day.isoformat()


def publication_scope(publication):
    kind = folded(publication.kind)
    if kind == "arrete de la communaute germanophone":
        return "German-speaking Community government order"
    if kind == "decret" or kind.startswith("decret de la communaute germanophone"):
        return classify_entry("decree", publication.title, publication.authority)
    return classify_entry("order", publication.kind, publication.authority) if kind.startswith("arrete ") else ""


def compare_publications(publications, existing):
    by_numac = defaultdict(list)
    for row in publications:
        by_numac[row.numac].append(row)
    for rows in by_numac.values():
        french = next((row for row in rows if row.language == "fr"), None)
        if french is None or (category := publication_scope(french)) not in AUDITED_SCOPES:
            continue
        prior = existing.get(french.numac, set())
        dates = {(row.date, row.published) for row in rows}
        if len(dates) != 1 or (french.date and french.date > french.published):
            status = "date-conflict"
        elif french.date and french.date in prior:
            status = "present"
        elif prior:
            status = "date-conflict" if french.date and "" not in prior else "present-identifier"
        else:
            status = "new-order" if french.date else "new-undated"
        yield from (Comparison(row, category, status if row.title else "incomplete-title") for row in rows)


def read_publication(row):
    publication = Publication(*(row[field.name] for field in fields(Publication)))
    if (publication.language not in ("fr", "nl") or not re.fullmatch(IDENTIFIER, publication.numac)
            or not re.fullmatch(rf"{re.escape(HOST)}/{publication.language}/[^/]+_n{publication.numac}\.html",
                                publication.url)
            or date.fromisoformat(publication.published).isoformat() != publication.published
            or publication.date and date.fromisoformat(publication.date).isoformat() != publication.date):
        raise ValueError(f"{publication.url}: invalid Gazette catalog record")
    return publication


def compared_publications(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        seen = set()
        for row in csv.DictReader(stream):
            publication = read_publication(row)
            category, status = row["category"], row["status"]
            key = (publication.numac, publication.date, publication.published, publication.language)
            if (category not in AUDITED_SCOPES or status not in AUDIT_STATUSES or key in seen
                    or status.startswith("new-") and not publication.title
                    or status == "new-order" and not "" < publication.date <= publication.published
                    or status == "new-undated" and publication.date
                    or publication.language == "fr" and publication_scope(publication) != category):
                raise ValueError(f"{path}: inconsistent Gazette comparison for {publication.numac}")
            seen.add(key)
            yield Comparison(publication, category, status)


def read_signed_evidence(path):
    from tools.sources.article_evidence import signed_article_labels

    evidence = {}
    if path.is_file():
        for row in json.loads(path.read_text(encoding="utf-8")):
            number, articles = row["identifier"], tuple(row["articles"])
            catalog_date = row.get("catalog_date")
            if (not re.fullmatch(IDENTIFIER, number) or number in evidence
                    or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                    or not signed_article_labels(articles, extract=row.get("extract") is True)
                    or catalog_date is not None and (catalog_date == row["date"]
                                                     or row["date"] > row["published"]
                                                     or any(date.fromisoformat(day).isoformat() != day
                                                            for day in (catalog_date, row["date"], row["published"])))):
                raise ValueError(f"{path}: invalid signed article evidence for {number}")
            evidence[number] = row
    return evidence


def verify_signed_locator(publication, evidence):
    if (publication.language != "fr" or
            (publication.numac, publication.date, publication.published, publication.url) !=
            (evidence["identifier"], evidence["date"], evidence["published"], evidence["url"])):
        raise ValueError(f"{publication.url}: inconsistent signed publication locator")


def supplemental_publications(comparison, evidence):
    for row in compared_publications(comparison):
        publication = row.publication
        if row.status == "date-conflict" and publication.language == "fr":
            signed = evidence.get(publication.numac, {})
            if signed.get("catalog_date") == publication.date:
                publication = replace(publication, date=signed["date"])
                verify_signed_locator(publication, signed)
                row = Comparison(publication, row.category, "new-order")
        if row.status in {"new-order", "new-undated"}:
            yield row


def verified_signed_copy(publication, evidence, raw):
    from tools.sources.article_evidence import etaamb_signed_act

    verify_signed_locator(publication, evidence)
    if hashlib.sha256(raw).hexdigest() != evidence["sha256"]:
        raise ValueError(f"{publication.url}: source checksum differs")
    page = re.sub(r"[\udc80-\udcff]", lambda match: bytes([ord(match[0]) - 0xDC00]).decode("cp1252", "replace"),
                  raw.decode("utf-8", "surrogateescape"))
    canonical = re.findall(r'<meta property="og:url" content="([^"]+)"', page)
    adopted = re.findall(r'"legislationDate"\s*:\s*"([^"]+)"', page)
    published = re.findall(r'"datePublished"\s*:\s*"([^"]+)"', page)
    title = re.search(r'<h1 class="doc_title">(.*?)</h1>', page, re.S)
    catalog_date = evidence.get("catalog_date", publication.date)
    if (canonical != [publication.url] or adopted != [catalog_date] or published != [publication.published]
            or not title or folded(plain(title[1])) != folded(publication.title)):
        raise ValueError(f"{publication.url}: signed publication identity differs")
    extract = evidence.get("extract") is True
    if extract and not re.search(r"[.\s–—-]extrait\.?$", folded(plain(title[1]))):
        raise ValueError(f"{publication.url}: the publication title does not identify a signed extract")
    signed = etaamb_signed_act(publication.numac, page, extract=extract)
    if signed is None or signed.headings != tuple(evidence["articles"]) or not signed.body:
        raise ValueError(f"{publication.url}: signed text does not confirm the reviewed article headings")
    if catalog_date != publication.date and signed.date != publication.date:
        raise ValueError(f"{publication.url}: signature date does not confirm the corrected adoption date")
    return signed


def write_comparison(catalogs, database, output, *, previous=None):
    existing = defaultdict(set)
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        for number, day in connection.execute("SELECT numac, date FROM documents WHERE numac<>'' AND source!='etaamb'"):
            existing[number].add(day)
    prior = {row.publication: row for row in compared_publications(previous)} if previous else {}
    publications = {(row.numac, row.date, row.published, row.language): row for row in prior}
    for catalog in catalogs:
        with catalog.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                publication = read_publication(row)
                key = (publication.numac, publication.date, publication.published, publication.language)
                publications.setdefault(key, publication)
    comparisons = [prior.get(row.publication, row) for row in compare_publications(publications.values(), existing)]
    if not comparisons:
        raise ValueError("the supplied calendars contain no orders in the audited categories")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        temporary = Path(temp) / output.name
        with temporary.open("wb") as file, gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped:
            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow([field.name for field in fields(Publication)] + ["category", "status"])
                for comparison in comparisons:
                    writer.writerow((*astuple(comparison.publication), comparison.category, comparison.status))
        list(compared_publications(temporary))
        temporary.replace(output)
    print(dict(Counter(row.status for row in comparisons if row.publication.language == "fr")))


def generate_lean(comparison, output, *, historical_evidence=WALLEX_ARTICLE_EVIDENCE, signed_evidence=SIGNED_EVIDENCE):
    from tools.generate import write_all
    from tools.records import Snapshot

    documents, editions = {}, []
    archived = read_article_evidence(historical_evidence) if historical_evidence.is_file() else {}
    signed = read_signed_evidence(signed_evidence)
    wallex_articles = signed_articles = 0
    for row in supplemental_publications(comparison, signed):
        publication = row.publication
        if publication.language != "fr":
            continue
        kind = row.category if row.status == "new-order" else "Gazette publication"
        entry = Entry(publication.numac, publication.date, kind, publication.authority)
        reviewed = archived.get(publication.numac) if row.status == "new-order" else None
        original = signed.get(publication.numac) if row.status == "new-order" else None
        historical = reviewed.historical_articles if reviewed else ()
        if original:
            verify_signed_locator(publication, original)
            signed_articles += len(original["articles"])
            wallex_articles += len(set(historical) - set(original["articles"]))
            historical = tuple(dict.fromkeys((*original["articles"], *historical)))
        else:
            wallex_articles += len(historical)
        document = entry.document(historical_articles=historical)
        documents[entry.sid] = replace(document, source="etaamb", title=publication.title)
        editions.append(publication.published)
    if not documents:
        raise ValueError("the comparison contains no supplemental Gazette publications")
    snapshot = Snapshot("etaamb", max(editions), tuple(sorted(documents)), tuple(documents.values()), (), (), 0)
    results = output / "results/etaamb"
    results.mkdir(parents=True, exist_ok=True)
    counts = write_all(snapshot, output, results, docs_per_module=500,
                       extra={"wallex_historical_articles": wallex_articles, "gazette_signed_articles": signed_articles})
    print(f"Etaamb: {counts['documents_with_data']:,} additional identifiers")


def collect(args):
    fetcher = Fetcher(args.cache, min_interval=1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.dates_file:
        days = sorted({date.fromisoformat(line).isoformat()
                       for line in args.dates_file.read_text().splitlines() if line.strip()})
    else:
        days = publication_days(fetcher, args.start, args.through)
    with TemporaryDirectory(dir=args.out.parent) as temp:
        output = Path(temp) / args.out.name
        day_audit = output.with_suffix(".days.csv")
        with (output.open("w", encoding="utf-8", newline="") as stream,
              day_audit.open("w", encoding="utf-8", newline="") as audit):
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(field.name for field in fields(Publication))
            log = csv.writer(audit, lineterminator="\n")
            log.writerow(("published", "language", "cards", "status", "page_sha256"))
            seen, errors = set(), []
            for day in days:
                for language in args.language or ["fr", "nl"]:
                    checksum = ""
                    try:
                        page = fetcher.get_text(publication_url(day, language))
                        checksum = hashlib.sha256(page.encode()).hexdigest()
                        documents = day_publications(page, day, language)
                    except (FetchError, ValueError) as error:
                        errors.append((day, language))
                        log.writerow((day, language, 0, "unverified", checksum))
                        print(f"{day} ({language}): {error}", flush=True)
                        continue
                    log.writerow((day, language, len(documents), "verified", checksum))
                    for document in documents:
                        identity = (document.numac, document.published, document.language)
                        if identity not in seen:
                            writer.writerow(astuple(document))
                            seen.add(identity)
                print(f"{day}: {len(seen):,} publication records", flush=True)
        if not seen or (errors and not args.allow_incomplete):
            raise SystemExit(f"Catalog incomplete: {len(seen):,} records, {len(errors):,} failed day pages")
        output.replace(args.out)
        day_audit.replace(args.out.with_suffix(".days.csv"))
        print(f"{len(seen):,} verified records, {len(errors):,} unverified day pages", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(dest="action", required=True)
    scrape = action.add_parser("collect", help="cache and parse the dated public listings")
    scrape.add_argument("--from", dest="start", type=date.fromisoformat)
    scrape.add_argument("--through", type=date.fromisoformat)
    scrape.add_argument("--dates-file", type=Path, help="read one known Gazette edition date per line")
    scrape.add_argument("--cache", type=Path, default=Path("cache/etaamb-catalog"))
    scrape.add_argument("--out", type=Path, required=True)
    scrape.add_argument("--language", action="append", choices=("fr", "nl"))
    scrape.add_argument("--allow-incomplete", action="store_true",
                        help="save verified cards and list unverified dates in the day audit")
    compare = action.add_parser("compare", help="freeze the overlap with indexed sources")
    compare.add_argument("catalog", nargs="+", type=Path)
    compare.add_argument("--db", type=Path, default=Path("cache/search.sqlite"))
    compare.add_argument("--previous", type=Path, help="retain the earlier frozen comparison when adding coverage")
    compare.add_argument("--out", type=Path, required=True)
    generate = action.add_parser("generate", help="generate Lean metadata from the comparison")
    generate.add_argument("comparison", type=Path)
    generate.add_argument("--out", type=Path, default=Path("."))
    generate.add_argument("--historical-evidence", type=Path, default=WALLEX_ARTICLE_EVIDENCE)
    generate.add_argument("--signed-evidence", type=Path, default=SIGNED_EVIDENCE)
    args = parser.parse_args()
    if args.action == "collect":
        if (args.dates_file and (args.start or args.through)
                or not args.dates_file and not (args.start and args.through)):
            parser.error("collect requires --dates-file or both --from and --through")
        if args.start and args.start > args.through:
            parser.error("--from follows --through")
        collect(args)
    elif args.action == "compare":
        write_comparison(args.catalog, args.db, args.out, previous=args.previous)
    else:
        generate_lean(args.comparison, args.out, historical_evidence=args.historical_evidence,
                      signed_evidence=args.signed_evidence)


if __name__ == "__main__":
    main()
