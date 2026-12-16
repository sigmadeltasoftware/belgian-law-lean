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
import tempfile
import unicodedata
from urllib.parse import parse_qs, urlsplit

from tools.generate import DOC_DECLARATION, write_all
from tools.records import ArtRelation, Document, Node, Snapshot
from tools.sources.legalize import DOSSIER, dossier_code, norm_label

BASE = "https://refli.be/fr/lex"
SNAPSHOT = Path("data/refli.json.gz")
DOSSIER_CORRECTIONS = Path("data/justel-dossier-corrections.json")
ARTICLE_EVIDENCE = Path("data/justel-article-evidence.json")
WALLEX_ARTICLE_EVIDENCE = Path("data/wallex-article-evidence.json")
OFFICIAL_PUBLICATIONS = Path("data/official-publications.json")
PDG_GAZETTE = Path("data/pdg-gazette.json")
CHRONO_IDENTIFIER = r"REFLEX([1-9][0-9]*)"
BRUSSELS_LOCAL_IDENTIFIER = r"BPL([1-9][0-9]*)"
BRUSSELS_LOCAL_PDF = r"https://pouvoirs-locaux\.brussels/sites/default/files/(?:legislation_pdf/)?[^/?#]+\.pdf"
CHRONO_RECORD = r"http://reflex\.raadvst-consetat\.be/reflex/index\.reflex\?docid=[1-9][0-9]*&lang=fr"
JOURNAL_RECORD = r"https://refli\.be/fr/lex/journal/(\d{4})/(\d{2})/(\d{2})"
CHRONO_PDF = (r"http://reflex\.raadvst-consetat\.be/reflex/pdf/Mbbs/"
              r"[0-9]{4}/[0-9]{2}/[0-9]{2}/[1-9][0-9]*")
CHRONO_SCAN = CHRONO_PDF + r"\.pdf(?:#page=[1-9][0-9]*)?"
CHRONO_DATED_EVIDENCE = CHRONO_PDF + r"e?\.pdf(?:#page=[1-9][0-9]*)?"
GAZETTE_SCAN = (r"https://www\.ejustice\.just\.fgov\.be/mopdf/"
                r"([0-9]{4})/([0-9]{2})/([0-9]{2})_[1-9][0-9]*\.pdf#page=[1-9][0-9]*")
GAZETTE_ALIAS_KIND = "Alternate Gazette identifier"
GAZETTE_HEADING = re.compile(r"^(?:Article|Artikel|Art\.)\s+([1-9][0-9]*(?:er)?)\.\s+", re.M)
GAZETTE_SINGLE_ARTICLE = re.compile(r"^(?:Article unique|Einziger Artikel|Enig artikel)\.[ \t]+\S", re.M | re.I)
CATEGORIES = {"constitution": "constitution", "order": "arrete", "decree": "decret", "law": "loi", "ordinance": "ordonnance"}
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
ARTICLE = re.compile(r'<p id="art-[^"]+"><span class="article">Art(?:icle|ikel|\.)\s+([^<]+)</span>([^<]*)')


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
                    "autorite federale", "defense nationale", "premier ministre", "services du premier ministre",
                    "agence federale pour la securite de la chaine alimentaire",
                    "agence federale des medicaments et des produits de sante",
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
    signed_date: str = ""
    signed_source: str = ""
    signed_article_summaries: tuple[tuple[str, str], ...] = ()
    alternate_of: str = ""

    @property
    def adoption_date(self) -> str:
        return self.signed_date or self.date

    @property
    def sid(self) -> int:
        return int(self.identifier) if self.identifier.isdigit() else CODED_ID + int(self.identifier, 36)

    def document(self, *, historical_articles=()) -> Document:
        active = set(self.articles)
        history = tuple(label for label in historical_articles if label not in active)
        nodes = tuple(Node(i, "article", label, 0, label in active, (), 0)
                      for i, label in enumerate(self.articles + history, 1))
        federal = self.kind in ("Royal decree", "Federal ministerial decree") or self.authority == "Autorité fédérale"
        return Document("refli", self.sid, int(self.identifier) if self.identifier.isdigit() else 0,
                        self.kind, "", self.adoption_date, federal, bool(nodes), False, nodes)


@dataclass(frozen=True)
class OfficialPublication:
    entry: Entry
    title: str
    url: str
    body: str = ""
    summary: bool = False
    language: str = "fr"


