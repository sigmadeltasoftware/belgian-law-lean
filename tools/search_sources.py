"""Read source metadata and cached text for the legal search index."""
from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
import re
from urllib.parse import unquote
import zipfile

from tools.fetch import FetchError, Fetcher
from tools.search import LABOUR_DOCKET, SearchDocument, canonical_labour_docket
from tools.sources import codex, etaamb_catalog, gallilex, iterata, legalize, refli, wallex, wallex_legacy, wallex_local

RULING = re.compile(r"^(?:arrêt(?!é)|jugement|vonnis|arrest|urteil)(?:\b|\s)", re.I)
ECLI = re.compile(r"\bECLI:[A-Z]{2}:[A-Z0-9.]+:[0-9]{4}:[A-Z0-9.]+\b", re.I)


def local_documents(args):
    catalog = refli.read_catalog(args.catalog)
    yield from archive_documents(args.archive, catalog)
    if args.official_publications.is_file():
        archived = {entry.identifier for entry in catalog.entries}
        yield from (document for document in official_documents(args.official_publications)
                    if document.identifier not in archived)
    yield from pdg_gazette_documents(args.pdg_gazette)
    if args.etaamb_catalog.is_file():
        yield from etaamb_documents(args.etaamb_catalog, args.etaamb_text_dir, args.etaamb_signed_evidence)
    if args.justel_dir:
        yield from justel_documents(args.justel_dir)
    if args.codex_cache:
        yield from codex_documents(args.codex_cache)
    if args.gallilex_cache:
        yield from gallilex_documents(args.gallilex_cache, args.archive)
    yield from wallex_index_documents(args, args.archive)
    yield from ruling_documents(args)


def ruling_documents(args):
    for path in args.court_catalog:
        yield from court_documents(path)
    for path in args.court_press:
        yield from court_press_documents(path)
    if args.cassation_dir:
        seen = set()
        for doc in cassation_documents(args.cassation_dir):
            key = (doc.identifier, doc.language)
            if key not in seen:
                seen.add(key)
                yield doc
    if args.competition_catalog:
        yield from market_court_documents(args.competition_catalog)
    if args.council_dir:
        yield from council_documents(args.council_dir)
    if args.unia_dir:
        yield from unia_documents(args.unia_dir)
    if args.labour_dir:
        yield from labour_documents(args.labour_dir)


def official_documents(path):
    for row in refli.read_official_publications(path):
        entry = row.entry
        chrono = re.fullmatch(refli.CHRONO_IDENTIFIER, entry.identifier)
        source, numac = ("reflex-chrono", "") if chrono else ("refli", entry.identifier)
        if re.fullmatch(refli.BRUSSELS_LOCAL_IDENTIFIER, entry.identifier):
            source, numac = "brussels-local-powers", ""
        document_type = entry.kind
        if not numac and entry.articles:
            document_type += " (article summary)"
        elif row.summary:
            document_type += " (publication summary)"
        if not entry.adoption_date:
            document_type += " (adoption date unresolved)"
        kind = "Gazette notice" if entry.kind == "Gazette notice" else "Legislation"
        yield SearchDocument(source, entry.identifier, numac, entry.dossier, entry.date,
                             kind, row.language, row.title, row.url, row.body, document_type)


def pdg_gazette_documents(path):
    if path.is_file():
        for publication, _ in refli.read_pdg_gazette(path):
            entry = publication.entry
            document_type = f"{entry.kind} (article summary)" if publication.summary else entry.kind
            yield SearchDocument("pdg-gazette", entry.identifier, entry.identifier, "", entry.date,
                                 "Legislation", "de", publication.title, publication.url, publication.body, document_type)


def etaamb_documents(path, text_directory=None, signed_evidence=etaamb_catalog.SIGNED_EVIDENCE):
    evidence = etaamb_catalog.read_signed_evidence(signed_evidence)
    for row in etaamb_catalog.supplemental_publications(path, evidence):
        publication = row.publication
        dated = row.status == "new-order"
        body = ""
        if text_directory and dated and publication.language == "fr" and (signed := evidence.get(publication.numac)):
            raw = (text_directory / f"{publication.numac}.html").read_bytes()
            body = etaamb_catalog.verified_signed_copy(publication, signed, raw).body
        yield SearchDocument("etaamb", publication.numac, publication.numac, "", publication.date,
                             "Legislation" if dated else "Other", publication.language,
                             publication.title, publication.url, body,
                             row.category if dated else "Undated Gazette publication")


