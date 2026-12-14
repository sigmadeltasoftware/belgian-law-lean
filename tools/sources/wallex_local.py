"""Keep verified Wallex records whose Gazette number is unresolved."""

import argparse
import csv
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
from uuid import UUID

from tools.fetch import Fetcher
from tools.generate import write_all
from tools.records import Document, Node, Snapshot
from tools.sources import refli, wallex, wallex_legacy


MANIFEST = Path("data/wallex-local-orders.json")
INVENTORY = Path("results/coverage/wallex-order-records-1980-2026.csv.gz")
LISTING_PREFIX = wallex.BASE + "/fr"
LISTING_SUFFIX = ".listing.html.ajax"
KIND = "Walloon government order"


def identifier_for(uid):
    return "WALLEX" + uid.hex.upper()


def read_orders(path):
    seen = set()
    for row in json.loads(path.read_text(encoding="utf-8")):
        uid = UUID(row["wallex_id"])
        day = date.fromisoformat(row["date"])
        listing = row["listing"]
        location = listing.removeprefix(LISTING_PREFIX).removesuffix(LISTING_SUFFIX)
        source = row["url"].removeprefix(wallex.BASE)
        if (row["wallex_id"] != str(uid) or uid in seen or day.isoformat() != row["date"]
                or not listing.startswith(LISTING_PREFIX) or not listing.endswith(LISTING_SUFFIX)
                or not wallex.ACT_PATH.fullmatch(location) or not row["url"].startswith(wallex.BASE)
                or not (wallex.LEGACY.fullmatch(source) or wallex.LOCAL_ELI.fullmatch(source) or wallex.ELI.fullmatch(source))
                or not row["title"].strip() or type(row["archived"]) is not bool
                or any(not re.fullmatch(r"[a-f0-9]{64}", row[field]) for field in ("sha256", "listing_sha256"))
                or not isinstance(row["articles"], list)
                or any(not label or label != refli.norm_label(label) for label in row["articles"])):
            raise ValueError(f"{path}: invalid local Wallex record for {uid}")
        seen.add(uid)
        yield uid, wallex.Act(str(uid), day, location), row


def article_evidence(page):
    labels = [match[1] + (match[2] or "") for heading in wallex_legacy.ARTICLE_TITLE.findall(page)
              if (match := wallex_legacy.ARTICLE_LABEL.fullmatch(refli.plain(heading)))]
    archived = tuple(map(refli.plain, wallex_legacy.VERSION_ALERT.findall(page))) == (wallex_legacy.ARCHIVED_VERSION,)
    return list(dict.fromkeys(labels)), archived


def verify_pages(act, record, card, page):
    title, url = record["title"], record["url"]
    if wallex.listing_identity(act, card)[1:] != (title, url):
        raise ValueError(f"{url}: Wallex listing identity differs from the manifest")
    _, published, printed_page, status = wallex_legacy.resolve_legacy(record["date"], title, url, page, {})
    if (status == "page-identity-error" or (published, printed_page) != (record["gazette_date"], record["gazette_page"])
            or article_evidence(page) != (record["articles"], record["archived"])):
        raise ValueError(f"{url}: Wallex page identity differs from the manifest")


def search_documents(manifest, directory):
    from tools.search import SearchDocument
    from tools.search_sources import WALLEX_PARAGRAPH

    for uid, act, record in read_orders(manifest):
        identifier = identifier_for(uid)
        raw = (directory / f"{identifier}.html").read_bytes()
        listing = (directory / f"{identifier}.listing.html").read_bytes()
        if (hashlib.sha256(raw).hexdigest(), hashlib.sha256(listing).hexdigest()) != (
                record["sha256"], record["listing_sha256"]):
            raise ValueError(f"{identifier}: local Wallex checksums differ from the manifest")
        page = raw.decode("utf-8")
        verify_pages(act, record, listing.decode("utf-8"), page)
        body = "\n".join(text for item in WALLEX_PARAGRAPH.findall(page) if (text := refli.plain(item)))
        yield SearchDocument("wallex", identifier, "", "", record["date"], "Legislation", "fr",
                             record["title"], record["url"], body, KIND)