def read_pdg_gazette(path: Path):
    seen = set()
    kinds = {"German-speaking Community decree", "German-speaking Community government order",
             "German-speaking Community ministerial order"}
    for row in json.loads(path.read_text(encoding="utf-8")):
        identifier, kind, source = row["identifier"], row["kind"], row["source"]
        signed = date.fromisoformat(row["date"]).isoformat()
        published = date.fromisoformat(row["published"]).isoformat()
        printed = row.get("printed_number", "")
        original = row.get("gazette_source", "")
        scan = re.fullmatch(GAZETTE_SCAN, original)
        mirror = urlsplit(row.get("mirror_url", ""))
        query = parse_qs(mirror.query)
        verified_mirror = (mirror.scheme == "https" and mirror.netloc == "www.ejustice.just.fgov.be"
                           and mirror.path == "/cgi/article.pl" and query.get("numac_search") == [identifier]
                           and query.get("sum_date") == [published])
        articles = tuple(row.get("articles", ()))
        summaries = row.get("article_summaries", [])
        if "article_summaries" in row and (not isinstance(summaries, list) or not articles
                                           or len(summaries) != len(articles)
                                           or any(not isinstance(text, str) or not text.strip() for text in summaries)):
            raise ValueError(f"{path}: inconsistent German publication identity or article summaries for {identifier}")
        supplement = row.get("supplement", False)
        if (not re.fullmatch(r"[0-9]{10}", identifier) or identifier in seen or kind not in kinds
                or not re.fullmatch(r"https://pdg\.be/PortalData/34/Resources/dokumente/aadi/"
                                    r"AADI[1-9][0-9]?-[0-9]{2}_?\.pdf#page=[1-9][0-9]*", source)
                or not row["title"].strip() or signed > published
                or type(row["gazette_page"]) is not int or row["gazette_page"] < 1
                or (printed != f"{identifier[:4]}/{identifier[4:]}" if printed else not verified_mirror)
                or (original and (not printed or not scan or "-".join(scan.groups()) != published))
                or type(supplement) is not bool or supplement and not printed
                or (articles and (not printed or articles != tuple(map(str, range(1, len(articles) + 1)))))):
            raise ValueError(f"{path}: inconsistent German publication identity for {identifier}")
        seen.add(identifier)
        entry = Entry(identifier, signed, kind, "Deutschsprachige Gemeinschaft", articles=articles)
        body = "\n".join(f"Artikel {label}. {text}" for label, text in zip(articles, summaries))
        yield OfficialPublication(entry, row["title"], original or source, body, bool(summaries), language="de"), supplement


def pdg_supplements(path: Path, known: set[int]):
    for publication, supplement in read_pdg_gazette(path):
        if supplement and publication.entry.sid not in known:
            yield publication