WALLEX_CANONICAL = re.compile(r'<meta property="og:url" content="([^"]+)"')
WALLEX_PARAGRAPH = re.compile(r'<p\b[^>]*class="article-(?:title|paragraph)"[^>]*>(.*?)</p>', re.S)


def wallex_index_documents(args, archive):
    if args.wallex_dir:
        yield from wallex_documents(args.wallex_orders, args.wallex_dir, archive)
        manifest = args.wallex_local_orders
        if manifest is None and any(args.wallex_dir.glob("WALLEX*.listing.html")):
            manifest = wallex_local.MANIFEST
        if manifest is not None:
            yield from wallex_local.search_documents(manifest, args.wallex_dir)


def wallex_documents(manifest, directory, archive=None):
    rows = json.loads(manifest.read_text(encoding="utf-8"))
    archive_orders = None
    for row in rows:
        url, numac, day = row["url"], row["numac"], row["date"]
        path = url.removeprefix(wallex.BASE)
        archive_match = row.get("archive_match") is True
        eli = wallex.ELI.fullmatch(path) or (wallex.SPLIT_ELI.fullmatch(path) if archive_match else None)
        legacy = wallex.LEGACY.fullmatch(path) or wallex.LOCAL_ELI.fullmatch(path)
        part = row.get("part")
        if (not url.startswith(wallex.BASE) or not re.fullmatch(refli.IDENTIFIER, numac)
                or (eli and ("-".join(eli.groups()[:3]) != day or (eli[4] != numac and not archive_match)))
                or part != (eli["part"] if eli else None)
                or not (eli or legacy)):
            raise ValueError(f"{manifest}: inconsistent Wallex order link for {numac}")
        requires_archive = bool(legacy) or archive_match
        if requires_archive and archive_orders is None:
            if archive is None:
                raise ValueError(f"{manifest}: Wallex orders with alternate locators require the Lex Iterata archive")
            wanted = {(item["date"], wallex_legacy.order_title(item["title"])) for item in rows}
            archive_orders = wallex_legacy.archive_orders(archive, wanted)
        identifier = f"{numac}-{part}" if part else numac
        path = directory / f"{identifier}.html"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"{path}: Wallex document checksum differs from the manifest")
        html = raw.decode("utf-8")
        if WALLEX_CANONICAL.findall(html) != [url]:
            raise ValueError(f"{path}: Wallex canonical URL differs from the manifest")
        if requires_archive:
            identified, _, _, _ = wallex_legacy.resolve_legacy(day, row["title"], url, html, archive_orders)
            if identified != numac:
                raise ValueError(f"{path}: Wallex page does not confirm the Gazette identity")
        paragraphs = [text for value in WALLEX_PARAGRAPH.findall(html) if (text := refli.plain(value))]
        if not paragraphs:
            raise ValueError(f"{path}: Wallex order has no searchable provisions")
        document_type = "Walloon government order extract" if row.get("extract") else "Walloon government order"
        yield SearchDocument("wallex", identifier, numac, "", day, "Legislation", "fr", row["title"], url,
                             "\n".join(paragraphs), document_type)


CURIA_CARD = re.compile(r'<li class="curia-itemlist-item"\s*>(.*?)</li>\s*<!--curia-itemlist-item -->', re.S)
CURIA_PDF = re.compile(r'<a href="(upload/docs/application/pdf/[^"\s]+\.pdf)"\s+title="Document in (French|Dutch)"')
CURIA_DATE = re.compile(r'<time datetime=["\']?(\d{2})/(\d{2})/(\d{4})["\']?\s*>')
COUNCIL_HEADER = re.compile(r"^\s*(conseil d.etat, section du contentieux administratif|"
                            r"raad van state, afdeling bestuursrechtspraak)\b")
