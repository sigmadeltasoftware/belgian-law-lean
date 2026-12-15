"""Read the Lex Iterata Markdown archive without extracting its files."""

from datetime import date
import re
import tarfile
from urllib.parse import parse_qs, urlsplit

from tools.sources.legalize import DOSSIER, LegalizeError, dossier_code, norm_label
from tools.sources.refli import CATEGORIES, ELI_LINK, IDENTIFIER, Entry, classify_entry, folded


MARKDOWN = re.compile(r"(?:^|/)texts/[0-9]{4}/[0-9A-Z]{2}/(" + IDENTIFIER + r")\.md$")
FRONT_FIELD = re.compile(r"^([a-z][a-z-]*):[ \t]*(.*)$", re.M)
ARTICLE = re.compile(r"^\*\*Art(?:icle|\.)[ \t]+([^*\n]+)\*\*[ \t]*([^\n]*)", re.M)
CATEGORIES_BY_ELI = {kind: category for category, kind in CATEGORIES.items()}
ORDER_REFINEMENTS = {
    "Royal decree": ("Order", "Gazette publication"),
    "Federal ministerial decree": ("Order", "Gazette publication", "Ministerial order, issuer unclassified"),
    "Ministerial order, issuer unclassified": ("Order",),
}
FEDERAL_GAZETTE_TYPES = {"arrete royal": "Royal decree", "arrete ministeriel": "Federal ministerial decree"}
HISTORICAL_MINISTRY_PERIODS = {
    "affaires etrangeres - commerce exterieur - cooperation au developpement": ("1971-04-14", "1998-07-16"),
    "agriculture": ("1884-06-16", "1994-12-31"),
    "classes moyennes - agriculture": ("1995-01-01", "2001-12-31"),
    "communications": ("1939-04-16", "1991-12-31"),
    "communications - postes, telegraphes et telephones": ("1939-04-16", "1990-06-30"),
    "education nationale": ("1983-05-01", "1988-12-31"),
    "education nationale - enseignement": ("1983-05-01", "1988-12-31"),
    "interieur - fonction publique": ("1984-06-25", "1994-09-18"),
    "travaux publics": ("1884-06-16", "1991-12-31"),
    "prevoyance sociale": ("1959-01-27", "1995-09-30"),
    "sante publique et famille": ("1950-06-08", "1987-02-04"),
    "sante publique et environnement": ("1987-02-05", "1995-09-30"),
    "affaires sociales - sante publique et environnement": ("1995-10-01", "2002-09-30"),
}
GAZETTE_SUPPLEMENT = re.compile(
    r"\b(?:erratum|errata|addendum|rectificatif)\b|[.(–—-]\s*(?:traduction|extrait)\b"
)
REGIONAL_ORDER = re.compile(r"(.+) (?:government|ministerial) order")
GOVERNMENT_PREAMBLE = re.compile(
    r"le gouvernement (wallon|flamand|de la (?:region de bruxelles-capitale|"
    r"communaute (?:germanophone|francaise|flamande))),"
)
JOINT_ORDER = re.compile(r"arrete (?:d['’]execution )?conjoint\b")


def historical_ministerial_order(authority, act_date, title):
    period = HISTORICAL_MINISTRY_PERIODS.get(folded(authority))
    return bool(period and period[0] <= act_date <= period[1] and not GAZETTE_SUPPLEMENT.search(folded(title)))


def national_ministerial_order_before_regionalisation(fields, act_date, title, authority):
    published = fields.get("publication", "")
    # The Belgian government in exile and the occupied administration issued parallel Gazettes.
    if (authority.strip() or fields.get("date") != act_date
            or "1940-06-07" <= published <= "1944-09-03"
            or not act_date <= published < "1974-08-01"
            or GAZETTE_SUPPLEMENT.search(folded(title))):
        return False
    try:
        return date.fromisoformat(published).isoformat() == published
    except ValueError:
        return False


def federal_gazette_order(fields, query, act_date, title, authority):
    gazette_type = folded(fields.get("type", ""))
    heading = folded(title)
    published = fields.get("publication", "")
    expected = FEDERAL_GAZETTE_TYPES.get(gazette_type)
    if not (expected and heading.startswith(gazette_type + " ")
            and not GAZETTE_SUPPLEMENT.search(heading)
            and fields.get("section", "").startswith("Lois,")
            and act_date and act_date <= published
            and query.get("sum_date") == [published]):
        return None
    try:
        if date.fromisoformat(published).isoformat() != published:
            return None
    except ValueError:
        return None
    return expected if classify_entry("order", title, authority) == expected else None