def read_official_publications(path: Path):
    seen = set()
    for row in json.loads(path.read_text(encoding="utf-8")):
        identifier, labels = row["identifier"], tuple(row["articles"])
        url = urlsplit(row["url"])
        params = parse_qs(url.query)
        body = row.get("body", "")
        summary = row.get("summary") is True
        language = row.get("language", "fr")
        date_conflict = "printed_adoption_date" in row
        adopted = "" if date_conflict else date.fromisoformat(row["date"]).isoformat()
        chrono = re.fullmatch(CHRONO_IDENTIFIER, identifier)
        brussels_local = re.fullmatch(BRUSSELS_LOCAL_IDENTIFIER, identifier)
        journal = re.fullmatch(JOURNAL_RECORD, row.get("catalog_source", ""))
        pdf = row["url"] if chrono else row.get("gazette_source", "")
        chrono_scan = re.fullmatch(CHRONO_SCAN, pdf)
        gazette_scan = re.fullmatch(GAZETTE_SCAN, pdf)
        gazette_day = "-".join(gazette_scan.groups()) if gazette_scan else ""
        invalid_url = (not re.fullmatch(IDENTIFIER, identifier) or url.scheme != "https"
                       or url.netloc != "www.ejustice.just.fgov.be"
                       or params.get("numac_search" if journal else "numac") != [identifier])
        if brussels_local:
            invalid_url = not re.fullmatch(BRUSSELS_LOCAL_PDF, row["url"])
            catalog = f"https://pouvoirs-locaux.brussels/node/{brussels_local[1]}"
            headings = tuple(norm_label(label) for label in GAZETTE_HEADING.findall(body))
            invalid_source = (row.get("catalog_source") != catalog
                              or row["kind"] != "Brussels government order"
                              or row["authority"] != "Région de Bruxelles-Capitale"
                              or not re.fullmatch(r"[a-f0-9]{64}", row.get("catalog_sha256", ""))
                              or not re.fullmatch(r"[a-f0-9]{64}", row.get("signed_sha256", ""))
                              or not summary or not headings or labels != headings
                              or headings != tuple(map(str, range(1, len(headings) + 1))))
        elif "gazette_source" in row or chrono:
            if chrono:
                if chrono_scan:
                    invalid_url = Path(url.path).stem != chrono[1]
                elif gazette_scan:
                    catalog = ("http://reflex.raadvst-consetat.be/reflex/index.reflex"
                               f"?docid={chrono[1]}&lang=fr")
                    invalid_url = (row.get("catalog_source") != catalog
                                   or row.get("gazette_date") != gazette_day
                                   or type(row.get("gazette_page")) is not int
                                   or row["gazette_page"] < 1
                                   or not re.fullmatch(r"[a-f0-9]{64}", row.get("catalog_sha256", ""))
                                   or not re.fullmatch(r"[a-f0-9]{64}", row.get("gazette_sha256", "")))
                else:
                    invalid_url = True
            if chrono_scan:
                scan_path = urlsplit(pdf).path
                edition = "-".join(scan_path.split("/")[-4:-1])
                catalog = ("http://reflex.raadvst-consetat.be/reflex/index.reflex"
                           f"?docid={Path(scan_path).stem}&lang=fr")
                invalid_scan = (row.get("catalog_source") != catalog or row.get("gazette_date") != edition
                                or type(row.get("gazette_page")) is not int or row["gazette_page"] < 1
                                or not re.fullmatch(r"[a-f0-9]{64}", row.get("catalog_sha256", ""))
                                or (chrono and "gazette_source" in row)
                                or (not chrono and params.get("pd") != [edition]))
            elif gazette_scan and chrono:
                invalid_scan = False
            else:
                invalid_scan = (not gazette_day or params.get("pd") != [gazette_day] or adopted > gazette_day
                                or "catalog_source" in row or "catalog_sha256" in row)
            headings = tuple(norm_label(label) for label in GAZETTE_HEADING.findall(body))
            consecutive = tuple(map(str, range(1, len(headings) + 1)))
            if chrono_scan and (single_articles := GAZETTE_SINGLE_ARTICLE.findall(body)):
                headings += ("unique",) * len(single_articles)
                consecutive = ("unique",)
            invalid_source = (invalid_scan
                              or not re.fullmatch(r"[a-f0-9]{64}", row.get("gazette_sha256", ""))
                              or (not headings and not ((chrono_scan or (chrono and gazette_scan))
                                                        and summary and body.strip()))
                              or headings != consecutive or labels != headings or "article_source" in row)
        elif "article_source" in row:
            article_source = urlsplit(row["article_source"])
            invalid_source = (article_source.scheme != "https" or article_source.netloc != "etaamb.openjustice.be"
                              or not re.fullmatch(rf"/fr/[^/]+_n{identifier}(?:\.html)?", article_source.path)
                              or "catalog_source" in row or "catalog_sha256" in row or body)
        elif journal:
            journal_day = date(*map(int, journal.groups())).isoformat()
            invalid_source = (bool(labels or body) or url.path != "/cgi/article.pl"
                              or row.get("gazette_date") != journal_day
                              or params.get("sum_date") != [row.get("gazette_date")]
                              or not "" < row["date"] <= journal_day
                              or type(row.get("gazette_issue")) is not int or row["gazette_issue"] < 1
                              or type(row.get("gazette_page")) is not int or row["gazette_page"] < 1
                              or not re.fullmatch(r"[a-f0-9]{64}", row.get("catalog_sha256", "")))
        else:
            invalid_source = not (not labels and not body and re.fullmatch(CHRONO_RECORD, row.get("catalog_source", ""))
                                  and re.fullmatch(r"[a-f0-9]{64}", row.get("catalog_sha256", "")))
        if date_conflict:
            printed_date = row["printed_adoption_date"]
            invalid_source = (invalid_source or not re.fullmatch(IDENTIFIER, identifier)
                              or row["date"] != "" or not gazette_scan
                              or not isinstance(printed_date, str)
                              or date.fromisoformat(printed_date).isoformat() != printed_date
                              or printed_date <= gazette_day)
        if (identifier in seen or not row["title"] or not row["kind"] or invalid_url or invalid_source
                or language not in ("fr", "nl", "de", "en")
                or any(not label or label != norm_label(label) for label in labels)):
            raise ValueError(f"{path}: inconsistent publication identity or articles for {identifier}")
        seen.add(identifier)
        entry = Entry(identifier, adopted, row["kind"], row["authority"],
                      articles=tuple(dict.fromkeys(labels)))
        yield OfficialPublication(entry, row["title"], pdf if chrono_scan or date_conflict else row["url"],
                                  body, summary, language)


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