COUNCIL_NUMBER = re.compile(r"^\s*n(?:o|°|r)\.?\s+(\d{3})\.(\d{3})\s+(?:du|van)\s+"
                            r"(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})\b", re.M)
FRENCH_MONTHS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
                 "aout", "septembre", "octobre", "novembre", "decembre")
UNIA_BASE = "https://www.unia.be/fr/legislation-et-jurisprudence/jurisprudence/"
UNIA_CARD = re.compile(r'<div class="[^"]*\bcard group"')
UNIA_LINK = re.compile(rf'<h3\b[^>]*>\s*<a\b[^>]*href="({re.escape(UNIA_BASE)}([^"/?#]+))"[^>]*>(.*?)</a>',
                       re.S)
UNIA_BODY = re.compile(r'<div class="text-editor[^"]*">(.*?)</div>', re.S)
UNIA_COURT = re.compile(
    r"^(?:pres\.\s*|president (?:du |de la ))?(?:tribunal\b|justice de paix\b|juge de paix\b|"
    r"cour (?:d['’]appel|d['’]assises|du travail|de cassation|constitutionnelle|militaire)\b|"
    r"conseil d['’]etat\b)", re.I)
UNIA_DATE = re.compile(r"\b(\d{1,2})(?:er)? ([a-z]+) (\d{4})\.?$")
LABOUR_BASE = "https://terralaboris.be/"
LABOUR_PDF = re.compile(r'<a\s+href="(IMG/pdf/[^"/#?]+\.pdf)"[^>]*>(.*?)</a>', re.I | re.S)
LABOUR_COURT = re.compile(r"^(?:pres\.\s+)?(?:c\.?\s+trav\.?|trib\.?\s+trav\.?|"
                          r"cour du travail|tribunal du travail)\b", re.I)
LABOUR_DATE = re.compile(r"\b(\d{1,2})(?:er)? ([a-z]+) (\d{4})\b")


def labour_documents(directory):
    """Index dated Belgian labour cases listed with a decision PDF and summary."""
    pages = sorted(directory.glob("topic-*.html"))
    if not pages:
        raise ValueError(f"{directory}: no cached Terra Laboris topic pages")
    seen = set()
    for page in pages:
        _, marker, content = page.read_text(encoding="utf-8").partition('<div id="documents_joints">')
        if not marker:
            raise ValueError(f"{page}: no Terra Laboris decision list")
        for card in content.split('<div class="spip_doc_titre">')[1:]:
            link = LABOUR_PDF.match(card.lstrip())
            summary = re.search(r'<div class="spip_doc_descriptif">(.*?)</div>', card, re.S)
            if not link or not summary:
                continue
            citation = refli.plain(link[2])
            body = refli.plain(summary[1])
            folded = refli.folded(citation)
            listed_date = LABOUR_DATE.search(folded)
            if not LABOUR_COURT.match(folded) or not listed_date or not body:
                continue
            day, month, year = listed_date.groups()
            try:
                decided = date(int(year), FRENCH_MONTHS.index(month) + 1, int(day)).isoformat()
            except ValueError:
                continue
            docket = LABOUR_DOCKET.search(folded, listed_date.end())
            number = canonical_labour_docket(docket) if docket else ""
            court = re.sub(r"[^a-z0-9]+", " ", folded[:listed_date.start()]).strip()
            identifier = f"{court}/{decided}/{number}" if number else link[1]
            if identifier in seen:
                continue
            seen.add(identifier)
            hierarchy = re.search(r'<div class="hierarchie decisions">(.*?)</div>', card, re.S)
            terms = [refli.plain(term) for term in re.findall(r'<a\b[^>]*>(.*?)</a>', hierarchy[1], re.S)] if hierarchy else []
            topic = " · ".join(terms[-2:]) or body[:145].rsplit(" ", 1)[0]
            yield SearchDocument("terra-laboris", identifier, "", number, decided, "Ruling", "fr",
                                 f"{citation} · {topic}", LABOUR_BASE + link[1], body,
                                 "Terra Laboris case summary")


