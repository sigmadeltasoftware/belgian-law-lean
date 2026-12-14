"""Verify publication records in Refli's public Gazette tables of contents."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import date
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from tools.sources.etaamb_catalog import AUDITED_SCOPES
from tools.sources.refli import (DETAIL_LINK, IDENTIFIER, classify_entry, folded, plain,
                                 read_official_publications, unescape)
from tools.sources.wallex_legacy import FRENCH_MONTHS


ROW = re.compile(r'^<div class="mb-num"><p>([1-9]\d*)\.</p></div><div class="mb-grow">\s*<p>(.*?)</p>', re.S)
HEADING = re.compile(r'<h1>(.*?)</h1>', re.S)
ISSUE = re.compile(r'<h4 id="section-\d+">Édition\s+([1-9]\d*)\s*·')
PUBLICATION_LINK = re.compile(r'<a href="([^"]+)">Moniteur</a>')
PRINTED_PAGE = re.compile(r'Page ([1-9]\d*)(?:\s*·\s*(.*))?$')
ADOPTED = re.compile(r'^(\d{1,2})(?:er)? (' + '|'.join(FRENCH_MONTHS) + r') (\d{4})\s*\.?\s*[-–—]\s*')


def day_records(page, published):
    publication_day = date.fromisoformat(published)
    label = re.search(r'^moniteur belge du (\d{1,2})(?:er)? (\S+) (\d{4})$',
                      folded(plain(heading[1]))) if (heading := HEADING.search(page)) else None
    if not label or (int(label[1]), label[2], int(label[3])) != (
            publication_day.day, FRENCH_MONTHS[publication_day.month - 1], publication_day.year):
        raise ValueError(f"{published}: mismatched Gazette edition heading")
    segments = page.split('<div class="mb-entry">')
    if len(segments) == 1:
        raise ValueError(f"{published}: Gazette table of contents is empty")
    results = []
    issue, ordinal = 1, 0
    for position, card in enumerate(segments[1:], 1):
        edition = ISSUE.findall(segments[position - 1])
        if edition and int(edition[-1]) != issue:
            issue, ordinal = int(edition[-1]), 0
        ordinal += 1
        header = ROW.match(card)
        links = PUBLICATION_LINK.findall(card)
        # A section without a heading can open an issue before its next section names it.
        if header and header[1] == "1" and ordinal > 1 and position + 1 < len(segments):
            following = ROW.match(segments[position + 1])
            if following and following[1] == "2" and ISSUE.findall(card) == [str(issue + 1)]:
                issue, ordinal = issue + 1, 1
        if not header or int(header[1]) != ordinal or len(links) != 1:
            raise ValueError(f"{published}: incomplete Gazette row {position}")
        original = unescape(links[0])
        link = urlsplit(original)
        params = parse_qs(link.query)
        numbers = params.get("numac_search", [])
        local = DETAIL_LINK.findall(card.split("</div></div></div>", 1)[0])
        if (link.scheme != "https" or link.netloc != "www.ejustice.just.fgov.be" or link.path != "/cgi/article.pl"
                or params.get("sum_date") != [published] or len(numbers) != 1 or not re.fullmatch(IDENTIFIER, numbers[0])
                or local and local != numbers):
            raise ValueError(f"{published}: inconsistent publication link at row {position}")
        title = plain(header[2])
        printed = re.search(r'<p><small>(.*?)</small>', card, re.S)
        locator = PRINTED_PAGE.fullmatch(plain(printed[1])) if printed else None
        authority = (locator[2] or "") if locator else ""
        adopted = ""
        if stamp := ADOPTED.match(folded(title)):
            adopted = date(int(stamp[3]), FRENCH_MONTHS.index(stamp[2]) + 1, int(stamp[1])).isoformat()
        classified_title = ADOPTED.sub('', folded(title), count=1)
        kind = ""
        for prefix, category in (("arrete", "order"), ("decret", "decree"), ("ordonnance", "ordinance"), ("loi", "law")):
            if re.match(rf"{prefix}\b", classified_title):
                kind = classify_entry(category, classified_title, authority)
                break
        results.append(dict(identifier=numbers[0], date=adopted, gazette_date=published, gazette_issue=issue,
                            gazette_page=int(locator[1]) if locator else 0, authority=authority,
                            title=title, kind=kind, url=original))
    return results


def compare(directory, dates_file, database, previous, supplements, report, days):
    dates = sorted({date.fromisoformat(line).isoformat() for line in dates_file.read_text().splitlines() if line.strip()})
    found, day_report = [], []
    for day in dates:
        source = f"https://refli.be/fr/lex/journal/{day.replace('-', '/')}"
        checksum, records = "", []
        try:
            raw = (directory / f"{day}.html").read_bytes()
            checksum = hashlib.sha256(raw).hexdigest()
            records = day_records(raw.decode(), day)
        except FileNotFoundError:
            state = "unavailable"
        except ValueError as error:
            print(error)
            state = "unverified"
        else:
            state = "verified"
        day_report.append((day, source, checksum, state, len(records)))
        found.extend(dict(record, catalog_source=source, catalog_sha256=checksum) for record in records)

    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        existing = defaultdict(set)
        for number, adopted in connection.execute("SELECT DISTINCT numac, date FROM documents WHERE numac <> ''"):
            existing[number].add(adopted)
    old = json.loads(previous.read_text(encoding="utf-8"))
    old_numbers = {row["identifier"] for row in old}
    scoped = [row for row in found if row["kind"] in AUDITED_SCOPES]
    multiplicity = Counter(row["identifier"] for row in found)
    output = []
    counts = Counter()
    for row in scoped:
        number, adopted = row["identifier"], row["date"]
        dates_in_search = existing.get(number, set())
        if number in old_numbers or adopted and adopted in dates_in_search:
            status = "present"
        elif dates_in_search:
            status = "present-identifier"
        elif not row["gazette_page"] or not "" < adopted <= row["gazette_date"]:
            status = "unverified-adoption-or-page"
        elif multiplicity[number] != 1:
            status = "repeated-identifier"
        else:
            status = "new"
            output.append(dict(row, articles=[]))
        row["status"] = status
        counts[status] += 1

    with TemporaryDirectory(dir=supplements.parent) as work:
        pending = Path(work) / supplements.name
        pending.write_text(json.dumps(old + output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        list(read_official_publications(pending))
        pending.replace(supplements)
    with gzip.GzipFile(report, "wb", mtime=0) as stream:
        header = ("identifier", "date", "gazette_date", "gazette_issue", "gazette_page", "authority", "title", "kind",
                  "url", "catalog_source", "catalog_sha256", "status")
        with io.TextIOWrapper(stream, encoding="utf-8", newline="") as text:
            writer = csv.DictWriter(text, fieldnames=header, lineterminator="\n")
            writer.writeheader()
            writer.writerows(scoped)
    with days.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("published", "source", "sha256", "status", "cards"))
        writer.writerows(day_report)
    print(dict(Counter(row[3] for row in day_report)), dict(counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--dates-file", required=True, type=Path)
    parser.add_argument("--db", type=Path, default=Path("cache/search.sqlite"))
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--supplements", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--days", required=True, type=Path)
    args = parser.parse_args()
    compare(args.directory, args.dates_file, args.db, args.previous, args.supplements, args.report, args.days)


if __name__ == "__main__":
    main()
