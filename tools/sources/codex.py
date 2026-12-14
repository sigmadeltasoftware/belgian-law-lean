"""Adapter for the Vlaamse Codex open data API: source JSON → neutral records.

A relation in the Codex is one record that the API shows from both sides, with the same `Id`
and the inverse type name. This adapter stores each view: one for each (relation, host).
"""
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re

from tools.records import ArtRelation, DocRelation, Document, Node, Snapshot

BASE = "https://codex.opendata.api.vlaanderen.be/api"
INTERVAL = 1.0   # seconds between two requests
SOURCE = "codex"
PAGE = 500
GAZETTE_LINKS = Path(__file__).resolve().parents[2] / "data/codex-gazette-links.json"


@dataclass(frozen=True)
class GazetteLink:
    identifier: int
    source_numac: int
    numac: int
    date: str
    title: str

    def verified_numac(self, source_numac, day, title):
        if (day != self.date or title != self.title
                or source_numac not in (self.source_numac, self.numac)):
            raise ValueError(f"Vlaamse Codex document identity changed for {self.identifier}")
        return self.numac


def read_gazette_links(path=GAZETTE_LINKS):
    verified = {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        link = GazetteLink(*(row[key] for key in ("identifier", "source_numac", "numac", "date", "title")))
        if (type(link.identifier) is not int or link.identifier <= 0 or link.identifier in verified
                or type(link.source_numac) is not int or not 0 <= link.source_numac <= 9999999999
                or type(link.numac) is not int or not 1000000000 <= link.numac <= 9999999999
                or link.date != date.fromisoformat(link.date).isoformat() or not link.title.strip()
                or not re.fullmatch(rf"https://etaamb\.openjustice\.be/nl/[^/]+_n{link.numac}\.html", row["source"])
                or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
            raise ValueError(f"{path}: inconsistent Gazette evidence for Codex document {link.identifier}")
        verified[link.identifier] = link
    return verified


def document_numac(meta, links):
    source_numac = meta.get("Numac") or 0
    link = links.get(meta["Id"])
    return link.verified_numac(source_numac, (meta.get("Datum") or "")[:10], meta.get("Opschrift") or "") \
        if link else source_numac


def in_force(start, end, snapshot_date: str) -> bool:
    """In force on the snapshot date: started on or before it, and not ended on or before it."""
    return (not start or start[:10] <= snapshot_date) and (not end or end[:10] > snapshot_date)


class CodexError(Exception):
    """A reply of the Codex API does not have the expected content."""


def _pages(f, url: str) -> list:
    """All `ResultatenLijst` items of a paged call. A reply that gives fewer items than its
    `TotaalAantal` states is an error: a silent short list makes relations vanish."""
    items, total = [], None
    while total is None or len(items) < total:
        page_url = f"{url}?take={PAGE}&skip={len(items)}"
        reply = f.get_json(page_url)
        if not isinstance(reply, dict) or not isinstance(reply.get("ResultatenLijst"), list) \
                or not isinstance(reply.get("TotaalAantal"), int):
            raise CodexError(f"{page_url}: no result list in the reply")
        got, total = reply["ResultatenLijst"], reply["TotaalAantal"]
        if not got and len(items) < total:
            raise CodexError(f"{page_url}: {len(items)} items, but TotaalAantal is {total}")
        items.extend(got)
    return items


def list_ids(f) -> list:
    return _pages(f, f"{BASE}/WetgevingDocument")


def _label(item) -> str:
    return " ".join((item.get("Titel") or "").split())


def article_number(s) -> str:
    """An article number in one form: white space collapsed, and one trailing period dropped.

    The Codex prints the same number as `10` in the contents table and as `10.` in a relation."""
    s = " ".join((s or "").split())
    return s[:-1] if s.endswith(".") else s


def parse_document(full: dict, snapshot_date: str, gazette_links=None) -> Document:
    meta = full["Document"]
    nodes = []

    def walk(items, parent):
        for item in items or []:
            kind = item.get("ItemType")
            if kind == "H":
                nodes.append(Node(item["Id"], "heading", _label(item), parent, True, (), 0))
                walk(item.get("Items"), len(nodes))
            elif kind == "A":
                versions = [v for v in item.get("Items") or [] if v.get("ItemType") == "AV"]
                cur = next((v["Id"] for v in versions
                            if in_force(v.get("StartDatum"), v.get("EindDatum"), snapshot_date)), 0)
                nodes.append(Node(item["Id"], "article", article_number(item.get("Titel")), parent, cur != 0,
                                  tuple(v["Id"] for v in versions), cur))

    walk((full.get("Inhoudstafel") or {}).get("Items"), 0)
    return Document(
        source=SOURCE, sid=meta["Id"], numac=document_numac(meta, gazette_links or {}),
        type=meta.get("WetgevingDocumentType") or "", title=" ".join((meta.get("Opschrift") or "").split()),
        date=(meta.get("Datum") or "")[:10], federal=bool(meta.get("IsFederaal")),
        has_content=bool(meta.get("HeeftInhoud")),
        in_force=in_force(meta.get("StartDatum"), meta.get("EindDatum"), snapshot_date),
        nodes=tuple(nodes))


def parse_doc_rels(host: int, host_ver: int, items: list) -> list:
    return [DocRelation(x["Id"], host, host_ver, x["RelatieTypeId"], x.get("RelatieType") or "",
                        x["WetgevingDocumentId"]) for x in items]


def parse_art_rels(host: int, host_ver: int, items: list) -> list:
    return [ArtRelation(x["Id"], host, host_ver, x["RelatieTypeId"], x.get("RelatieType") or "",
                        x["WetgevingDocumentId"], x.get("WetgevingArtikelId") or 0,
                        x.get("WetgevingArtikelVersieId") or 0, article_number(x.get("ArtikelNummer")))
            for x in items]


def load(f, doc_ids: list, deep_ids: list, progress=None) -> Snapshot:
    """Read the documents `doc_ids`, and the relations of the article versions of `deep_ids`."""
    date = f.get_json(f"{BASE}/WetgevingDocument/BijgewerktTot")[:10]
    index = tuple(sorted(x["Id"] for x in list_ids(f)))
    deep = set(deep_ids)
    gazette_links = read_gazette_links()
    documents, doc_rels, art_rels = [], {}, {}
    stated = {id(doc_rels): 0, id(art_rels): 0}   # items that the source returned, before any parse
    mirrors = 0

    def keep(store, rels):
        nonlocal mirrors
        stated[id(store)] += len(rels)
        for r in rels:
            first = store.setdefault((r.rid, r.host, r.host_ver), r)
            if store is doc_rels and first is not r and r.target == r.host == first.target and r.rtype != first.rtype:
                mirrors += 1

    for n, sid in enumerate(doc_ids):
        if progress:
            progress(n, len(doc_ids), sid)
        doc = parse_document(f.get_json(f"{BASE}/WetgevingDocument/{sid}/VolledigDocument"), date, gazette_links)
        documents.append(doc)
        keep(doc_rels, parse_doc_rels(sid, 0, _pages(f, f"{BASE}/WetgevingDocument/{sid}/DocumentRelaties")))
        keep(art_rels, parse_art_rels(sid, 0, _pages(f, f"{BASE}/WetgevingDocument/{sid}/ArtikelversieRelaties")))
        if sid in deep:
            for node in doc.nodes:
                if node.cur:
                    ver = f"{BASE}/WetgevingArtikelVersie/{node.cur}"
                    keep(doc_rels, parse_doc_rels(sid, node.cur, _pages(f, f"{ver}/DocumentRelaties")))
                    keep(art_rels, parse_art_rels(sid, node.cur, _pages(f, f"{ver}/ArtikelversieRelaties")))

    with_data = set(doc_ids)
    arts = tuple(art_rels.values())
    return Snapshot(SOURCE, date, index, tuple(documents), tuple(doc_rels.values()), arts,
                    sum(1 for r in arts if r.target not in with_data),
                    source_doc_rels=stated[id(doc_rels)], source_art_rels=stated[id(art_rels)],
                    self_mirrors=mirrors)
