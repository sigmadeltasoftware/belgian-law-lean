"""Read source metadata and cached text for the legal search index."""
import hashlib
import json
import re

from tools.fetch import FetchError, Fetcher
from tools.search import SearchDocument
from tools.sources import codex, gallilex, iterata, legalize, refli

RULING = re.compile(r"^(?:arrêt(?!é)|jugement|vonnis|arrest|urteil)(?:\b|\s)", re.I)
ECLI = re.compile(r"\bECLI:[A-Z]{2}:[A-Z0-9.]+:[0-9]{4}:[A-Z0-9.]+\b", re.I)


def local_documents(args):
    catalog = refli.read_catalog(args.catalog)
    yield from archive_documents(args.archive, catalog)
    if args.justel_dir:
        yield from justel_documents(args.justel_dir)
    if args.codex_cache:
        yield from codex_documents(args.codex_cache)
    if args.gallilex_cache:
        yield from gallilex_documents(args.gallilex_cache)
    for path in args.court_catalog:
        yield from court_documents(path)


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
        document_type = fields.get("type") or publication.kind
        if RULING.match(document_type) or RULING.match(title):
            kind = "Ruling"
        elif "gazette publication" not in publication.kind.lower() or fields.get("section", "").startswith("Lois,"):
            kind = "Legislation"
        else:
            kind = "Other"
        if re.match(r"^(?:avis\b|notice\b|adaptation\b)", title, re.I) or "avis" == document_type.casefold():
            kind = "Gazette notice"
        ecli = ECLI.search(fields.get("ecli") or title)
        yield SearchDocument("refli", identifier, identifier, publication.dossier, publication.date, kind,
                             "fr", title, fields["url"], body.strip(), document_type,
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
        yield SearchDocument("codex", str(sid), str(document.get("Numac") or ""), "",
                             (document.get("Datum") or "")[:10], "Legislation", "nl",
                             document.get("Opschrift") or str(sid), entry["Link"]["Href"],
                             "\n".join(body), document.get("WetgevingDocumentType") or "")


def gallilex_documents(directory):
    cache = gallilex.offline_fetcher(directory)
    for sid in gallilex.sitemap_ids(cache)[gallilex.KIND]:
        url = gallilex.act_url(sid)
        try:
            page = cache.get_text(url)
        except FetchError:
            continue
        header, number = gallilex.HEADER.search(page), gallilex.NUMBER.search(page)
        if not header or not number or int(number[1]) != sid:
            raise ValueError(f"Gallilex cache: unexpected document identity for {sid}")
        yield SearchDocument("gallilex", str(sid), "", "", header[1], "Legislation", "fr",
                             gallilex._plain(header[2]) or str(sid), url, "")

def court_documents(path):
    """Index the Court's public judgment descriptions, keywords and dispositions."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path}: no judgments in the court catalog")
    for row in rows:
        number = row["nr"]
        match = re.fullmatch(r"([0-9]{1,3})/([0-9]{4})", number)
        lang = row["pdfLang"]
        if not match or lang not in {"fr", "nl"} or row["judgmentDateISO"][:4] != match[2]:
            raise ValueError(f"{path}: unsupported judgment identity {number} ({lang})")
        serial, year = int(match[1]), match[2]
        filename = f"{year}-{serial:03}"
        if row["fileName"] != filename or row["filePath"] != f"/public/{lang[0]}/{year}/{filename}{lang[0]}.pdf":
            raise ValueError(f"{path}: inconsistent court link for {number}")
        topic = refli.plain(row.get("keywords") or row.get("description") or "")
        body = "\n".join(refli.plain(row.get(field) or "") for field in
                         ("description", "availablePart", "keywords", "summary")).strip()
        ecli = f"ECLI:BE:GHCC:{year}:ARR.{serial:03}"
        url = f"https://{lang}.const-court.be/ARR/{serial}/{year}"
        yield SearchDocument("constitutional-court", number, "", "", row["judgmentDateISO"],
                             "Ruling", lang, f"{number} · {topic}" if topic else number, url, body,
                             row.get("courtVerdict") or "", ecli)
