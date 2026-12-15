from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from tools.search import build_index, search
from tools.search_sources import archive_documents
from tools.sources import iterata
from tools.sources.refli import Catalog, Entry, read_catalog, write_catalog


class Archive(unittest.TestCase):
    def test_verified_order_type_refines_only_generic_classification(self):
        types = (
            ("Order", "Royal decree", "Royal decree"),
            ("Order", "Ministerial order, issuer unclassified", "Ministerial order, issuer unclassified"),
            ("Ministerial order, issuer unclassified", "Federal ministerial decree", "Federal ministerial decree"),
            ("Ministerial order, issuer unclassified", "Brussels ministerial order", "Brussels ministerial order"),
            ("Ministerial order, issuer unclassified", "Brussels government order", "Ministerial order, issuer unclassified"),
            ("Federal ministerial decree", "Brussels ministerial order", "Federal ministerial decree"),
            ("Wallonia ministerial order", "Brussels ministerial order", "Wallonia ministerial order"),
            ("Wallonia order", "Wallonia government order", "Wallonia government order"),
            ("Wallonia order", "Brussels government order", "Wallonia order"),
            ("Brussels government order", "Wallonia government order", "Brussels government order"),
            ("Order", "Gazette publication", "Order"),
            ("Law", "Royal decree", "Law"),
        )
        entries = tuple(Entry(f"20240000{i:02}", "2024-01-05", old, "Original authority")
                        for i, (old, _, _) in enumerate(types))
        recovered = tuple((old.identifier, Entry(old.identifier, old.date, found, "Archive authority"))
                          for old, (_, found, _) in zip(entries, types))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.tar.gz"
            path.write_bytes(b"fixture")
            with patch.object(iterata, "archive_entries", return_value=recovered):
                result = iterata.merge_archive(Catalog("2024-01-05", (), entries), path, "archive", "2024-01-05")
        self.assertEqual([(e.identifier, e.kind, e.authority) for e in result.entries],
                         [(e.identifier, expected, e.authority) for e, (_, _, expected) in zip(entries, types)])

    def test_exact_identity_and_article_structure(self):
        text = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/2024/01/05/2024000042/justel
title-fr: "Arrêté ministériel"
date: 2024-01-05
source: Intérieur
number: 2024000042
case: 2024-01-05/03
---

**Article 1er.** Texte
**Art. 2.** (Abrogé)
**Art. 3bis.** Texte
"""
        entry = iterata.parse_markdown("2024000042", text)
        self.assertIsNotNone(entry)
        self.assertEqual((entry.identifier, entry.dossier, entry.articles),
                         ("2024000042", "2024-01-05/03", ("1", "3bis")))
        self.assertIsNone(iterata.parse_markdown("2024000042", text.replace(
            "number: 2024000042", "number: 2024000043")))
        self.assertIsNone(iterata.parse_markdown("2024000042", text.replace(
            "/2024000042/justel", "/2024000043/justel")))
        self.assertFalse(iterata.parse_markdown("2024000042", text.replace(
            "case: 2024-01-05/03", "case: 2024-01-06/03")).dossier)

    def test_original_gazette_link_uses_numac_and_keeps_unknown_date(self):
        text = """---