def detail_articles(identifier: str, page: str, language: str, *, historical=False) -> tuple[str, ...]:
    """Read article headings from a consolidated page that confirms the publication number."""
    number, text, consolidated = {
        "fr": ("Numéro", "Texte", "Consolidé,"),
        "nl": ("Nummer", "Tekst", "Geconsolideerd,"),
    }[language]
    fields = {name: plain(value) for name, value in FIELD.findall(page)}
    if fields.get(number) != identifier:
        raise ValueError(f"{identifier}: detail page does not confirm the index identifier")
    if not fields.get(text, "").startswith(consolidated):
        return ()
    labels = []
    for label, following in ARTICLE.findall(page):
        repealed = bool(re.match(r"\s*\(?(?:abrogé|opgeheven)\b", plain(following), re.I))
        if repealed != historical:
            continue
        label = norm_label(re.sub(r"^1ste\b", "1", plain(label), flags=re.I))
        if label:
            labels.append(label)
    return tuple(dict.fromkeys(labels))


def read_evidence(entry: Entry, page: str) -> Entry:
    fields = {name: plain(value) for name, value in FIELD.findall(page)}
    if fields.get("Numéro") != entry.identifier:
        raise ValueError(f"{entry.identifier}: detail page does not confirm the index identifier")
    dossier = fields.get("Dossier numéro", "")
    if not DOSSIER.fullmatch(dossier) or dossier.split("/")[0] != entry.date:
        return entry
    dossier_code(dossier)
    return replace(entry, dossier=dossier, articles=detail_articles(entry.identifier, page, "fr"))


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


def choose_evidence(matches: list[Entry], cited_kind: str) -> Entry | None:
    if len(matches) == 1:
        return matches[0]
    suffixes = {
        "L": ("law",), "ORD": ("ordinance",), "AR": ("royal decree",),
        "AM": ("ministerial decree", "ministerial order"),
        "DCG": ("german-speaking community decree",), "DCFL": ("flanders decree",),
        "DCFR": ("french community decree",), "DRW": ("wallonia decree",),
        "ARW": ("wallonia government order",), "ARR": ("brussels government order",),
        "ACG": ("german-speaking community government order",),
        "AGF": ("flanders government order",), "ACF": ("french community government order",),
    }.get(cited_kind, ())
    verified = [entry for entry in matches if entry.kind.lower().endswith(suffixes)]
    return verified[0] if len(verified) == 1 else None


DossierCorrection = tuple[int, str] | tuple[int, int, str, str]


