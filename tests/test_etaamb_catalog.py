import unittest
from dataclasses import replace

from tools.sources import etaamb_catalog


DAY = "2024-03-01"
URL = "https://etaamb.openjustice.be/fr/pub/2024/03/01.html"


def listing(number="2024001232", published="01/03/2024", card_number=None):
    card_number = card_number or number
    return f'''
    <a href="{URL}" class="selected_lang">fr</a>
    <ul class="quickmenu"><li><a href="#arreteroyal">arrêté royal (1)</a></li></ul>
    <div id="day_table">
    <a href="https://etaamb.openjustice.be/fr/arrete-royal_n{number}.html" class="doclink day_list">
      <span class="doclink day_list table" id="d_{card_number}">
        <span class="cell type firstcol">arrêté royal</span>
        <span class="cell date firstcol">31/01/2024</span>
        <span class="cell date firstcol">{published}</span>
        <span class="cell numac firstcol">{card_number}</span>
        <span class="source">service public federal economie</span>
        <span class="cell maintitle">Arrêté royal portant modification de l'article 1<sup>er</sup></span>
      </span>
    </a></div>
    '''


class PublicCatalog(unittest.TestCase):
    def test_day_requires_the_printed_number_publication_date_and_count(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        self.assertEqual((publication.numac, publication.date, publication.published, publication.language),
                         ("2024001232", "2024-01-31", DAY, "fr"))
        self.assertEqual(publication.title, "Arrêté royal portant modification de l'article 1er")
        for bad in (listing(published="02/03/2024"), listing(card_number="2024001233"),
                    listing().replace("arrêté royal (1)", "arrêté royal (2)")):
            with self.assertRaises(ValueError):
                list(etaamb_catalog.day_publications(bad, DAY, "fr"))

    def test_supplements_keep_unknown_dates_and_hold_back_conflicting_dates(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        notice = replace(publication, numac="2024001233", date="", title="Personnel")
        future = replace(publication, numac="2024001234", date="2024-05-01")
        matched = replace(publication, numac="2024001235")
        conflict = replace(publication, numac="2024001236")
        compared = list(etaamb_catalog.compare_publications(
            [publication, notice, future, matched, conflict],
            {matched.numac: {"2024-01-31"}, conflict.numac: {"2024-01-30"}},
        ))
        self.assertEqual([row.status for row in compared],
                         ["new-order", "new-undated", "date-conflict", "present", "date-conflict"])
        self.assertEqual(compared[1].publication.date, "")

    def test_decrees_resolve_only_for_the_german_speaking_scope(self):
        publication, = etaamb_catalog.day_publications(listing(), DAY, "fr")
        decree = replace(publication, kind="décret", authority="ministere de la communaute germanophone")
        results = [(row.category, row.status) for row in etaamb_catalog.compare_publications([decree], {})]
        self.assertEqual(results, [("German-speaking Community decree", "new-order")])
        other = replace(decree, authority="ministere de la communaute francaise")
        self.assertEqual(list(etaamb_catalog.compare_publications([other], {})), [])