url: https://www.ejustice.just.fgov.be/cgi/article.pl?language=fr&numac_search=2024000042
number: 2024000042
date:
case:
title-fr: "Avis"
---
"""
        entry = iterata.parse_markdown("2024000042", text)
        self.assertEqual((entry.date, entry.kind, entry.dossier), ("", "Gazette publication", ""))
        self.assertIsNone(iterata.parse_markdown("2024000042", text.replace(
            "numac_search=2024000042", "numac_search=2024000043")))

    def test_historical_ministry_label_requires_verified_period(self):
        identifier = "1987000042"
        archive_record = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/1987/02/04/1987000042/justel
number: 1987000042
date: 1987-02-04
source: Santé Publique et Famille
title-fr: "Arrêté ministériel fixant les critères (1)"
---

**Article 1er.** Texte
"""
        self.assertEqual(iterata.parse_markdown(identifier, archive_record).kind, "Federal ministerial decree")
        new_ministry = archive_record.replace("/02/04/", "/02/05/").replace("1987-02-04", "1987-02-05")
        self.assertEqual(iterata.parse_markdown(identifier, new_ministry).kind, "Ministerial order, issuer unclassified")
        self.assertEqual(iterata.parse_markdown(identifier, new_ministry.replace(
            "Santé Publique et Famille", "Santé Publique et Environnement")).kind, "Federal ministerial decree")
        self.assertEqual(iterata.parse_markdown(identifier, archive_record.replace(
            "Santé Publique et Famille", "Commission sanitaire")).kind, "Ministerial order, issuer unclassified")
        self.assertEqual(iterata.parse_markdown(identifier, archive_record.replace(
            "critères (1)", "critères. - Erratum")).kind, "Ministerial order, issuer unclassified")
        self.assertEqual(iterata.parse_markdown(identifier, archive_record.replace(
            "Santé Publique et Famille", "Région wallonne")).kind, "Wallonia ministerial order")

        for adoption, expected in (
                ("1984-06-24", "Ministerial order, issuer unclassified"),
                ("1984-06-25", "Federal ministerial decree"),
                ("1994-09-18", "Federal ministerial decree"),
                ("1994-09-19", "Ministerial order, issuer unclassified")):
            with self.subTest(adoption=adoption):
                order = (archive_record.replace("1987/02/04", adoption.replace("-", "/"))
                         .replace("1987-02-04", adoption)
                         .replace("Santé Publique et Famille", "Intérieur - Fonction publique"))
                self.assertEqual(iterata.parse_markdown(identifier, order).kind, expected)

        foreign_affairs = archive_record.replace(
            "Santé Publique et Famille", "Affaires étrangères - Commerce extérieur - Coopération au Développement")
        self.assertEqual(iterata.parse_markdown(identifier, foreign_affairs).kind, "Federal ministerial decree")
        self.assertEqual(iterata.parse_markdown(identifier, foreign_affairs.replace(
            "1987/02/04", "1999/02/04")).kind, "Ministerial order, issuer unclassified")

        for caption in ("Communications", "Travaux publics"):
            with self.subTest(caption=caption):
                transitional_order = (archive_record.replace("1987/02/04", "1991/12/31")
                                      .replace("1987-02-04", "1991-12-31")
                                      .replace("Santé Publique et Famille", caption))
                self.assertEqual(iterata.parse_markdown(identifier, transitional_order).kind, "Federal ministerial decree")
                successor = transitional_order.replace("1991/12/31", "1992/01/01").replace("1991-12-31", "1992-01-01")
                self.assertEqual(iterata.parse_markdown(identifier, successor).kind, "Ministerial order, issuer unclassified")

        for caption in ("Éducation nationale", "Éducation nationale - Enseignement"):
            for adoption, expected in (
                    ("1983-04-30", "Ministerial order, issuer unclassified"),
                    ("1983-05-01", "Federal ministerial decree"),
                    ("1988-12-31", "Federal ministerial decree"),
                    ("1989-01-01", "Ministerial order, issuer unclassified")):
                with self.subTest(caption=caption, adoption=adoption):
                    order = (archive_record.replace("1987/02/04", adoption.replace("-", "/"))
                             .replace("1987-02-04", adoption)
                             .replace("Santé Publique et Famille", caption))
                    self.assertEqual(iterata.parse_markdown(identifier, order).kind, expected)

    def test_pre_reform_ministerial_order_requires_original_dated_eli(self):
        identifier = "1969122001"
        original = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/1969/12/20/1969122001/justel