def unia_documents(directory):
    """Read the public case summaries on the French Unia bibliography pages."""
    pages = sorted(directory.glob("fr-*.html"))
    if not pages:
        raise ValueError(f"{directory}: no cached Unia result pages")
    months = {month: i for names in (FRENCH_MONTHS, DUTCH_MONTHS) for i, month in enumerate(names, 1)}
    seen = set()
    for page in pages:
        for card in UNIA_CARD.split(page.read_text(encoding="utf-8"))[1:]:
            link, summary = UNIA_LINK.search(card), UNIA_BODY.search(card)
            if not link or not summary:
                continue
            title = refli.plain(link[3]).replace("\u00ad", "")
            body = refli.plain(summary[1]).replace("\u00ad", "")
            name, identifier = refli.folded(title), unquote(link[2])
            decided = UNIA_DATE.search(name)
            if not decided or not UNIA_COURT.match(name) or not body or identifier in seen:
                continue
            day, month, year = decided.groups()
            if month not in months:
                continue
            decided_on = date(int(year), months[month], int(day)).isoformat()
            seen.add(identifier)
            excerpt = body[:145].rsplit(" ", 1)[0] if len(body) > 145 else body
            yield SearchDocument("unia", identifier, "", "", decided_on, "Ruling", "fr",
                                 f"{title} · {excerpt}", link[1], body, "Unia case summary")


def council_documents(directory):
    """Index Council of State rulings confirmed by the decision header in the Curia copy."""
    catalog = directory / "national-case-law.html"
    cards = CURIA_CARD.findall(catalog.read_text(encoding="utf-8"))
    if not cards:
        raise ValueError(f"{catalog}: no public case-law cards")
    seen = set()
    for card in cards:
        listed_date = CURIA_DATE.search(card)
        if not listed_date:
            continue
        day, month, year = map(int, listed_date.groups())
        decided = date(year, month, day)
        for pdf in CURIA_PDF.finditer(card):
            name = Path(pdf[1]).name
            text = directory / Path(name).with_suffix(".txt")
            if not text.is_file():
                continue
            body = text.read_text(encoding="utf-8").strip()
            folded = refli.folded(body.split("\f", 1)[0])
            court, cited = COUNCIL_HEADER.match(folded), COUNCIL_NUMBER.search(folded)
            if not court or not cited:
                continue
            language = "fr" if pdf[2] == "French" else "nl"
            months = FRENCH_MONTHS if language == "fr" else DUTCH_MONTHS
            printed_language = "fr" if court[1].startswith("conseil") else "nl"
            printed_number = cited[1] + cited[2]
            if (printed_language != language or not name.startswith(printed_number)
                    or cited[4] != months[decided.month - 1]
                    or (int(cited[3]), int(cited[5])) != (decided.day, decided.year)):
                continue
            key = (printed_number, language)
            if key in seen:
                continue
            seen.add(key)
            topics = re.search(r'<div class="curia-itemlist-item-matter">(.*?)</div>', card, re.S)
            terms = [refli.plain(topic) for topic in re.findall(r"<li>(.*?)</li>", topics[1], re.S)] if topics else []
            label = f"Conseil d'État {printed_number}" if language == "fr" else f"Raad van State {printed_number}"
            title = " · ".join([label, *terms])
            yield SearchDocument("council-of-state", printed_number, "", "", decided.isoformat(), "Ruling",
                                 language, title, "https://curia.europa.eu/site/" + pdf[1], body,
                                 "Belgian Council of State judgment")


