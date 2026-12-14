import unittest

from tools.sources import iterata


class Archive(unittest.TestCase):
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