number: 1969122001
date: 1969-12-20
publication: 1969-12-29
source:
title-fr: "Arrêté ministériel fixant les tarifs"
---
"""
        unclassified = "Ministerial order, issuer unclassified"
        self.assertEqual(iterata.parse_markdown(identifier, original).kind, "Federal ministerial decree")
        later_identifier = "1974072001"
        before_regionalisation = (original.replace(identifier, later_identifier)
                                  .replace("1969/12/20", "1974/07/20")
                                  .replace("1969-12-20", "1974-07-20")
                                  .replace("1969-12-29", "1974-07-31"))
        entry = iterata.parse_markdown(later_identifier, before_regionalisation)
        self.assertEqual(entry.kind, "Federal ministerial decree")
        after_cutoff = before_regionalisation.replace("1974-07-31", "1974-08-01")
        self.assertEqual(iterata.parse_markdown(later_identifier, after_cutoff).kind, unclassified)
        for changed in (
                original.replace("1969-12-29", "1969-12-19"),
                original.replace("date: 1969-12-20", "date: 1969-12-19"),
                original.replace("1969-12-29", "1969-02-31"),
                original.replace("1969-12-29", ""),
                original.replace("source:", "source: Commission des tarifs"),
                original.replace("les tarifs", "les tarifs. - Erratum")):
            self.assertEqual(iterata.parse_markdown(identifier, changed).kind, unclassified, changed)
        mismatched = original.replace("/1969122001/justel", "/1969122002/justel")
        self.assertIsNone(iterata.parse_markdown(identifier, mismatched))

    def test_parallel_wartime_gazettes_require_issuer_evidence(self):
        identifier = "1940111450"
        record = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/1940/11/14/1940111450/justel
number: 1940111450
date: 1940-11-14
publication: 1940-12-29
title-fr: "Arrêté ministériel approuvant les listes des médicaments obligatoires"
---
"""
        entry = iterata.parse_markdown(identifier, record)
        self.assertEqual(entry.kind, "Ministerial order, issuer unclassified")

    def test_gazette_federal_order_requires_its_own_publication_evidence(self):
        identifier = "2024000042"
        royal = """---
url: https://www.ejustice.just.fgov.be/cgi/article.pl?language=fr&sum_date=2024-01-08&numac_search=2024000042
number: 2024000042
date: 2024-01-05
publication: 2024-01-08
source: Service public fédéral Finances
title-fr: "Arrêté royal allouant une subvention (1)"
type: Arrêté royal
section: Lois, décrets, ordonnances et règlements
---
"""
        ministerial = royal.replace("Arrêté royal", "Arrêté ministériel")
        self.assertEqual(iterata.parse_markdown(identifier, royal).kind, "Royal decree")
        self.assertEqual(iterata.parse_markdown(identifier, ministerial).kind, "Federal ministerial decree")
        unverified = (
            royal.replace("subvention (1)", "subvention. – Errata (1)"),
            royal.replace("subvention (1)", "subvention (Traduction allemande)"),
            royal.replace("subvention (1)", "subvention - Addendum"),
            royal.replace("sum_date=2024-01-08", "sum_date=2024-01-09"),
            royal.replace("date: 2024-01-05", "date: 2024-01-10"),
            royal.replace("type: Arrêté royal", "type: Décision"),
            royal.replace("section: Lois, décrets, ordonnances et règlements", "section: Avis officiels"),
            royal.replace("Arrêté royal allouant", "Décision citant un arrêté royal allouant"),
            ministerial.replace("Service public fédéral Finances", "Administration inconnue"),
        )
        actual = [iterata.parse_markdown(identifier, text).kind for text in unverified]
        self.assertEqual(actual, ["Gazette publication"] * len(unverified))
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "archive.tar.gz"
            archive.write_bytes(b"fixture")
            previous = Catalog("2024-01-05", (), (Entry(identifier, "2024-01-05", "Gazette publication", ""),))
            with patch.object(iterata, "archive_markdown", return_value=[(identifier, ministerial)]):
                catalog = iterata.merge_archive(previous, archive, "archive", "2024-01-05")
                self.assertEqual(catalog.entries[0].kind, "Federal ministerial decree")
                found, = archive_documents(archive, catalog)
                self.assertEqual((found.numac, found.kind, found.document_type),
                                 (identifier, "Legislation", "Federal ministerial decree"))

    def test_signed_date_preserves_archived_dossier_and_filters_on_adoption(self):
        identifier = "1980013100"
        text = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/1980/04/16/1980013100/justel
