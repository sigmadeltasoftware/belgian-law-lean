"""The Gallilex adapter. No test calls the network."""
import unittest
from pathlib import Path

from tools.sources import gallilex

B = gallilex.BASE


class FakeText:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get_text(self, url):
        self.asked.append(url)
        return self.pages[url]


def index_xml(n):
    return ('<?xml version="1.0"?><sitemapindex>' +
            "".join(f"<sitemap><loc>{B}/sitemap.xml?page={i}</loc></sitemap>" for i in range(1, n + 1)) +
            "</sitemapindex>")


def page_xml(*paths):
    return "<urlset>" + "".join(f"<url><loc>{B}/{p}</loc></url>" for p in paths) + "</urlset>"


class Sitemap(unittest.TestCase):
    def test_ids_by_kind_from_all_pages(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(2),
                      f"{B}/sitemap.xml?page=1": page_xml("", "textes-normatifs/22251", "circulaires/7", "contact"),
                      f"{B}/sitemap.xml?page=2": page_xml("textes-normatifs/8", "actes-de-delegation/38930")})
        self.assertEqual(gallilex.sitemap_ids(f), {"textes-normatifs": [8, 22251], "circulaires": [7],
                                                   "actes-de-delegation": [38930]})

    def test_empty_sitemap_raises(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(1), f"{B}/sitemap.xml?page=1": page_xml("contact")})
        with self.assertRaises(gallilex.GallilexError):
            gallilex.sitemap_ids(f)

    def test_one_id_under_two_kinds_raises(self):
        f = FakeText({f"{B}/sitemap.xml": index_xml(1),
                      f"{B}/sitemap.xml?page=1": page_xml("textes-normatifs/5", "circulaires/5")})
        with self.assertRaises(gallilex.GallilexError):
            gallilex.sitemap_ids(f)

    def test_act_url(self):
        self.assertEqual(gallilex.act_url(22251), f"{B}/textes-normatifs/22251")
