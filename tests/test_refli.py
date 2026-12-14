import unittest

from tools.records import ArtRelation, Document, Snapshot
from tools.sources import legalize, refli


class Coverage(unittest.TestCase):
    def test_only_verified_dossiers_resolve(self):
        cited = legalize.dossier_code("2024-01-05/03")
        other = legalize.dossier_code("2024-01-05/04")
        host = Document("justel", 2024000001, 2024000001, "loi", "", "2024-01-05",
                        True, False, True, ())
        rels = (ArtRelation(1, host.sid, 0, 1, "AR", cited, 0, 0, "1"),
                ArtRelation(2, host.sid, 0, 1, "AR", other, 0, 0, "1"))
        base = Snapshot("justel", "2024-01-06", (host.sid, cited, other), (host,), (), rels, 2)
        entries = (
            refli.Entry("2024000001", "2024-01-05", "Royal decree", "", "2024-01-05/04"),
            refli.Entry("2024000002", "2024-01-05", "Royal decree", "", "2024-01-05/03", ("1",)),
            refli.Entry("2024000003", "2024-01-05", "Royal decree", ""),
        )
        result = refli.attach_evidence(base, entries)
        self.assertEqual(result.documents[0], host)
        self.assertEqual([r.rid for r in result.art_rels], [1, 2])
        self.assertEqual([(r.target, r.art) for r in result.art_rels], [(2024000002, 1), (other, 0)])
        self.assertEqual(result.index, (host.sid, 2024000002, other))
        self.assertEqual(result.not_fetched, 1)

    def test_index_and_detail_require_consistent_identifiers(self):
        index = """<link rel="canonical" href="https://refli.be/fr/lex/order/2024">
<div class="mb-entry"><div class="mb-grow"><p>5 JANVIER 2024. - Arrêté du Gouvernement wallon</p>
<small>Publié le 23-01-2024 SERVICE PUBLIC DE WALLONIE</small>
<a href="/fr/lex/2024000042">Voir</a>
<a href="https://www.ejustice.just.fgov.be/eli/arrete/2024/01/05/2024000042/justel">Justel</a>"""
        entry, = refli.parse_index(index, "order", 2024)
        self.assertEqual((entry.sid, entry.kind, entry.dossier), (2024000042, "Wallonia government order", ""))
        detail = """<dl><dt>Numéro</dt><dd>2024000042</dd><dt>Dossier numéro</dt><dd>2024-01-05/03</dd>
<dt>Texte</dt><dd>Consolidé, d'après la page Justel</dd></dl>
<p id="art-1"><span class="article">Article 1er.</span>Texte</p>
<p id="art-2"><span class="article">Art. 2.</span>(Abrogé)</p>"""
        enriched = refli.read_evidence(entry, detail)
        self.assertEqual((enriched.dossier, enriched.articles), ("2024-01-05/03", ("1",)))
        with self.assertRaisesRegex(ValueError, "does not confirm"):
            refli.read_evidence(entry, detail.replace("2024000042", "2024000043"))
        self.assertFalse(refli.read_evidence(entry, detail.replace("Consolidé,", "Original,")).articles)

    def test_shared_dossier_uses_cited_kind(self):
        cited = legalize.dossier_code("2024-01-05/03")
        rel = ArtRelation(1, 2024000001, 0, 1, "L", cited, 0, 0, "1")
        base = Snapshot("justel", "2024-01-06", (cited,), (), (), (rel,), 1)
        entries = (
            refli.Entry("2024000002", "2024-01-05", "Royal decree", "", "2024-01-05/03", ("1",)),
            refli.Entry("2024000003", "2024-01-05", "Law", "", "2024-01-05/03", ("1",)),
        )
        self.assertEqual(refli.attach_evidence(base, entries).art_rels[0].target, 2024000003)

    def test_reviewed_correction_uses_exact_citation_kind(self):
        cited = legalize.dossier_code("2024-01-05/03")
        original = Document("justel", 2024000042, 2024000042, "loi", "", "2024-01-06",
                            True, False, True, ())
        rels = (ArtRelation(1, original.sid, 0, 1, "L", cited, 0, 0, "1"),
                ArtRelation(2, original.sid, 0, 2, "AR", cited, 0, 0, "1"))
        base = Snapshot("justel", "2024-01-06", (original.sid, cited), (original,), (), rels, 2)
        corrected = refli.attach_evidence(base, (), {(cited, "L"): original.sid})
        self.assertEqual([r.target for r in corrected.art_rels], [original.sid, cited])
        self.assertEqual(corrected.documents, (original,))

    def test_browser_verified_record_must_link_the_cited_dossier(self):
        import json
        from pathlib import Path
        import tempfile

        row = {
            "dossier": "2006-10-23/38", "kind": "CN", "identifier": "2007A00177",
            "justel_record": {"type": "Cooperation agreement", "articles": ["1", "2"]},
            "evidence": ["https://www.ejustice.just.fgov.be/cgi_loi/article.pl?language=fr&lg_txt=f&cn_search=2006102338"],
            "reason": "The published dossier, number and article headings were checked together.",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "corrections.json"
            path.write_text(json.dumps([row]))
            corrections, documents = refli.read_corrections(path)
            self.assertEqual(len(documents), 1)
            doc = documents[0]
            self.assertEqual(doc.articles, ("1", "2"))
            self.assertEqual(corrections[(legalize.dossier_code(row["dossier"]), "CN")], doc.sid)
            row["evidence"][0] = row["evidence"][0].replace("2006102338", "2006102339")
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "official dossier"):
                refli.read_corrections(path)

            row["justel_record"]["dossier"] = "2006-10-23/39"
            path.write_text(json.dumps([row]))
            corrections, documents = refli.read_corrections(path)
            self.assertEqual(documents[0].articles, ("1", "2"))
            original = (legalize.dossier_code("2006-10-23/38"), "CN")
            verified = (legalize.dossier_code("2006-10-23/39"), "CN")
            self.assertEqual(corrections, {original: documents[0].sid})
            self.assertNotIn(verified, corrections)