number: 1980013100
date: 1980-04-16
publication: 1980-04-16
case: 1980-04-16/01
source: Santé Publique et Famille
title-fr: "Arrêté ministériel fixant le barème des crèches"
---
"""
        original = iterata.parse_markdown(identifier, text)
        verified = replace(original, kind="Flanders ministerial order", signed_date="1980-01-31",
                           signed_source="http://reflex.raadvst-consetat.be/reflex/pdf/Mbbs/1980/04/16/70139.pdf#page=1")
        with tempfile.TemporaryDirectory() as work:
            archive, snapshot, index = (Path(work) / path for path in ("archive.tar.gz", "refli.json.gz", "search.sqlite"))
            archive.write_bytes(b"fixture")
            catalog = Catalog("2026-12-15", (), (verified,))
            for bad in (replace(verified, signed_source=""), replace(verified, signed_date="1980-04-17"),
                        replace(verified, signed_source=verified.signed_source.replace("/04/16/", "/04/31/"))):
                write_catalog(replace(catalog, entries=(bad,)), snapshot)
                with self.assertRaisesRegex(ValueError, "invalid signed adoption evidence"):
                    read_catalog(snapshot)
            erratum = replace(verified, signed_source=verified.signed_source.replace("70139.pdf", "70139e.pdf"))
            write_catalog(replace(catalog, entries=(erratum,)), snapshot)
            try:
                reviewed, = read_catalog(snapshot).entries
            except ValueError as error:
                self.fail(f"The verified Gazette erratum was rejected: {error}")
            self.assertEqual(reviewed.signed_source, erratum.signed_source)
            write_catalog(catalog, snapshot)
            with patch.object(iterata, "archive_markdown", return_value=[(identifier, text)]):
                merged = iterata.merge_archive(read_catalog(snapshot), archive, "archive", "2026-12-15")
                entry, = merged.entries
                self.assertEqual((entry.date, entry.dossier), (original.date, original.dossier))
                self.assertEqual(entry.document().date, "1980-01-31")
                row, = archive_documents(archive, merged)
            self.assertEqual((row.date, row.dossier, row.url, row.document_type),
                             ("1980-01-31", original.dossier, verified.signed_source, verified.kind))
            build_index(index, [row])
            with closing(sqlite3.connect(index)) as db:
                found, = search(db, original.dossier, to_date=date(1980, 1, 31))
                self.assertEqual(found["numac"], identifier)
                self.assertEqual(search(db, original.dossier, from_date=date(1980, 4, 16)), [])

    def test_archive_uses_signed_article_summaries_for_empty_body(self):
        identifier = "1983120611"
        markdown = """---
url: https://www.ejustice.just.fgov.be/eli/arrete/1983/12/06/1983120611/justel
number: 1983120611
date: 1983-12-06
case: 1983-12-06/11
title-fr: "Arrêté ministériel"
---
"""
        original = iterata.parse_markdown(identifier, markdown)
        source = "https://www.ejustice.just.fgov.be/mopdf/1983/12/23_1.pdf#page=25"
        summaries = (("1", "Nomination à la chambre francophone."),
                     ("2", "Nomination à la chambre néerlandophone."))
        verified = replace(original, kind="Federal ministerial decree", signed_date=original.date,
                           signed_source=source, articles=("1", "2"), signed_article_summaries=summaries)
        with tempfile.TemporaryDirectory() as work:
            archive, snapshot, index = (Path(work) / name for name in ("archive.tar.gz", "refli.json.gz", "search.sqlite"))
            archive.write_bytes(b"fixture")
            catalog = Catalog("2026-12-15", (), (verified,))
            write_catalog(catalog, snapshot)
            reviewed = read_catalog(snapshot)
            self.assertEqual(reviewed.entries[0].signed_article_summaries, summaries)
            with patch.object(iterata, "archive_markdown", return_value=[(identifier, markdown)]):
                merged = iterata.merge_archive(reviewed, archive, "archive", "2026-12-15")
                row, = archive_documents(archive, merged)
            self.assertEqual((row.identifier, row.url, row.document_type),
                             (identifier, source, "Federal ministerial decree (article summary)"))
            self.assertIn("Art. 2. Nomination à la chambre néerlandophone.", row.body)
            build_index(index, [row])
            with closing(sqlite3.connect(index)) as db:
                found, = search(db, "néerlandophone")
                self.assertEqual(found["numac"], identifier)

            full_text = "**Article 1er.** Texte intégral."
            with patch.object(iterata, "archive_markdown", return_value=[(identifier, markdown + full_text)]):
                merged = iterata.merge_archive(reviewed, archive, "new-archive", "2026-12-15")
                row, = archive_documents(archive, merged)
            self.assertEqual((row.body, row.document_type), (full_text, "Federal ministerial decree"))

            write_catalog(replace(catalog, entries=(replace(verified, signed_date="", signed_source=""),)), snapshot)
            with self.assertRaisesRegex(ValueError, "invalid signed article summaries"):
                read_catalog(snapshot)

    def test_alternate_gazette_number_preserves_exact_lookup_and_one_topic_result(self):
        canonical, alternate = "1981111203", "1981111207"
        source = "https://www.ejustice.just.fgov.be/mopdf/1981/12/02_1.pdf#page=34"
        heading = "Reconnaissance de la bibliothèque de Tremelo"
        markdown = f"""---