def archive_documents(path, catalog):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if not catalog.archive or digest != catalog.archive["sha256"]:
        raise ValueError(f"{path}: archive SHA-256 does not match the frozen catalog")
    entries = {entry.identifier: entry for entry in catalog.entries}
    for identifier, text in iterata.archive_markdown(path):
        record = iterata.parse_markdown(identifier, text) if text is not None else None
        if not record or identifier not in entries:
            continue
        opening, _, body = text.removeprefix("---\n").partition("\n---\n")
        fields = dict(iterata.FRONT_FIELD.findall(opening))
        title = refli.plain(fields.get("title-fr", "").strip('"')) or identifier
        publication = entries[identifier]
        if publication.alternate_of:
            canonical = entries[publication.alternate_of]
            yield SearchDocument("refli", identifier, canonical.identifier, "", canonical.adoption_date,
                                 "Legislation", "fr", title, canonical.signed_source, "", publication.kind)
            continue
        document_type = fields.get("type") or publication.kind
        if publication.kind in {"Royal decree", "Federal ministerial decree"} or iterata.REGIONAL_ORDER.fullmatch(publication.kind):
            document_type = publication.kind
        if RULING.match(document_type) or RULING.match(title):
            kind = "Ruling"
        elif "gazette publication" not in publication.kind.lower() or fields.get("section", "").startswith("Lois,"):
            kind = "Legislation"
        else:
            kind = "Other"
        if re.match(r"^(?:avis\b|notice\b|adaptation\b)", title, re.I) or "avis" == document_type.casefold():
            kind = "Gazette notice"
        ecli = ECLI.search(fields.get("ecli") or title)
        body = body.strip()
        if not body and publication.signed_article_summaries:
            paragraphs = []
            for label, summary in publication.signed_article_summaries:
                heading = "Article unique" if label == "unique" else f"Art. {label}"
                paragraphs.append(f"{heading}. {summary}")
            body = "\n".join(paragraphs)
            document_type += " (article summary)"
        yield SearchDocument("refli", identifier, identifier, publication.dossier, publication.adoption_date, kind,
                             "fr", title, publication.signed_source or fields["url"], body, document_type,
                             ecli[0].upper() if ecli else "")


def justel_documents(directory):
    paths = sorted(directory.glob("*.md"))
    if not paths:
        raise ValueError(f"{directory}: the Justel copy contains no Markdown")
    for path in paths:
        text = path.read_text(encoding="utf-8")
        front = legalize.FRONT.match(text)
        if not front:
            raise ValueError(f"{path}: missing Justel metadata")
        fields = dict(legalize.FIELD.findall(front[1]))
        identifier = fields["identifier"]
        if path.stem != identifier:
            raise ValueError(f"{path}: Justel identifier differs from the filename")
        dossier = fields["dossier_number"]
        yield SearchDocument("justel", identifier, identifier, dossier if legalize.DOSSIER.fullmatch(dossier) else "",
                             dossier[:10], "Legislation", fields.get("language", "fr"), fields["title"],
                             fields["source"], text[front.end():].strip(), fields.get("document_type", ""))


def codex_documents(directory):
    cache = Fetcher(directory, min_interval=0, opener=gallilex._offline)
    gazette_links = codex.read_gazette_links()
    for entry in codex.list_ids(cache):
        sid = entry["Id"]
        full = cache.get_json(f"{codex.BASE}/WetgevingDocument/{sid}/VolledigDocument")
        document = full["Document"]
        if sid != document["Id"]:
            raise ValueError(f"Vlaamse Codex cache: unexpected document identity for {sid}")
        headings = [(full.get("Inhoudstafel") or {}).get("Items") or []]
        body = []
        while headings:
            for item in headings.pop():
                if item.get("ItemType") == "H":
                    body.append(item.get("Titel") or "")
                    headings.append(item.get("Items") or [])
        yield SearchDocument("codex", str(sid), str(codex.document_numac(document, gazette_links) or ""), "",
                             (document.get("Datum") or "")[:10], "Legislation", "nl",
                             document.get("Opschrift") or str(sid), entry["Link"]["Href"],
                             "\n".join(body), document.get("WetgevingDocumentType") or "")


def gallilex_title_key(title):
    return " ".join(re.findall(r"[^\W_]+", refli.folded(title)))


def gallilex_gazette_numbers(archive, locators):
    counts = Counter(locators)
    matches = defaultdict(set)
    for identifier, source in iterata.archive_markdown(archive):
        if source is None or not source.startswith("---\n"):
            continue
        opening, separator, _ = source[4:].partition("\n---\n")
        if not separator:
            continue
        fields = dict(iterata.FRONT_FIELD.findall(opening))
        key = (fields.get("date", ""), fields.get("publication", ""), fields.get("page", ""),
               gallilex_title_key(fields.get("title-fr", "")))
        if counts[key] != 1:
            continue
        entry = iterata.parse_markdown(identifier, source)
        if entry and entry.date == key[0]:
            matches[key].add(identifier)
    return {key: next(iter(numbers)) for key, numbers in matches.items() if len(numbers) == 1}


