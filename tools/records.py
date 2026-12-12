"""Neutral records. Each source adapter emits these; the generator reads only these."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    sid: int
    kind: str            # "heading" or "article"
    label: str
    parent: int          # index + 1 in Document.nodes; 0 = the document
    live: bool
    versions: tuple
    cur: int             # version in force; 0 = none


@dataclass(frozen=True)
class Document:
    source: str
    sid: int
    numac: int
    type: str
    title: str
    date: str
    federal: bool
    has_content: bool
    in_force: bool
    nodes: tuple


@dataclass(frozen=True)
class DocRelation:
    rid: int
    host: int
    host_ver: int        # article version that is the host; 0 = the document
    rtype: int
    rtype_name: str
    target: int


@dataclass(frozen=True)
class ArtRelation:
    rid: int
    host: int
    host_ver: int
    rtype: int
    rtype_name: str
    target: int
    art: int
    ver: int
    nr: str


@dataclass(frozen=True)
class Snapshot:
    source: str
    date: str
    index: tuple         # all document ids of the source, sorted
    documents: tuple     # the documents with data
    doc_rels: tuple
    art_rels: tuple
    not_fetched: int     # article relations whose target document has no data
    # The number of relations that the source states, counted without the parser of the adapter.
    # -1 = the source gives no such number. `tools/check_counts.py` compares it with the Lean text.
    source_doc_rels: int = -1
    source_art_rels: int = -1
    # References in the source that name an act and no article. They are part of
    # `source_art_rels`, but they are not a relation.
    source_without_article: int = 0
    # Second views of a relation from a document to itself ("Wijzigt" and "Gewijzigd bij" under one
    # relation id). They are part of `source_doc_rels`; Lean holds the first view only.
    self_mirrors: int = 0
    # Rows of a relation field with no text and no link. They are part of `source_doc_rels`;
    # they are not a relation.
    empty_rows: int = 0