url: https://www.ejustice.just.fgov.be/eli/arrete/1981/11/12/{canonical}/justel
number: {canonical}
date: 1981-11-12
title-fr: {heading}
---
"""
        canonical_entry = Entry(canonical, "1981-11-12", "Flanders ministerial order", "",
                                articles=("unique",), signed_date="1981-11-12", signed_source=source,
                                signed_article_summaries=(("unique", "Reconnaissance à temps partiel."),))
        alias_entry = Entry(alternate, canonical_entry.date, "Alternate Gazette identifier", "",
                            alternate_of=canonical)
        with tempfile.TemporaryDirectory() as work:
            archive, snapshot, index = (Path(work) / name for name in ("archive.tar.gz", "refli.json.gz", "search.sqlite"))
            archive.write_bytes(b"fixture")
            catalog = Catalog("2026-12-15", (), (canonical_entry, alias_entry))
            write_catalog(replace(catalog, entries=(replace(canonical_entry, signed_date="", signed_source="",
                                                           signed_article_summaries=()), alias_entry)), snapshot)
            with self.assertRaisesRegex(ValueError, "invalid alternate Gazette identifier"):
                read_catalog(snapshot)
            write_catalog(catalog, snapshot)
            rows = [(canonical, markdown), (alternate, markdown.replace(canonical, alternate))]
            with patch.object(iterata, "archive_markdown", return_value=rows):
                merged = iterata.merge_archive(read_catalog(snapshot), archive, "archive", "2026-12-15")
                primary, alias = archive_documents(archive, merged)
            self.assertEqual((alias.identifier, alias.numac, alias.url, alias.body), (alternate, canonical, source, ""))
            build_index(index, (primary, alias))
            with closing(sqlite3.connect(index)) as db:
                found, = search(db, alternate, kind="Legislation")
                self.assertEqual((found["identifier"], found["numac"], found["url"], found["excerpt"]),
                                 (alternate, canonical, source, primary.body))
                self.assertEqual([hit["identifier"] for hit in search(db, canonical)], [canonical])
                self.assertEqual([hit["identifier"] for hit in search(db, "bibliothèque de Tremelo")], [canonical])
                semantic = search(db, "library recognition in Tremelo", keyword=False,
                                  semantic=lambda *_: [2, 1], limit=1)
                self.assertEqual([hit["identifier"] for hit in semantic], [canonical])

    def test_signed_regional_order_keeps_verified_type_in_lean_and_search(self):
        identifier = "2022015360"
        text = """---
url: https://www.ejustice.just.fgov.be/cgi/article.pl?numac_search=2022015360
number: 2022015360
date: 2022-07-07
source: Région de Bruxelles-Capitale
title-fr: "Arrêté portant transfert dans la voirie régionale"
type: Arrêté
---

Le Gouvernement de la Région de Bruxelles-Capitale,

**Article 1er.** Texte
"""
        record = iterata.parse_markdown(identifier, text)
        self.assertEqual((record.kind, record.articles), ("Brussels government order", ("1",)))
        self.assertEqual(iterata.parse_markdown(identifier, text.replace(
            "source: Région de Bruxelles-Capitale", "source: Région wallonne")).kind,
            "Wallonia gazette publication")
        self.assertEqual(iterata.parse_markdown(identifier, text.replace(
            "Le Gouvernement de", "Le Ministre de")).kind, "Brussels gazette publication")
        self.assertEqual(iterata.parse_markdown(identifier, text.replace(
            "Arrêté portant", "Arrêté d’exécution conjoint portant")).kind, "Brussels gazette publication")
        self.assertEqual(iterata.parse_markdown(identifier, text.replace(
            "type: Arrêté", "type: Avis")).kind, "Brussels gazette publication")
        walloon = text.replace("Région de Bruxelles-Capitale", "Région wallonne").replace(
            "Le Gouvernement de la Région wallonne,", "Le Gouvernement wallon,")
        self.assertEqual(iterata.parse_markdown(identifier, walloon).kind, "Wallonia government order")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.tar.gz"
            path.write_bytes(b"fixture")
            previous = Catalog("2022-10-07", (), (Entry(identifier, record.date, "Brussels gazette publication",
                                                       record.authority, articles=record.articles),))
            with patch.object(iterata, "archive_markdown", return_value=[(identifier, text)]):
                catalog = iterata.merge_archive(previous, path, "archive", "2022-10-07")
                self.assertEqual(catalog.entries[0].kind, "Brussels government order")
                found, = archive_documents(path, catalog)
                self.assertEqual((found.kind, found.document_type), ("Legislation", "Brussels government order"))
