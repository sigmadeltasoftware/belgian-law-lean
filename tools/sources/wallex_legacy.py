"""Match cached legacy Wallex listings to the Gazette using their publication locators."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import date
import gzip
import hashlib
from itertools import islice
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from tools.fetch import FetchError, Fetcher
from tools.sources import iterata, refli, wallex


CANONICAL = re.compile(r'<meta property="og:url" content="([^"]+)"')
PAGE_TITLE = re.compile(r'<div id="title"[^>]*>(.*?)</div>', re.S)
METADATA = re.compile(r'<div class="metadatas-container">(.*?)<div class="data-container">', re.S)
LOCATOR = re.compile(r"M\.B\. du (\d{2})/(\d{2})/(\d{4}), p\. (\d+)\b")
ARCHIVE_NOTE = re.compile(
    r"(?:\s*(?:\(note\s*:\s*(?:consultation des versions antérieur(?:es?)?|(?:cet arrêté est )?abrogé)"
    r"\b[^()]*\)\.?|<annul[eé](?: partiellement)? par l['’]arrêt\b[^<>]*>))+\s*$", re.I)
EXECUTIVE_NAME = re.compile(r"^arrete de l executif(?: regional wallon| wallon)?(?= |$)")
FRENCH_MONTHS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
                 "aout", "septembre", "octobre", "novembre", "decembre")


@dataclass(frozen=True)
class GazetteOrder:
    numac: str
    publication: str
    page: str


def order_title(title):
    title = ARCHIVE_NOTE.sub("", title.strip('"'))
    normalized = " ".join(re.findall(r"[^\W_]+", refli.folded(title)))
    return EXECUTIVE_NAME.sub("arrete", normalized, count=1)


def archive_orders(archive, wanted):
    orders = defaultdict(list)
    days = {day for day, _ in wanted}
    for numac, text in iterata.archive_markdown(archive):
        if not text or not text.startswith("---\n"):
            continue
        opening, sep, _ = text.removeprefix("---\n").partition("\n---\n")
        if not sep:
            continue
        fields = dict(iterata.FRONT_FIELD.findall(opening))
        day = fields.get("date", "")
        if day not in days:
            continue
        key = (day, order_title(fields.get("title-fr", "")))
        if key not in wanted or not fields.get("page", "").isdigit() or not fields.get("publication"):
            continue
        record = iterata.parse_markdown(numac, text)
        if record and record.date == day:
            orders[key].append(GazetteOrder(numac, fields["publication"], fields["page"]))
    return orders


def resolve_legacy(day, title, source, html, orders):
    promulgated = date.fromisoformat(day)
    title_node = PAGE_TITLE.search(html)
    actual_title = order_title(refli.plain(title_node[1])) if title_node else ""
    actual_title = re.sub(r"^(\d{1,2})(?:er)? ", lambda match: f"{int(match[1])} ", actual_title)
    subject = order_title(title)
    date_prefix = f"{promulgated.day} {FRENCH_MONTHS[promulgated.month - 1]} {promulgated.year} "
    if (CANONICAL.findall(html) != [source] or not actual_title.startswith(date_prefix)
            or order_title(actual_title.removeprefix(date_prefix)) != subject):
        return "", "", "", "page-identity-error"
    section = METADATA.search(html)
    locators = set(LOCATOR.findall(refli.plain(section[1]))) if section else set()
    if len(locators) != 1:
        return "", "", "", "unverified-locator"
    stamp_day, month, year, page = locators.pop()
    try:
        publication = date(int(year), int(month), int(stamp_day)).isoformat()
    except ValueError:
        return "", "", "", "unverified-locator"
    matches = {order.numac for order in orders.get((day, subject), ())
               if (order.publication, order.page) == (publication, page)}
    if len(matches) == 1:
        return matches.pop(), publication, page, "present"
    return "", publication, page, "ambiguous" if matches else "unmatched"


def legacy_listings(inventory, cache):
    prefix = wallex.BASE + "/fr"
    suffix = ".listing.html.ajax"
    with gzip.open(inventory, "rt", encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            listing = record["listing"]
            if not listing.startswith(prefix) or not listing.endswith(suffix):
                raise ValueError(f"{inventory}: invalid listing {listing}")
            path = listing[len(prefix):-len(suffix)]
            if not wallex.ACT_PATH.fullmatch(path):
                raise ValueError(f"{inventory}: invalid Wallex act path {path}")
            if not cache.cached_text(listing):
                continue
            act = wallex.Act(record["wallex_id"], date.fromisoformat(record["promulgation_date"]), path)
            numac, title, source, status = wallex.compare_order(act, listing, cache.get_text, {})
            if status == "without-numac":
                yield act, title, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=Path("results/coverage/wallex-order-records-1980-2026.csv.gz"))
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--cache", type=Path, default=Path("cache/wallex-catalog"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, help="check the first N available legacy cards")
    args = parser.parse_args()
    client = Fetcher(args.cache, min_interval=3)
    records = list(islice(legacy_listings(args.inventory, client), args.limit))
    orders = archive_orders(args.archive, {(act.day.isoformat(), order_title(title)) for act, title, _ in records})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    with TemporaryDirectory(dir=args.out.parent) as work:
        temporary = Path(work) / args.out.name
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("wallex_id", "promulgation_date", "title", "source", "numac", "gazette_publication",
                             "gazette_page", "status", "page_sha256"))
            for number, (act, title, source) in enumerate(records, 1):
                try:
                    html = client.get_text(source)
                except FetchError as error:
                    print(f"{act.uid}: {error}", flush=True)
                    result = ("", "", "", "page-error")
                    digest = ""
                else:
                    result = resolve_legacy(act.day.isoformat(), title, source, html, orders)
                    digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
                writer.writerow((act.uid, act.day, title, source, *result, digest))
                counts[result[-1]] += 1
                if number % 25 == 0:
                    print(f"{number}/{len(records)} legacy pages checked", flush=True)
        temporary.replace(args.out)
    print(dict(counts))


if __name__ == "__main__":
    main()