def parse_markdown(identifier: str, text: str) -> Entry | None:
    opening, sep, body = text.removeprefix("---\n").partition("\n---\n")
    if not text.startswith("---\n") or not sep:
        return None
    fields = dict(FRONT_FIELD.findall(opening))
    if fields.get("number") != identifier:
        return None
    url = fields.get("url", "")
    eli = ELI_LINK.fullmatch(f'href="{url}"')
    if eli and eli[5] != identifier:
        return None
    if eli:
        category = CATEGORIES_BY_ELI.get(eli[1])
        act_date = "-".join(eli.groups()[1:4])
        if not category:
            return None
    else:
        original = urlsplit(url)
        query = parse_qs(original.query)
        if (original.scheme not in ("http", "https")
                or original.netloc != "www.ejustice.just.fgov.be"
                or original.path != "/cgi/article.pl"
                or query.get("numac_search") != [identifier]):
            return None
        category = "gazette publication"
        act_date = fields.get("date", "")
    if act_date:
        try:
            date.fromisoformat(act_date)
        except ValueError:
            if eli:
                return None
            act_date = ""
    dossier = fields.get("case", "")
    if not eli or not DOSSIER.fullmatch(dossier) or dossier.split("/")[0] != act_date:
        dossier = ""
    if dossier:
        try:
            dossier_code(dossier)
        except LegalizeError:
            dossier = ""
    authority = fields.get("jurisdiction") or fields.get("source", "")
    title = fields.get("title-fr", "").strip('"')
    articles = tuple(dict.fromkeys(label for raw, following in ARTICLE.findall(body)
                                  if (label := norm_label(raw))
                                  and not re.match(r"\s*\(?abrogé\b", following, re.I)))
    kind = classify_entry(category, title, authority)
    if kind == "Ministerial order, issuer unclassified":
        if (historical_ministerial_order(authority, act_date, title)
                or eli and national_ministerial_order_before_regionalisation(fields, act_date, title, authority)):
            kind = "Federal ministerial decree"
    if not eli and kind == "Gazette publication":
        kind = federal_gazette_order(fields, query, act_date, title, authority) or kind
    if kind.endswith(" gazette publication") and fields.get("type") == "Arrêté" and articles:
        preamble = folded(body.lstrip().partition("\n")[0]).replace("- ", "-")
        if (government := GOVERNMENT_PREAMBLE.fullmatch(preamble)) and not JOINT_ORDER.match(folded(title)):
            candidate = classify_entry("order", "Arrêté du Gouvernement", government[1])
            if candidate.removesuffix(" government order") + " gazette publication" == kind:
                kind = candidate
    return Entry(identifier, act_date, kind, authority, dossier, articles)


def archive_markdown(path):
    """Stream publication identifiers and decoded Markdown from the archive."""
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            match = MARKDOWN.search(member.name)
            if not member.isfile() or not match:
                continue
            with archive.extractfile(member) as file:
                try:
                    text = file.read().decode("utf-8")
                except UnicodeDecodeError:
                    text = None
            yield match[1], text


def archive_entries(path):
    """Yield the filename identifier and its record, or None for a quarantined record."""
    for identifier, text in archive_markdown(path):
        yield identifier, parse_markdown(identifier, text) if text is not None else None


def merge_archive(catalog, path, revision, snapshot_date):
    from dataclasses import replace
    import hashlib

    entries = {entry.identifier: entry for entry in catalog.entries}
    visited, unidentified = set(), 0
    for identifier, record in archive_entries(path):
        if identifier in visited:
            raise ValueError(f"{path}: duplicate publication in archive: {identifier}")
        visited.add(identifier)
        if not record:
            unidentified += 1
            continue
        previous = entries.get(identifier)
        if previous:
            if (previous.date and record.date and previous.date != record.date
                    or previous.dossier and record.dossier and previous.dossier != record.dossier):
                raise ValueError(f"{path}: conflicting identity for publication {identifier}")
            refinements = ORDER_REFINEMENTS.get(record.kind, ())
            if regional := REGIONAL_ORDER.fullmatch(record.kind):
                refinements = (f"{regional[1]} order",)
                if record.kind.endswith(" government order"):
                    refinements += (f"{regional[1]} gazette publication",)
                else:
                    refinements += ("Ministerial order, issuer unclassified",)
            record = replace(previous, date=record.date or previous.date, dossier=record.dossier or previous.dossier,
                             articles=record.articles or previous.articles,
                             kind=record.kind if previous.kind in refinements else previous.kind)
        entries[identifier] = record
    if not visited or unidentified == len(visited):
        raise ValueError(f"{path}: no identifiable publications")
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    archive = {"revision": revision, "sha256": digest,
               "records": len(visited), "unidentified": unidentified}
    return replace(catalog, date=snapshot_date, entries=tuple(entries.values()), archive=archive)