def gallilex_documents(directory, archive):
    cache = gallilex.offline_fetcher(directory)
    documents, locators = [], {}
    topic_fields = ("Mots-clés liés", "Expressions liées", "Thèmes")
    search_fields = {*topic_fields, "Nature juridique", "Date de Moniteur", "Page Moniteur"}
    for sid in gallilex.sitemap_ids(cache)[gallilex.KIND]:
        url = gallilex.act_url(sid)
        try:
            page = cache.get_text(url)
        except FetchError:
            continue
        header, number = gallilex.HEADER.search(page), gallilex.NUMBER.search(page)
        if not header or not number or int(number[1]) != sid:
            raise ValueError(f"Gallilex cache: unexpected document identity for {sid}")
        sections = gallilex.FIELD.split(page)
        fields = {label.strip(): gallilex._plain(content)
                  for label, content in zip(sections[1::2], sections[2::2])
                  if label.strip() in search_fields}
        title = gallilex._plain(header[2])
        body = "\n".join(fields[label] for label in topic_fields
                         if fields.get(label, "") not in ("", "-", "–", "—"))
        documents.append(SearchDocument("gallilex", str(sid), "", "", header[1], "Legislation", "fr",
                                        title or str(sid), url, body, fields.get("Nature juridique", "")))
        published, printed_page = fields.get("Date de Moniteur", ""), fields.get("Page Moniteur", "")
        if not title or not re.fullmatch(r"\d{2}/\d{2}/\d{4}", published) or not re.fullmatch(r"[1-9]\d*", printed_page):
            continue
        try:
            publication_date = datetime.strptime(published, "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        locators[str(sid)] = (header[1], publication_date, printed_page, gallilex_title_key(title))
    numbers = gallilex_gazette_numbers(archive, locators.values())
    for document in documents:
        yield replace(document, numac=numbers.get(locators.get(document.identifier), ""))


def court_documents(path):
    """Index the Court's public judgment descriptions, keywords and dispositions."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path}: no judgments in the court catalog")
    for row in rows:
        number = row["nr"]
        match = re.fullmatch(r"([0-9]{1,3})(?:/([0-9]{2}|[0-9]{4}))?", number)
        lang = row["pdfLang"]
        year = str(date.fromisoformat(row["judgmentDateISO"]).year)
        if not match or lang not in {"fr", "nl"} or match[2] not in {None, year, year[-2:]}:
            raise ValueError(f"{path}: unsupported judgment identity {number} ({lang})")
        serial = int(match[1])
        filename = f"{year}-{serial:03}"
        if row["fileName"] != filename or row["filePath"] != f"/public/{lang[0]}/{year}/{filename}{lang[0]}.pdf":
            raise ValueError(f"{path}: inconsistent court link for {number}")
        topic = refli.plain(row.get("keywords") or row.get("description") or "")
        body = "\n".join(refli.plain(row.get(field) or "") for field in
                         ("description", "availablePart", "keywords", "summary")).strip()
        ecli = f"ECLI:BE:GHCC:{year}:ARR.{serial:03}"
        url = f"https://{lang}.const-court.be/ARR/{serial}/{year}"
        number = f"{serial}/{year}"
        yield SearchDocument("constitutional-court", number, "", "", row["judgmentDateISO"],
                             "Ruling", lang, f"{number} · {topic}" if topic else number, url, body,
                             row.get("courtVerdict") or "", ecli)


def court_press_documents(path):
    """Keep English and German court summaries tied to a verified press-release path."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path}: no judgments in the court press catalog")
    for row in rows:
        number = re.fullmatch(r"([1-9][0-9]{0,2})/([0-9]{4})", row["nr"])
        language = re.match(r"/public/([ed])/", row["filePath"])
        decided = datetime.strptime(row["formatedJudmentDate"], "%d/%m/%Y").date()
        if not number or not language or decided.year != int(number[2]):
            raise ValueError(f"{path}: unsupported press release identity {row['nr']}")
        serial, year = int(number[1]), number[2]
        filename = f"{year}-{serial:03}"
        code = language[1]
        lang = {"e": "en", "d": "de"}[code]
        expected_path = f"/public/{code}/{year}/{filename}{code}-info.pdf"
        short_path = f"/press/{serial}/{year}.pdf"
        if row["filePath"] != expected_path or row["shortPath"] != short_path or row["fileName"] != filename:
            raise ValueError(f"{path}: inconsistent press release link for {row['nr']}")
        description = row.get("description") or ""
        topic = refli.plain(row.get("title") or "".join(description.splitlines()[:1]))
        title = f"{row['nr']} · {topic}" if topic else row["nr"]
        yield SearchDocument("constitutional-court", row["nr"], "", "", decided.isoformat(),
                             "Ruling", lang, title, f"https://{lang}.const-court.be{short_path}",
                             refli.plain(description), "Constitutional Court press summary",
                             f"ECLI:BE:GHCC:{year}:ARR.{serial:03}")


