import unittest
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from tools.sources import wallex


class Catalog(unittest.TestCase):
    def test_splits_capped_windows_and_refuses_a_capped_day(self):
        first, last = date(2026, 12, 1), date(2026, 12, 2)
        calls = []

        def item(day, serial):
            timestamp = datetime.combine(day, time.min, tzinfo=ZoneInfo("Europe/Brussels")).timestamp()
            return {"actId": str(UUID(int=serial)), "promulgationDate": int(timestamp * 1000),
                    "path": f"/sites/wallex/contents/acts/1/{serial}/1"}

        def capped_day(start, end):
            return {"acts": {"totalCount": 100, "results": [item(start, i) for i in range(1, 101)]}}

        def page(start, end):
            calls.append((start, end))
            if start != end:
                return capped_day(start, end)
            return {"acts": {"totalCount": 1, "results": [item(start, start.day)]}}

        records = wallex.enumerate_orders(page, first, last)
        self.assertEqual(calls, [(first, last), (first, first), (last, last)])
        self.assertEqual([row.day for row in records], [first, last])

        with self.assertRaisesRegex(ValueError, "capped"):
            wallex.enumerate_orders(capped_day, first, first)

    def test_matches_the_promulgation_date_and_keeps_legacy_orders(self):
        act = wallex.Act(str(UUID(int=1)), date(2026, 12, 3), "/sites/wallex/contents/acts/143/143610/1")
        template = '<div class="legal-text-status"><a href="{}">Arrêté &amp; annexe</a></div>'
        eli = "/eli/arrete/2026/12/03/2026009166/2026/11/29"
        self.assertEqual(wallex.listing_identity(act, template.format(eli)),
                         ("2026009166", "Arrêté & annexe", wallex.BASE + eli))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(eli.replace("/12/03/", "/12/04/")))
        legacy = "/contents/acts/143/143610/2.html"
        self.assertEqual(wallex.listing_identity(act, template.format(legacy)),
                         ("", "Arrêté & annexe", wallex.BASE + legacy))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            wallex.listing_identity(act, template.format(legacy.replace("143610", "143611")))
