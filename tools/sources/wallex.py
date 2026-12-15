"""Compare the public Wallex index of Walloon government orders by Gazette identifier."""

import argparse
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import UUID
from zoneinfo import ZoneInfo

from tools.fetch import FetchError, Fetcher
from tools.sources import refli


BASE = "https://wallex.wallonie.be"
SEARCH = BASE + "/sites/wallex/home/search/content-area/rercherce-acte.wallexSearch.do"
SCOPE = {
    "djas": "l",
    "includeChangingText": "true",
    "legalOrder": "65aacf45-4abe-4dbb-9d8f-e072d734a287",  # Région Wallonne
    "author": "3273976b-0a80-411c-90fc-c2a4c4a14be5",  # Gouvernement
    "nature": "d134c4bf-8653-4b03-8800-ff0f3f936959",  # Arrêté royal – arrêté du Gouvernement
}
RESULT_CAP = 100
BRUSSELS = ZoneInfo("Europe/Brussels")
ACT_PATH = re.compile(r"/sites/wallex/contents/acts/(\d+/\d+)(?:/\d+)?")
ELI_PREFIX = r"/eli/arrete/(\d{4})/(\d{2})/(\d{2})/"
ELI_VERSION = r"(?:/\d{4}/\d{2}/\d{2}(?:-(?P<part>[1-9]\d*))?)?"
LOCAL_NUMBER = r"(?:1111111111|0000\d{6})"
ELI = re.compile(ELI_PREFIX + f"(?!{LOCAL_NUMBER}(?:/|$))({refli.IDENTIFIER})" + ELI_VERSION)
LOCAL_ELI = re.compile(ELI_PREFIX + rf"(\d{{1,9}}|{LOCAL_NUMBER})" + ELI_VERSION)
SPLIT_ELI = re.compile(ELI_PREFIX + r"(\d{4}/\d{6})" + ELI_VERSION)
LEGACY = re.compile(r"/(?:sites/wallex/)?contents/acts/(\d+/\d+)(?:/\d+)?\.html")
TITLE_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.S)


@dataclass(frozen=True)
class Act:
    uid: str
    day: date
    path: str


def enumerate_orders(search, first, last):
    if last < first:
        raise ValueError("the Wallex date window is reversed")
    acts = {}
    windows = [(first, last)]
    while windows:
        start, end = windows.pop()
        page = search(start, end)["acts"]
        total = page["totalCount"]
        if total >= RESULT_CAP:
            if start == end:
                raise ValueError(f"{start}: Wallex search capped on a single day")
            middle = start + (end - start) // 2
            windows.extend(((middle + timedelta(days=1), end), (start, middle)))
            continue
        if total != len(page["results"]):
            raise ValueError(f"{start} to {end}: incomplete Wallex result list")
        for item in page["results"]:
            uid = str(UUID(item["actId"]))
            day = datetime.fromtimestamp(item["promulgationDate"] / 1000, BRUSSELS).date()
            path = item["path"]
            if uid in acts or not start <= day <= end or not ACT_PATH.fullmatch(path):
                raise ValueError(f"{uid}: duplicate, out-of-range or invalid Wallex order")
            acts[uid] = Act(uid, day, path)
    return sorted(acts.values(), key=lambda act: (act.day, act.uid))


def listing_identity(act, html):
    # The card links to the version shown in the public search. The ELI date
    # before the identifier is the promulgation date, not the version date.
    link = TITLE_LINK.search(html)
    if 'class="legal-text-status"' not in html or not link or not refli.plain(link[2]):
        raise ValueError(f"{act.uid}: incomplete Wallex listing card")
    href, title = link[1], refli.plain(link[2])
    if eli := ELI.fullmatch(href) or LOCAL_ELI.fullmatch(href):
        if date.fromisoformat("-".join(eli.groups()[:3])) == act.day:
            numac = eli[4] if ELI.fullmatch(href) else ""
            return numac, title, BASE + href
    elif (legacy := LEGACY.fullmatch(href)) and legacy[1] == ACT_PATH.fullmatch(act.path)[1]:
        return "", title, BASE + href
    raise ValueError(f"{act.uid}: inconsistent Wallex listing link {href}")


def catalog_status(act, numac, local_dates):
    if not numac:
        return "without-numac"
    if numac not in local_dates:
        return "absent"
    return "present" if local_dates[numac] == act.day.isoformat() else "unverified-date"


def compare_order(act, listing, get_text, local_dates):
    try:
        numac, title, source = listing_identity(act, get_text(listing))
    except (FetchError, ValueError) as error:
        print(f"{act.uid}: {error}", file=sys.stderr, flush=True)
        return "", "", "", "listing-error"
    return numac, title, source, catalog_status(act, numac, local_dates)


def open_session():
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    primed = False

    def request_url(request, timeout):
        nonlocal primed
        if request.full_url.startswith(SEARCH + "?"):
            if not primed:
                with opener.open(Request(BASE + "/home.html", headers=dict(request.header_items())), timeout=timeout):
                    primed = True
            headers = dict(request.header_items())
            headers.update({"Referer": BASE + "/home/recherche.html", "X-Requested-With": "XMLHttpRequest"})
            request = Request(SEARCH, data=urlsplit(request.full_url).query.encode("ascii"), headers=headers)
        return opener.open(request, timeout=timeout)

    return request_url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", type=date.fromisoformat, default=date(1980, 1, 1), dest="first")
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--cache", type=Path, default=Path("cache/wallex-catalog"))
    parser.add_argument("--catalog", type=Path, default=refli.SNAPSHOT)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--list-only", action="store_true", help="collect Wallex record IDs without fetching cards")
    args = parser.parse_args()
    client = Fetcher(args.cache, min_interval=2, opener=open_session())
    local_dates = {} if args.list_only else {
        row.identifier: row.adoption_date for row in refli.read_catalog(args.catalog).entries
    }

    def search(first, last):
        fields = {**SCOPE, "searchKeyword": "", "promulgationDate": "range",
                  "promulgationDateFrom": first.strftime("%d/%m/%Y"), "promulgationDateUntil": last.strftime("%d/%m/%Y")}
        return client.get_json(SEARCH + "?" + urlencode(fields))

    records = enumerate_orders(search, args.first, args.through)
    print(f"{len(records)} Wallex order records, {args.first} through {args.through}", flush=True)
    rows = []
    for number, act in enumerate(records, 1):
        listing = f"{BASE}/fr{act.path}.listing.html.ajax"
        if args.list_only:
            details = ("", "", "", "unresolved")
        else:
            details = compare_order(act, listing, client.get_text, local_dates)
            if number % 100 == 0:
                print(f"{number}/{len(records)} Wallex listings checked", flush=True)
        rows.append((act.uid, act.day, listing, *details))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.out.with_suffix(args.out.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("wallex_id", "promulgation_date", "listing", "numac", "title", "source", "refli_status"))
        writer.writerows(rows)
    temporary.replace(args.out)


if __name__ == "__main__":
    main()