DUTCH_MONTHS = ("januari", "februari", "maart", "april", "mei", "juni",
                "juli", "augustus", "september", "oktober", "november", "december")
DOCKET = r"[A-Z]\.[0-9]{2}\.[0-9]{4}\.[A-Z]"
TRADCAS_HEADER = re.compile(
    rf"^\s*(?P<docket>{DOCKET}(?:[ ;,/-]+{DOCKET})*)\s{{2,}}"
    rf"(?P<day>\d{{1,2}}) (?P<month>{'|'.join(DUTCH_MONTHS)}) (?P<year>\d{{4}})(?:\s{{2,}}(?P<id_line>.*))?$")
TRADCAS_ECLI = re.compile(r"ECLI:BE:CASS:(\d{4}):ARR\.(\d{8})(?:\.[0-9A-Z]+)+")
TRADCAS_TOPIC = re.compile(r"^[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ ’'(),/&-]{4,} - ")


def tradcas_documents(text, url, year):
    """Bind the Court's bilingual abstracts to their dated docket headings."""
    header = None
    paragraphs = []
    seen = set()

    def documents():
        if header is None:
            return
        docket, decided, ecli, page = header
        for language, index in (("fr", 1), ("nl", 0)):
            body = "\n".join(pair[index] for pair in paragraphs).strip()
            if not body:
                continue
            topic = next((pair[index] for pair in paragraphs if TRADCAS_TOPIC.match(pair[index])), "")
            if not topic:
                topic = " ".join(body.split())[:150]
            identifier = ecli or f"{docket}@{decided}"
            if (identifier, language) not in seen:
                seen.add((identifier, language))
                yield SearchDocument("court-of-cassation", identifier, "", "", decided, "Ruling", language,
                                     f"{docket} · {topic}", f"{url}#page={page}", body, "TradCAS abstract", ecli)

    for page, block in enumerate(text.split("\f"), 1):
        for line in block.splitlines():
            match = TRADCAS_HEADER.fullmatch(line)
            if match:
                yield from documents()
                paragraphs.clear()
                docket = re.findall(DOCKET, match["docket"])[0]
                decided = date(int(match["year"]), DUTCH_MONTHS.index(match["month"]) + 1, int(match["day"]))
                id_line = match["id_line"] or ""
                ecli = TRADCAS_ECLI.search(id_line)
                # Before ECLIs appeared in these volumes, the date and docket identify the ruling.
                confirmed = (ecli[1] == str(decided.year) and ecli[2] == decided.strftime("%Y%m%d")
                             if ecli else year < 2015 and "AC nr." in id_line)
                header = (docket, decided.isoformat(), ecli[0] if ecli else "", page) if confirmed else None
            elif header and not re.search(r"https?://|^\s*(?:AC nr\.|(?:(?:Pagina|Page) )?\d+)\s*$", line):
                if len(line) - len(line.lstrip()) >= 36:
                    paragraphs.append(("", line.strip()))
                else:
                    columns = re.split(r" {5,}", line.strip(), maxsplit=1)
                    paragraphs.append((columns[0], columns[1] if len(columns) == 2 else ""))
    yield from documents()