def read_corrections(path: Path) -> tuple[dict[DossierCorrection, int], tuple[Entry, ...]]:
    corrections, notices = {}, {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        dossier, kind, identifier = row["dossier"], row["kind"], row["identifier"]
        if (not DOSSIER.fullmatch(dossier) or not re.fullmatch(r"[A-Z][A-Za-z0-9]{0,8}", kind)
                or not re.fullmatch(IDENTIFIER, identifier) or not row["evidence"] or not row["reason"]):
            raise ValueError(f"{path}: incomplete correction for {dossier}")
        key = (dossier_code(dossier), kind)
        if "host" in row or "cited" in row:
            host, cited = row.get("host"), row.get("cited")
            if (not isinstance(host, str) or not re.fullmatch(r"\d{10}", host)
                    or not isinstance(cited, str) or not cited or cited != norm_label(cited)):
                raise ValueError(f"{path}: invalid citation scope for {dossier}")
            key = (int(host), *key, cited)
        if key in corrections:
            raise ValueError(f"{path}: duplicate correction for {dossier} ({kind})")
        corrections[key] = Entry(identifier, "", "", "").sid
        if row.get("gazette_notice"):
            url = rf"https://etaamb\.openjustice\.be/fr/[^/]+_n{identifier}(?:\.html)?"
            if not any(re.fullmatch(url, source) for source in row["evidence"]):
                raise ValueError(f"{path}: Gazette notice has no source URL confirming {identifier}")
            notices[identifier] = Entry(identifier, "", "Gazette notice", "")
        if official := row.get("justel_record"):
            verified_dossier = official.get("dossier", dossier)
            if not DOSSIER.fullmatch(verified_dossier):
                raise ValueError(f"{path}: invalid official dossier for {dossier}")
            search = verified_dossier.replace("-", "").replace("/", "")
            official_link = ("https://www.ejustice.just.fgov.be/cgi_loi/article.pl"
                             f"?language=fr&lg_txt=f&cn_search={search}")
            if official_link not in row["evidence"]:
                raise ValueError(f"{path}: correction requires the official dossier link for {verified_dossier}")
            articles = tuple(official["articles"])
            if not official["type"] or any(not label or label != norm_label(label) for label in articles):
                raise ValueError(f"{path}: invalid article labels for {dossier}")
            notices[identifier] = Entry(identifier, verified_dossier.split("/")[0], official["type"], "",
                                        articles=tuple(dict.fromkeys(articles)))
    return corrections, tuple(notices.values())


def corrected_citation_target(corrections: dict[DossierCorrection, int], relation: ArtRelation) -> int | None:
    scoped = corrections.get((relation.host, relation.target, relation.rtype_name, relation.nr))
    return scoped if scoped is not None else corrections.get((relation.target, relation.rtype_name))


@dataclass(frozen=True)
class ArticleEvidence:
    articles: tuple[str, ...] = ()
    historical_articles: tuple[str, ...] = ()
    dispositions: tuple[str, ...] = ()
    notices: tuple[str, ...] = ()
    aliases: tuple[tuple[str, str], ...] = ()
    citation_aliases: tuple[tuple[tuple[int, int, str, str], str], ...] = ()


def read_article_evidence(path: Path) -> dict[str, ArticleEvidence]:
    evidence = {}
    sources = set()

    def valid_label(label):
        return isinstance(label, str) and bool(label) and label == norm_label(label)

    for row in json.loads(path.read_text(encoding="utf-8")):
        identifier, url = row["identifier"], row["url"]
        groups = [row.get(key, []) for key in ("articles", "historical_articles", "dispositions", "notices")]
        aliases = row.get("aliases", {})
        if (not re.fullmatch(IDENTIFIER, identifier) or (identifier, url) in sources
                or (not re.fullmatch(r"https://[^\s]+", url) and not re.fullmatch(CHRONO_SCAN, url))
                or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                or not any(groups) or any(not isinstance(g, list) or not all(map(valid_label, g)) for g in groups)
                or not isinstance(aliases, dict)
                or any(not valid_label(label) or not valid_label(target)
                       or any(label in g for g in groups) or not any(target in g for g in groups)
                       for label, target in aliases.items())):
            raise ValueError(f"{path}: invalid article evidence for {identifier}")
        sources.add((identifier, url))
        previous = evidence.get(identifier, ArticleEvidence())
        mappings = dict(previous.aliases)
        if any(label in mappings and mappings[label] != target for label, target in aliases.items()):
            raise ValueError(f"{path}: conflicting article aliases for {identifier}")
        mappings.update(aliases)
        scoped = dict(previous.citation_aliases)
        citation_aliases = row.get("citation_aliases", [])
        if not isinstance(citation_aliases, list):
            raise ValueError(f"{path}: invalid citation alias for {identifier}")
        for alias in citation_aliases:
            if not isinstance(alias, dict) or set(alias) != {"host", "dossier", "kind", "cited", "article"}:
                raise ValueError(f"{path}: invalid citation alias for {identifier}")
            host, dossier, kind, cited, target = (alias[k] for k in ("host", "dossier", "kind", "cited", "article"))
            if (not all(isinstance(value, str) for value in alias.values()) or not re.fullmatch(r"\d{10}", host)
                    or not DOSSIER.fullmatch(dossier) or not re.fullmatch(r"[A-Z][A-Za-z0-9]{0,8}", kind)
                    or not valid_label(cited) or cited == target or target not in groups[0] + groups[1]):
                raise ValueError(f"{path}: invalid citation alias for {identifier}")
            key = int(host), dossier_code(dossier), kind, cited
            if key in scoped and scoped[key] != target:
                raise ValueError(f"{path}: conflicting citation aliases for {identifier}")
            scoped[key] = target
        article, history, decision, notice = (tuple(dict.fromkeys(old + tuple(new))) for old, new in
            zip((previous.articles, previous.historical_articles, previous.dispositions, previous.notices), groups))
        if set(decision).intersection(article + history + notice) or set(notice).intersection(article + history):
            raise ValueError(f"{path}: conflicting provision kinds for {identifier}")
        evidence[identifier] = ArticleEvidence(article, history, decision, notice, tuple(mappings.items()), tuple(scoped.items()))
    return evidence


def attach_evidence(snapshot: Snapshot, entries: tuple[Entry, ...], corrections=None, *, article_evidence=None) -> Snapshot:
    """Resolve existing citation targets, leaving unverified dossier codes untouched."""
    corrections = corrections or {}
    article_evidence = article_evidence or {}
    primary = {doc.sid: doc for doc in snapshot.documents}
    for doc in snapshot.documents:
        reviewed = article_evidence.get(str(doc.numac))
        if reviewed and (reviewed.historical_articles or reviewed.citation_aliases):
            historical = set(reviewed.historical_articles)
            nodes = tuple(
                replace(node, live=False) if node.kind == "article" and node.label in historical else node
                for node in doc.nodes
            )
            labels_present = {node.label for node in nodes}
            restored = tuple(dict.fromkeys(target for _, target in reviewed.citation_aliases if target not in labels_present))
            first_sid = max((node.sid for node in nodes), default=0) + 1
            nodes += tuple(Node(sid, "article", label, 0, label not in historical, (), 0)
                           for sid, label in enumerate(restored, first_sid))
            primary[doc.sid] = replace(doc, nodes=nodes, has_content=doc.has_content or bool(restored))
    missing = {relation.target for relation in snapshot.art_rels if relation.target not in primary}
    evidence, supplemental = {}, {}
    correction_targets = set(corrections.values()) - primary.keys()
    for entry in entries:
        if entry.sid in primary:
            continue
        if entry.sid in correction_targets:
            supplemental.setdefault(entry.sid, entry)
        if entry.dossier:
            key = dossier_code(entry.dossier)
            if key in missing:
                evidence.setdefault(key, []).append(entry)
    if correction_targets - supplemental.keys():
        raise ValueError("reviewed dossier correction names a publication outside both sources")

    documents, labels, aliases, citation_aliases, relations = {}, {}, {}, {}, []
    for relation in snapshot.art_rels:
        corrected = corrected_citation_target(corrections, relation)
        if corrected is not None:
            sid = corrected
            publication = supplemental.get(sid)
        else:
            matches = evidence.get(relation.target)
            publication = choose_evidence(matches, relation.rtype_name) if matches else None
            sid = publication.sid if publication else None
        if sid is not None:
            if sid not in labels:
                doc = primary.get(sid)
                identifier = publication.identifier if publication else str(sid)
                reviewed = article_evidence.get(identifier, ArticleEvidence())
                citation_aliases[sid] = dict(reviewed.citation_aliases)
                if doc is None:
                    articles = tuple(dict.fromkeys(publication.articles + reviewed.articles))
                    historical = tuple(label for label in reviewed.historical_articles if label not in articles)
                    if set(reviewed.dispositions + reviewed.notices).intersection(articles + historical):
                        raise ValueError(f"{publication.identifier}: conflicting provision kinds")
                    doc = replace(publication, articles=articles).document(historical_articles=historical)
                    kinds = [(kind, label) for kind, group in (("disposition", reviewed.dispositions),
                             ("notice", reviewed.notices)) for label in group]
                    nodes = doc.nodes + tuple(Node(i, kind, label, 0, False, (), 0) for i, (kind, label) in
                                              enumerate(kinds, len(doc.nodes) + 1))
                    doc = replace(doc, nodes=nodes, has_content=bool(nodes))
                    documents[sid] = doc
                    aliases[sid] = dict(reviewed.aliases)
                by_label = {}
                for node in doc.nodes:
                    by_label.setdefault(node.label, node.sid)
                labels[sid] = by_label
            key = (relation.host, relation.target, relation.rtype_name, relation.nr)
            canonical = citation_aliases[sid].get(key, relation.nr)
            if canonical not in labels[sid]:
                canonical = aliases.get(sid, {}).get(canonical, canonical)
            art = labels[sid].get(canonical, 0)
            relation = replace(relation, target=sid, art=art, nr=canonical if art else relation.nr)
        relations.append(relation)
    all_docs = primary.keys() | documents.keys()
    replaced = {before.target for before, after in zip(snapshot.art_rels, relations)
                if before.target != after.target}
    index = tuple(sorted((set(snapshot.index) - replaced) | all_docs | {r.target for r in relations}))
    return replace(snapshot, documents=tuple(primary.values()) + tuple(documents.values()), index=index,
                   art_rels=tuple(relations), not_fetched=sum(r.target not in all_docs for r in relations))


@dataclass(frozen=True)
class Catalog:
    date: str
    indexes: tuple
    entries: tuple[Entry, ...]
    archive: dict = None


def read_catalog(path: Path) -> Catalog:
    with gzip.open(path, "rt", encoding="utf-8") as file:
        data = json.load(file)
    entries = []
    for row in data["entries"]:
        fields = dict(row)
        summaries = fields.pop("signed_article_summaries", [])
        if not isinstance(summaries, list) or any(
                not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                or not isinstance(pair[1], str) or not pair[1].strip() or "\n" in pair[1]
                for pair in summaries):
            raise ValueError(f"{path}: invalid signed article summaries for {row['identifier']}")
        entry = Entry(**{**fields, "articles": tuple(row.get("articles", ()))},
                      signed_article_summaries=tuple((label, text) for label, text in summaries))
        entries.append(entry)
        if summaries:
            labels = tuple(label for label, _ in summaries)
            if (not entry.signed_source or not entry.signed_date
                    or labels not in (("unique",), tuple(map(str, range(1, len(labels) + 1))))):
                raise ValueError(f"{path}: invalid signed article summaries for {entry.identifier}")
        if not re.fullmatch(IDENTIFIER, entry.identifier) or (entry.date and
                entry.date != date.fromisoformat(entry.date).isoformat()):
            raise ValueError(f"{path}: invalid identity for {entry.identifier}")
        if entry.dossier and (not DOSSIER.fullmatch(entry.dossier) or entry.dossier.split("/")[0] != entry.date):
            raise ValueError(f"{path}: invalid dossier for {entry.identifier}")
        if entry.signed_date or entry.signed_source:
            if scan := re.fullmatch(GAZETTE_SCAN, entry.signed_source):
                published = "-".join(scan.groups())
            elif re.fullmatch(CHRONO_DATED_EVIDENCE, entry.signed_source):
                published = "-".join(urlsplit(entry.signed_source).path.split("/")[-4:-1])
            else:
                published = ""
            try:
                if (date.fromisoformat(entry.signed_date).isoformat() == entry.signed_date
                        and date.fromisoformat(published).isoformat() == published
                        and entry.signed_date <= published):
                    continue
            except ValueError:
                pass
            raise ValueError(f"{path}: invalid signed adoption evidence for {entry.identifier}")
    if not entries or len(entries) != len({entry.sid for entry in entries}):
        raise ValueError(f"{path}: empty catalog or duplicate identifier")
    by_id = {entry.identifier: entry for entry in entries}
    for entry in entries:
        if not entry.alternate_of and entry.kind != GAZETTE_ALIAS_KIND:
            continue
        target = by_id.get(entry.alternate_of)
        if (entry.kind != GAZETTE_ALIAS_KIND or not entry.identifier.isdecimal() or not target
                or not target.identifier.isdecimal() or target.alternate_of or target.date != entry.date
                or entry.dossier or entry.articles or entry.signed_source
                or not re.fullmatch(GAZETTE_SCAN, target.signed_source)):
            raise ValueError(f"{path}: invalid alternate Gazette identifier for {entry.identifier}")
    return Catalog(data["date"], tuple(data["indexes"]), tuple(entries), data.get("archive"))


def read_snapshot(path: Path):
    catalog = read_catalog(path)
    return catalog.date, catalog.indexes, catalog.entries


def write_catalog(catalog: Catalog, output: Path):
    rows = []
    for entry in sorted(catalog.entries, key=lambda entry: entry.identifier):
        row = {key: value for key, value in asdict(entry).items() if value}
        row.setdefault("authority", "")
        row.setdefault("date", "")
        rows.append(row)
    data = {"date": catalog.date, "indexes": catalog.indexes, "entries": rows}
    if catalog.archive:
        data["archive"] = catalog.archive
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            with gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped:
                zipped.write((json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
            file.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)


def freeze(cache: Path, snapshot_date: str) -> Catalog:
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
    return Catalog(snapshot_date, tuple(indexes), tuple(entries.values()))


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
    parser.add_argument("--archive", type=Path, help="Lex Iterata GitHub tar.gz to merge into the catalog")
    parser.add_argument("--archive-commit", help="40-character Git revision of the archive")
    parser.add_argument("--official-publications", type=Path, default=OFFICIAL_PUBLICATIONS)
    parser.add_argument("--pdg-gazette", type=Path)
    parser.add_argument("--wallex-article-evidence", type=Path, default=WALLEX_ARTICLE_EVIDENCE)
    args = parser.parse_args(argv)
    if args.freeze or args.archive:
        if not args.date:
            parser.error("--freeze and --archive require --date")
        catalog = freeze(args.freeze, args.date.isoformat()) if args.freeze else read_catalog(args.snapshot)
        if args.archive:
            if not args.archive_commit or not re.fullmatch(r"[a-f0-9]{40}", args.archive_commit):
                parser.error("--archive requires a 40-character --archive-commit")
            from tools.sources.iterata import merge_archive

            catalog = merge_archive(catalog, args.archive, args.archive_commit, args.date.isoformat())
        write_catalog(catalog, args.snapshot)
        return
    catalog = read_catalog(args.snapshot)
    official = {}
    archived = {entry.sid for entry in catalog.entries}
    if args.official_publications.is_file():
        official = {row.entry.sid: row for row in read_official_publications(args.official_publications)
                    if row.entry.sid not in archived}
    pdg = args.pdg_gazette or (args.out / PDG_GAZETTE)
    pdg_publications = ({row.entry.sid: row for row in pdg_supplements(pdg, archived | official.keys())}
                        if pdg.is_file() else {})
    official.update(pdg_publications)
    entries = catalog.entries + tuple(row.entry for row in official.values())
    primary_ids = numac_ids(args.out / "BeLaw/Justel/D")
    additional = tuple(entry for entry in entries if entry.sid not in primary_ids)
    evidence = read_article_evidence(args.wallex_article_evidence) if args.wallex_article_evidence.is_file() else {}
    documents = []
    for entry in additional:
        reviewed = evidence.get(entry.identifier)
        document = entry.document(historical_articles=reviewed.historical_articles if reviewed else ())
        if publication := official.get(entry.sid):
            document = replace(document, title=publication.title)
            if entry.identifier.isdigit() and re.fullmatch(CHRONO_SCAN, publication.url):
                document = replace(document, source="reflex-chrono")
            elif re.fullmatch(BRUSSELS_LOCAL_IDENTIFIER, entry.identifier):
                document = replace(document, source="brussels-local-powers")
            elif entry.sid in pdg_publications:
                document = replace(document, source="pdg-gazette")
        documents.append(document)
    snapshot = Snapshot("refli", catalog.date, tuple(sorted(doc.sid for doc in documents)),
                        tuple(documents), (), (), 0)
    results = args.out / "results/refli"
    results.mkdir(parents=True, exist_ok=True)
    codex_matches = write_codex_links(args.out, additional)
    counts = write_all(snapshot, args.out, results, docs_per_module=500,
                       extra={"archive_records": (catalog.archive or {}).get("records", 0),
                              "archive_unidentified": (catalog.archive or {}).get("unidentified", 0),
                              "archive_revision": (catalog.archive or {}).get("revision", ""),
                              "archive_sha256": (catalog.archive or {}).get("sha256", ""),
                              "mirror_index_pages": len(catalog.indexes),
                              "mirror_index_rows": sum(count for _, count in catalog.indexes),
                              "matched_primary_numacs": len(entries) - len(additional),
                              "matched_codex_numacs": codex_matches,
                              "official_supplemental_publications": len(official.keys() - primary_ids.keys()),
                              "verified_dossiers": sum(bool(entry.dossier) for entry in additional),
                              "documents_with_articles": sum(bool(doc.nodes) for doc in documents),
                              "wallex_historical_articles": sum(len(doc.nodes) - len(entry.articles)
                                                                for entry, doc in zip(additional, documents)),
                              "categories": dict(sorted(Counter(entry.kind for entry in additional).items()))})
    print(f"Refli: {counts['documents_with_data']:,} additional identifiers")


if __name__ == "__main__":
    main()