def unresolved_cards(audits):
    seen = set()
    for audit in audits:
        with gzip.open(audit, "rt", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row["status"] not in {"unmatched", "unverified-locator", "ambiguous", "disputed-number"}:
                    continue
                uid = UUID(row["wallex_id"])
                if uid in seen:
                    raise ValueError(f"{uid}: duplicate Wallex card in the reconciliation audits")
                seen.add(uid)
                yield uid, row


def freeze(audit, inventory, cache, manifest, directory, *, additional_audits=()):
    with gzip.open(inventory, "rt", encoding="utf-8") as stream:
        listings = {row["wallex_id"]: row for row in csv.DictReader(stream)}
    fetch = Fetcher(cache)
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    for uid, row in unresolved_cards((audit, *additional_audits)):
        known = listings[str(uid)]
        day, listing, url = row["promulgation_date"], known["listing"], row["source"]
        if day != known["promulgation_date"] or not (fetch.cached_text(listing) and fetch.cached_text(url)):
            raise ValueError(f"{uid}: local Wallex listing or publication is missing from the cache")
        card, page = fetch.get_text(listing), fetch.get_text(url)
        digest = hashlib.sha256(page.encode()).hexdigest()
        if digest != row["page_sha256"]:
            raise ValueError(f"{uid}: Wallex page checksum differs from the audit")
        articles, archived = article_evidence(page)
        record = dict(wallex_id=str(uid), date=day, listing=listing, url=url, title=row["title"],
                      listing_sha256=hashlib.sha256(card.encode()).hexdigest(), sha256=digest, articles=articles,
                      archived=archived, gazette_date=row["gazette_publication"], gazette_page=row["gazette_page"])
        act = wallex.Act(str(uid), date.fromisoformat(day), listing.removeprefix(LISTING_PREFIX).removesuffix(LISTING_SUFFIX))
        verify_pages(act, record, card, page)
        identifier = identifier_for(uid)
        (directory / f"{identifier}.listing.html").write_text(card, encoding="utf-8")
        (directory / f"{identifier}.html").write_text(page, encoding="utf-8")
        records.append(record)
    manifest.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def generate(manifest, output, snapshot_date):
    documents = []
    historical = 0
    for uid, _, record in read_orders(manifest):
        nodes = tuple(Node(i, "article", heading, 0, not record["archived"], (), 0)
                      for i, heading in enumerate(record["articles"], 1))
        historical += len(nodes) if record["archived"] else 0
        documents.append(Document("wallex", (1 << 128) + uid.int, 0, KIND, record["title"], record["date"],
                                  False, bool(nodes), False, nodes))
    snapshot = Snapshot("wallex", snapshot_date, tuple(sorted(doc.sid for doc in documents)), tuple(documents), (), (), 0)
    results = output / "results/wallex"
    results.mkdir(parents=True, exist_ok=True)
    counts = write_all(snapshot, output, results, docs_per_module=500, extra={"historical_articles": historical})
    print(f"Wallex: {counts['documents_with_data']:,} local records and {counts['articles']:,} article headings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--inventory", type=Path, default=INVENTORY)
    parser.add_argument("--legacy-audit", type=Path, help="freeze local records from this completed legacy audit")
    parser.add_argument("--additional-audit", action="append", type=Path, default=[],
                        help="include verified records with disputed Gazette numbers")
    parser.add_argument("--cache", type=Path, default=Path("cache/wallex-catalog"))
    parser.add_argument("--search-dir", type=Path, default=Path("cache/evidence/wallex-search"))
    parser.add_argument("--out", type=Path, default=Path("."))
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    if args.additional_audit and not args.legacy_audit:
        parser.error("--additional-audit requires --legacy-audit")
    if args.legacy_audit:
        freeze(args.legacy_audit, args.inventory, args.cache, args.manifest, args.search_dir,
               additional_audits=args.additional_audit)
    generate(args.manifest, args.out, args.date.isoformat())


if __name__ == "__main__":
    main()