def cassation_documents(directory):
    paths = sorted(directory.glob("tradcas-*.txt"))
    if not paths:
        raise ValueError(f"{directory}: no TradCAS PDF text files")
    for path in paths:
        year = int(path.stem.removeprefix("tradcas-"))
        name = f"Tradcas%20{year}" if year >= 2020 else f"tradcas_{year}"
        url = f"https://www.cass.be/pdf/{name}.pdf"
        yield from tradcas_documents(path.read_text(encoding="utf-8"), url, year)
    for path in sorted(directory.glob("lb-*.txt")):
        *edition, language = path.stem.split("-")[1:]
        if language not in {"fr", "nl"} or not edition or not all(part.isdigit() for part in edition):
            raise ValueError(f"{path}: invalid Libercas filename")
        name = "%20".join(("LB", *edition, language.upper()))
        yield from libercas_documents(path.read_text(encoding="utf-8"), f"https://www.cass.be/pdf/{name}.pdf", language)


LIBERCAS_DATE = re.compile(
    rf"^(?:Cass\.,?\s*)?(\d{{1,2}})(?:/(\d{{1,2}})/| ({'|'.join(DUTCH_MONTHS)}) )(\d{{4}})\b")


def libercas_documents(text, url, language):
    """Read abstracts followed by the Court's date and ECLI citation."""
    paragraphs = []
    seen = set()
    topic = ""
    for page, block in enumerate(text.split("\f")[1:], 2):
        for line in block.splitlines():
            line = line.strip()
            citation = LIBERCAS_DATE.match(line)
            if citation and ("ECLI:" in line or "Cass." in line):
                ecli = TRADCAS_ECLI.search(line)
                day, month, named_month, year = citation.groups()
                decided = date(int(year), int(month) if month else DUTCH_MONTHS.index(named_month) + 1, int(day))
                if (ecli and ecli[1] == year and ecli[2] == decided.strftime("%Y%m%d")
                        and ecli[0] not in seen and paragraphs):
                    seen.add(ecli[0])
                    docket = re.search(DOCKET, line)
                    subtitle = " ".join(next((content for content, _ in paragraphs if content != topic),
                                             paragraphs[0][0]).split())[:130]
                    title = " · ".join(filter(None, (docket[0] if docket else ecli[0], topic, subtitle)))
                    start_page = paragraphs[0][1]
                    body = "\n".join(content for content, _ in paragraphs)
                    yield SearchDocument("court-of-cassation", ecli[0], "", "", decided.isoformat(), "Ruling",
                                         language, title, f"{url}#page={start_page}", body, "Libercas abstract", ecli[0])
                paragraphs.clear()
            elif (line and not line.startswith("Libercas ") and "http" not in line
                  and not re.fullmatch(rf"\d+\s*/\s*\d+|{DOCKET}", line)):
                if re.fullmatch(r"[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ ’'(),/&-]{2,}", line):
                    topic = line
                paragraphs.append((line, page))


def market_court_documents(path):
    """Use court listings from the competition dataset, whose text may be the decision under appeal."""
    with zipfile.ZipFile(path) as archive, archive.open("bma_abc_decisions.json") as source:
        rows = json.load(source)
    for row in rows:
        if row["category"] != "Arrêts de la Cour d'appel de Bruxelles":
            continue
        slug = row["slug"]
        decided = date.fromisoformat(row["decision_date"]).isoformat()
        for language in ("fr", "nl"):
            metadata = row["translations"].get(language) or {}
            title = metadata.get("title")
            url = row.get(f"url_{language}")
            if title and url:
                # The public landing page explicitly distinguishes the judgment from the challenged decision.
                title = " · ".join(filter(None, (title, metadata.get("case_type"), metadata.get("economic_sector"))))
                yield SearchDocument("brussels-court-of-appeal", f"{slug}@{decided}", "", "", decided,
                                     "Ruling", language, title, url, "", "Competition appeal listing")
