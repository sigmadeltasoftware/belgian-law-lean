"""Freeze article headings for unresolved Justel citations from local source copies."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from tools.fetch import Fetcher, cache_path
from tools.sources import codex, gallilex, legalize, refli
from tools.sources.wallex_legacy import FRENCH_MONTHS

WALLEX = {
    "1988021111": "https://wallex.wallonie.be/contents/acts/6/6749/1.html?doc=3125",
    "1992025226": "https://wallex.wallonie.be/contents/acts/8/8317/1.html?doc=428",
    "2009203647": "https://wallex.wallonie.be/eli/arrete/2009/05/27/2009203647/2009/07/01",
}

# The decree has one operative article. Articles 32.2–32.19 are quoted
# insertions into the 1978 law. The Justel notes cite the sole article as 1.
REVIEWED_LOCATORS = [
    # These pension article headings differ from the notes only in the case
    # of their suffixes. The consolidated text marks six of them as repealed.
    {"identifier": "1967102410", "url": "https://refli.be/fr/lex/1967102410#art-4bis",
     "sha256": "fc7f84b71e8d37c24ad7eb4d9071674961fb0fcec46e6d05a43084141d63afac",
     "articles": ["29bis"], "historical_articles": ["4bis", "5bis", "7ter", "11bis", "11ter", "18bis"],
     "aliases": {label.upper(): label for label in ("29bis", "4bis", "5bis", "7ter", "11bis", "11ter", "18bis")}},
    {"identifier": "1984021233", "url": "https://refli.be/fr/lex/1984021233#art-10bis",
     "sha256": "f2b866008931e96c3b26d133cb13d644ac4a3359b8874a129670c528fcbe482b",
     "articles": ["10BIS"], "aliases": {"10bis": "10BIS"}},
    # These notes cite the amended article's number. The signed texts identify
    # the provision making the change and match the wording in the cited host.
    {"identifier": "1988025339", "url": "https://www.ejustice.just.fgov.be/mopdf/1988/12/13_1.pdf#page=8",
     "sha256": "889ce522a97f80be035f6d2c3def00839f2a727280ee618c3d4a0757aff37d8b",
     "articles": ["13"], "aliases": {"20": "13"}},
    {"identifier": "1993031401", "url": "https://www.ejustice.just.fgov.be/mopdf/1993/11/26_1.pdf#page=12",
     "sha256": "d1474de88f9fefe66bd7bd2d936342a16da6421aebeb6e1f29d47465061e13a0",
     "articles": ["23"], "aliases": {"150": "23"}},
    {"identifier": "1992027347", "url": "https://www.ejustice.just.fgov.be/mopdf/1992/08/28_1.pdf#page=30",
     "sha256": "9db62e3d6f99f23abc1f795b3fb09ebbc5e3f299fac66754c4eac9caa7106fb8",
     "articles": ["unique"], "aliases": {"1": "unique"}},
    # Later laws inserted these provisions into the 1983 youth-employment decree.
    {"identifier": "1983021210", "url": "https://www.dekamer.be/digidoc/DPS/K2342/K23420709/K23420709.pdf#page=11",
     "sha256": "add820072a8653d4a410b0b2629c46a2129eaeea5ff832ada5004f74ce13a79f",
     "articles": ["10bis"]},
    {"identifier": "1983021210", "url": "https://www.dekamer.be/FLWB/PDF/digidoc/DPS/K2048/K20482839/K20482839.pdf#page=18",
     "sha256": "21d2b2d27abb7f85c8214d6f471572b391192c8f78940867a6c4457cf4536625",
     "articles": ["14bis"]},
    # Parliamentary text transmitted by the Senate. Both stamp-duty provisions
    # match the changes attributed to those articles in the consolidated Code.
    {"identifier": "1988004396", "url": "https://www.dekamer.be/digidoc/DPS/K2046/K20463622/K20463622.pdf#page=22",
     "sha256": "e5bf4825089727f2694ab610b4fed8c043bcaee4d98b408f1428843b352f984b", "articles": ["42", "43"]},
    # The decree added the entire urban revitalisation title in a sole article.
    {"identifier": "1991027063", "url": "https://wallex.wallonie.be/contents/acts/11/11032/1.html?doc=1543",
     "sha256": "be2edbe4b334131cf18bba42a998574a1be1a589709df5cf22982bc4fb0a8ff4", "articles": ["unique"], "aliases": {"1": "unique"}},
    # The transmitted animal welfare amendment has a sole article.
    {"identifier": "1993016108", "url": "https://www.dekamer.be/FLWB/PDF/48/0879/48K0879001.pdf#page=1",
     "sha256": "bf0e7019f215fff577035849054a5b20fd567a5b9ba337c84b0d612ab0fd6257", "articles": ["unique"], "aliases": {"1": "unique"}},
    # Each NUMAC is the Gazette excerpt of the matching judgment. The heading
    # "Par ces motifs" identifies the disposition when Justel uses its M placeholder.
    {"identifier": "2021205921", "url": "https://fr.const-court.be/public/f/2021/2021-177f.pdf#page=116",
     "sha256": "870016076d08773f4269792fa262a70ac065d802b73373bece86ba980fb6e638",
     "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
    {"identifier": "2021206151", "url": "https://fr.const-court.be/public/f/2021/2021-187f.pdf#page=28",
     "sha256": "5cc9c45e630b56c33ad6c7568b42f5d8f7dff5830f382034b6e1e5833196abcd",
     "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
    {"identifier": "2023201155", "url": "https://fr.const-court.be/public/f/2023/2023-026f.pdf#page=143",
     "sha256": "42aea930fd4cfcc6aecd39b9d19e09a98288c717ebb352a788395dc68e393a5b",
     "dispositions": ["dispositif", "1.a"], "aliases": {"M": "dispositif"}},
    # Every cited change is in the annulled Brussels ordinance. The first
    # unnumbered operative clause starts with "annule".
    {"identifier": "2025001125", "url": "https://fr.const-court.be/public/f/2025/2025-003f.pdf#page=36",
     "sha256": "c76692be7d0b079b87b64dd2be62416789675b05cbd5ab6ba577383501ea7d28",
     "dispositions": ["annule"], "aliases": {"1": "annule"}},
    {"identifier": "2025001607", "url": "https://fr.const-court.be/public/f/2025/2025-008f.pdf#page=27",
     "sha256": "9e2209e3e2d63d6f95aa49026766b82e224a1469baf669244873a51daf748bfc",
     "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
    {"identifier": "2025002691", "url": "https://fr.const-court.be/public/f/2025/2025-045f.pdf#page=17",
     "sha256": "4269974ed6db37703da5aec8f64b8bfc7682f9b620bf77e4b712f8b225551ea0",
     "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
    {"identifier": "2025003604", "url": "https://fr.const-court.be/public/f/2025/2025-066f.pdf#page=13",
     "sha256": "5ddc0defa617cad9828d6f4e76da839f2ed692780e89a4bcc5435df7c1ceb18c",
     "dispositions": ["dispositif"], "aliases": {"M": "dispositif"}},
]

# These notices give adjusted amounts without numbered articles. The original
# Justel M reference identifies the passage that publishes those amounts.
LABOUR_INDEXATION_NOTICES = {
    "2001013006": "c5718f11d6697072789bad3f60ca817798569abd7f2ae20d434b69b3e2cffff4",
    "2004012347": "2a125f617bec7600182b55dab9379433f266cea9ae44268c2aa38938a761770f",
    "2005203228": "2a934e7d5e9e17dcaf38173f87d82ef93b6af74e22eb574adc1091f38bced639",
    "2007012754": "b11c93f3817b734ba99f5398d791be7c772b2d992d67c0f60ed6abae18f1a723",
    "2008013532": "531a1e07641c17bc3bd8621b89873b105ae0a31ff0bc5b5337066d7a7f2e8d90",
    "2009204769": "6783782f65866315dbba21358a4fe1dbc543b0017f9bae872a85c9776b7cbe72",
    "2010205757": "53aa044b503dcade42791baea9485b016d721dddfb2d46dc6361b830467b12e5",
    "2011205551": "4781ec0ba2bbbfb6e7c6636f02038b89d0365cf1cf065acaa49f73abc7597641",
    "2012205818": "f7fbe3662672c1049c02e8c366c51c472b86c05fe079384bd6f02c510e926177",
}
REVIEWED_LOCATORS.extend(
    {"identifier": identifier, "url": f"https://etaamb.openjustice.be/fr/loi_n{identifier}.html#document_text",
     "sha256": digest, "notices": ["adaptation"], "aliases": {"M": "adaptation"}}
    for identifier, digest in LABOUR_INDEXATION_NOTICES.items()
)
REVIEWED_LOCATORS.append({
    "identifier": "2021020019", "url": "https://refli.be/fr/lex/2021020019",
    "sha256": "7146affcd53a5f002817d67322f40a7a583ed549e860689275d4e3f3b5d8d456",
    "notices": ["indexation"], "aliases": {"M": "indexation"},
})

REVIEWED_PUBLICATIONS = {
    # Decree no. 63 amends the Code of Taxes Assimilated to Stamp Duties.
    "1939112802": ("https://www.ejustice.just.fgov.be/mopdf/1939/12/01_1.pdf#page=10",
                   "a5795e5c891c68b66de29c27a66d4a55338e08003f500f96b15e3f3effeb692a", ("9", "10", "11")),
    # The cited amendments to the same Code appear on printed pages 8432–8435.
    "1947081302": ("https://www.ejustice.just.fgov.be/mopdf/1947/09/17_1.pdf#page=18",
                   "bca68a49b9f826415f8de56b8dd82e8fe9b1415599414ec21df7d50daf2ea4d7", ("50", "56", "60")),
    # The contemporaneous Revue générale reprints the decree of 25 November
    # 1947, including the text of Article 6 that added Title XVI to the Code.
    "1947112501": ("https://bib.kuleuven.be/rbib/collectie/archieven/rgen/1948.pdf#page=161",
                   "343af9f705a506e72abce25fa3c31051dd803dbaaf2648aa67b760d4d417979c", ("2", "5", "6")),
    # Original VAT Code, printed page 7069, under the repeal provisions.
    "1969070305": ("https://www.ejustice.just.fgov.be/mopdf/1969/07/17_1.pdf#page=25",
                   "f0299af855e2c33d6190511132abed9d7a0b431198ea81fd1ff1062fcf7fa70f", ("94",)),
    # The higher-education organization law starts at printed page 3037.
    "1977021802": ("https://www.ejustice.just.fgov.be/mopdf/1977/03/12_1.pdf#page=7",
                   "70db155c9addaebd3cea4342056488bbc38b4cf23623ae02d4dea35aea088540",
                   ("10", "11", "12", "13")),
    # Luxembourg published the Belgian customs decree verbatim in Mémorial
    # A no. 81. Its Article 1 begins below the separate publishing order.
    "1982001299": ("https://data.legilux.public.lu/file/eli-etat-leg-memorial-1982-81-fr-pdf.pdf#page=6",
                   "549df708a25cbc78d867d93e83b7043146683c06d2b5dbc053509ee0baa86b9a", ("1",)),
    # Wallex attributes these changes to the 19 July 1983 public-service
    # union law in its historical version of the 1974 parent act.
    "1983021112": ("https://wallex.wallonie.be/files/pdfs/15/1218_Loi_organisant_les_relations_entre_"
                   "les_autorit%C3%A9s_publiques_et_les_syndicats_des_agents_relevant_de_ces_"
                   "autorit%C3%A9s_01-12-1984-01-07-2004.pdf#page=3",
                   "b5e5647567e660626af9497f99f25d18405309f433f4bcceabd6d316f569c711",
                   tuple("1 2 4 6 7 9 10 11 12 13".split())),
    # The Gallilex consolidation identifies decree no. 230 and its publication date.
    "1983021210": ("https://gallilex.cfwb.be/document/pdf/10843_000.pdf#page=1",
                   "1cf11a73f6f6ce117f1e002d5b38e4a93c03e3e071b486cefba577516054c9cb", ("4", "6", "26")),
    # The operative text of public welfare decree no. 244 follows the report and opinion.
    "1984021014": ("https://www.ejustice.just.fgov.be/mopdf/1984/01/25_1.pdf#page=15",
                   "52c13e2b22ee9234cee34b593cb50d75612789f0cdf3e134d2d235686276a5fd",
                   tuple("3 6 7 8 9 10 11 12 13 14 15 16 17 19".split())),
    # Operative provisions of decrees nos. 264 and 252 in the same issue.
    "1984021016": ("https://www.ejustice.just.fgov.be/mopdf/1984/01/25_1.pdf#page=52",
                   "52c13e2b22ee9234cee34b593cb50d75612789f0cdf3e134d2d235686276a5fd", ("1",)),
    "1984021017": ("https://www.ejustice.just.fgov.be/mopdf/1984/01/25_1.pdf#page=40",
                   "52c13e2b22ee9234cee34b593cb50d75612789f0cdf3e134d2d235686276a5fd", ("7",)),
    # The UCL annex annotates the consolidated Labour Contracts Act with
    # the date and article number of the July 1985 amendments.
    "1985012689": ("https://bib.kuleuven.be/rbib/collectie/archieven/boeken/ucl-contrattravailloi-1989.pdf#page=352",
                   "85b66aea02810f62b259a2474893f3d245b20bc9d589f0112f4573a104c67ff6",
                   tuple("1 2 4 8 11 12 15 16 19 20".split())),
    # The 1986 fiscal law starts at printed page 11408 and ends at the Motril signature.
    "1986003953": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/20_1.pdf#page=2",
                   "6f2ea9a18041fd2ffd8c093dfeb76183e80b718a2de27a39594f81f7d9254f17",
                   tuple("75 77 78 79 80 82 98 99 100 101 102 103 104 113 115 117".split())),
    # Separate economic-organization law at printed page 11427.
    "1986012512": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/20_1.pdf#page=21",
                   "6f2ea9a18041fd2ffd8c093dfeb76183e80b718a2de27a39594f81f7d9254f17", ("1",)),
    # Separate decrees in the 21 August issue. The links go to the operative texts.
    "1986021108": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=72",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320", ("1",)),
    "1986021112": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=64",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320",
                   ("1", "2", "3", "4", "5", "7")),
    "1986021114": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=80",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320",
                   ("2", "3", "4", "5", "6", "7")),
    "1986021121": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=59",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320", ("2", "3", "4")),
    "1986021123": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=32",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320",
                   ("1", "2", "5", "6", "7", "8", "14")),
    "1986021126": ("https://www.ejustice.just.fgov.be/mopdf/1986/08/21_1.pdf#page=54",
                   "eef96ee69c408d63c4a2013b5f1e1e0f0cd7a783236e0e5b11faf59d5f660320", ("4",)),
    # The UCL annex independently attributes these changes to decree no. 465.
    "1986021173": ("https://bib.kuleuven.be/rbib/collectie/archieven/boeken/ucl-contrattravailloi-1989.pdf#page=362",
                   "85b66aea02810f62b259a2474893f3d245b20bc9d589f0112f4573a104c67ff6",
                   ("1", "3", "4", "6")),
    # Judgment 71/1988 identifies decree no. 472 and reviews each provision
    # separately in sections 2.B.5.1–2.B.5.9.
    "1986021188": ("https://fr.const-court.be/public/f/1988/1988-071f.pdf#page=7",
                   "d0c2e175f252f9e95b02433ab669b1b0a3d986da90de0837386d5e7467fda0ab",
                   tuple(map(str, range(1, 10)))),
    # The Flemish Parliament's adopted text inserts Articles 47bis–47sexies
    # of the waste decree in its own Article 3.
    "1986029699": ("https://docs.vlaamsparlement.be/files/pfile?id=1030598#page=3",
                   "9fb8f25f7406bcfc0f2bc3d14d9d0da4640337fb7d7377eb307102884e67eadb", ("3",)),
    # Reprint of the one-person company law, printed pages 334–338.
    "1987009838": ("https://bib.kuleuven.be/rbib/collectie/archieven/rgen/1987-10.pdf#page=8",
                   "18f417c22032a834e19b4e83452683932fe6f91371f1b73020fbe24fc9e6ffa9",
                   tuple("3 4 5 6 7 8 9 11 12 13 14".split())),
    # The operative text of decree no. 516 follows the report and advisory opinion.
    "1987021057": ("https://www.ejustice.just.fgov.be/mopdf/1987/04/16_1.pdf#page=7",
                   "e1c108a2dfd5d1a9d43694845a78b48c44f9dcccf90b9eebce253d9899ce8098", ("1",)),
    # The transport decrees' operative texts follow separate reports to the King.
    "1987021075": ("https://www.ejustice.just.fgov.be/mopdf/1987/04/16_1.pdf#page=38",
                   "e1c108a2dfd5d1a9d43694845a78b48c44f9dcccf90b9eebce253d9899ce8098",
                   tuple(map(str, range(1, 14)))),
    "1987021076": ("https://www.ejustice.just.fgov.be/mopdf/1987/04/16_1.pdf#page=31",
                   "e1c108a2dfd5d1a9d43694845a78b48c44f9dcccf90b9eebce253d9899ce8098",
                   tuple(map(str, range(1, 14)))),
    # The business-licensing amendment starts at printed page 4243 and its
    # Articles 1–7 precede the signatures on printed page 4245.
    "1987018026": ("https://www.ejustice.just.fgov.be/mopdf/1987/03/20_1.pdf#page=3",
                   "6c36de6f5541620f435ff384b4b45c53397eebe579feef1fe5cdadadc865325d",
                   tuple(map(str, range(1, 8)))),
    # The apprenticeship amendment starts at printed page 12701.
    "1987012577": ("https://www.ejustice.just.fgov.be/mopdf/1987/08/28_1.pdf#page=3",
                   "ced6572c03c5caa42b7bf4a9f5c4d696036d43600881f73bd9652dd75e8358e7",
                   tuple("2 4 5 6 8 11 16 17 18 19 20".split())),
    # The finance minister's published answer identifies Article 35 of
    # the 7 December 1988 tax reform as the repeal of Code Article 71 §1(2).
    "1988004396": ("https://www.lachambre.be/qrva/pdf/47/47-1989-90-117.pdf#page=33",
                   "8de57cdb231754633d468d4be35cb3eaeed06e54f6d65454cf6652f01c20ae52", ("35",)),
    # The farm-tenancy law starts at printed page 16847. The French and
    # Dutch columns confirm the cited headings through Article 44.
    "1988016201": ("https://www.ejustice.just.fgov.be/mopdf/1988/12/06_1.pdf#page=3",
                   "85718c414e1d8ac0f38b89bcebcf82de76e107533d27f9bc5034186a23a64054",
                   tuple(str(i) for i in range(1, 45))),
    # The municipal and electoral law starts at printed page 11374.
    # Its own headings were checked in both language columns.
    "1988021112": ("https://www.ejustice.just.fgov.be/mopdf/1988/08/13_1.pdf#page=10",
                   "95485b54a49884944edb767148957e43ebaa1ac391b0a78bb0e242605dff31fa",
                   tuple("1 11 12 13 14 15 16 17 18 19 20 22".split())),
    # The minimum-income decree at printed page 17146 ends with Article 14.
    "1988025339": ("https://www.ejustice.just.fgov.be/mopdf/1988/12/13_1.pdf#page=6",
                   "889ce522a97f80be035f6d2c3def00839f2a727280ee618c3d4a0757aff37d8b",
                   tuple("1 2 3 4 6 7 8 9 11 13".split())),
    # The German-speaking Community services decree starts at printed page 7365.
    "1988029401": ("https://www.ejustice.just.fgov.be/mopdf/1988/05/21_1.pdf#page=9",
                   "bb2c3c8625e1101f30e1ba14a06bb8e05faf71a208f015b21e57dfb4cdc4dd1e",
                   (*map(str, range(1, 16)), "19", "22")),
    # Wallex's 2000 version of the municipal law names all four cited
    # articles of the 30 May 1989 decree in its amendment annotations.
    "1989000276": ("https://wallex.wallonie.be/files/pdfs/17/2069_Nouvelle_loi_communale%2C_codifi%C3%A9e_"
                   "par_l%27arr%C3%AAt%C3%A9_royal_du_24_juin_1988%2C_ratifi%C3%A9_par_la_loi_du_"
                   "26_mai_1989_01-01-2000-07-04-2000.pdf#page=4",
                   "5885c59095bcaad6635b15106d6ce7b97e43a837e4f83d5a2d494898382bdd11", ("1", "6", "11", "12")),
    # The municipal-law ratification starts at printed page 9305.
    "1989000310": ("https://www.ejustice.just.fgov.be/mopdf/1989/05/30_1.pdf#page=3",
                   "97a4bc71af5723ac9932a7d59431f0a86120635d84faa9ac3201ae33508ff9dd", ("1", "2", "4")),
    # The annotated Wallex version of the 1974 public-service union law
    # also names the cited provisions of the 6 July 1989 amendment.
    "1989000462": ("https://wallex.wallonie.be/files/pdfs/15/1218_Loi_organisant_les_relations_entre_"
                   "les_autorit%C3%A9s_publiques_et_les_syndicats_des_agents_relevant_de_ces_"
                   "autorit%C3%A9s_01-12-1984-01-07-2004.pdf#page=3",
                   "b5e5647567e660626af9497f99f25d18405309f433f4bcceabd6d316f569c711",
                   tuple("1 2 5 6 7 8 9 10".split())),
    # The company and securities law starts at printed page 10401.
    "1989003566": ("https://www.ejustice.just.fgov.be/mopdf/1989/06/09_1.pdf#page=3",
                   "f1826d9f0c62276177acd3aa8430bb13e0d15fbbc48995f2f36ca2d986f4df7f",
                   tuple(map(str, range(19, 26)))),
    # The fiscal provisions law starts at printed page 21141. The two
    # columns contain the following cited headings.
    "1989004221": ("https://www.ejustice.just.fgov.be/mopdf/1989/12/29_1.pdf#page=3",
                   "0325e1541e58076fddbfdc4072cce50c630058bcfaf0085071ea5311ca01f7bc",
                   tuple("70 72 73 75 76 77 78 82 83 84 85 86 91 92 93 94 95 96 99 100 101 102 103 104 "
                         "106 109 228 231 232 233 234 235 236 237 238 240 303 311".split())),
    # The Gazette's German coordination names the amending articles and dates.
    "1985012687": ("https://etaamb.openjustice.be/fr/loi-du-03-juillet-1978_n2008000527.html#document_text",
                   "24208be1be5d3baf3ef2028db028496990de7b5104aa1e0a66259eaa56a72ed0",
                   ("1", "2", "3", "4", "6", "7")),
    "1987009857": ("https://etaamb.openjustice.be/fr/code-judiciaire-du-10-octobre-1967_n1998000388.html#document_text",
                   "6a13af99b425c846b1431eadacef93117dc5f3f9d645cfeeb50b6bfae2cead50",
                   ("1", "2", "3", "4")),
    # The consumer protection amendment starts at printed page 17998.
    "1989022228": ("https://www.ejustice.just.fgov.be/mopdf/1989/10/26_1.pdf#page=4",
                   "440d39f490c3bb6750dcea91ebf82ad9dff8dd12a17c68083441b147c3c6e46d",
                   tuple("1 2 3 4 5 6 8 9 10 13 14 15 16 17 18".split())),
    # The public welfare amendment starts at printed page 20 and ends before its implementing order.
    "1989025373": ("https://www.ejustice.just.fgov.be/mopdf/1989/01/04_1.pdf#page=4",
                   "9511111b6863ef4032b503fb3dc4ffee05a47bf0309cb70c6d0d765918e48a09",
                   tuple(map(str, range(1, 10)))),
    # Article 40 of the Walloon local-government oversight decree, printed page 15490.
    "1989027942": ("https://www.ejustice.just.fgov.be/mopdf/1989/09/08_1.pdf#page=40",
                   "462eade62931ee8b66751e425d77d247434ba05cd551c453750053a299149444", ("40",)),
    # Election of the German-speaking Community Council, printed pages 14328–14355.
    "1990000342": ("https://www.ejustice.just.fgov.be/mopdf/1990/07/20_1.pdf#page=28",
                   "94345ffdb6a821e2fe44a63faa1443ab9a2e9173a6ff09074a63a298be2fd895", ("51", "52")),
    # Adopted text of the decree on the Flemish Social and Economic Council.
    "1990029750": ("https://docs.vlaamsparlement.be/files/pfile?id=1030134#page=1",
                   "01dd81e7a8caf1a3dcaaaf20956a44cee9938300d6488324c7c9d1a5151fc320",
                   tuple(map(str, range(3, 13)))),
    # Gallilex prints the entire amendment in its original numbering.
    "1990027467": ("https://gallilex.cfwb.be/sites/default/files/imports/20267_000.pdf#page=1",
                   "c4770209762078c6938126e3b6a8a9913a96b8cd7f59d8db466027cc701fb567",
                   tuple(map(str, range(1, 12)))),
    # The parliamentary text has the same four article numbers as the
    # enacted confiscation and receiving amendments in the Criminal Code.
    "1990009974": ("https://www.dekamer.be/digidoc/DPS/K2049/K20493547/K20493547.pdf#page=10",
                   "8dd2c2521117d90a18c4857d0ab3ddd35c52824245440b2a176fd680dc004596", ("1", "2", "3", "4")),
    # The road-traffic law runs from printed page 21184 to its signature
    # in the 8 November 1990 issue.
    "1990014221": ("https://www.ejustice.just.fgov.be/mopdf/1990/11/08_1.pdf#page=4",
                   "3b19ddc9ba5a138eafee3c8dacce61db8f6024bd99e635be1bf58e562c1062c9",
                   tuple("1 2 3 4 5 6 7 8 9 10 11 12 13 14 16 17 18 22 23 24 25 26 27 28 29 30 31 32 "
                         "34 35 36 37 38".split())),
    # The law on municipal discipline starts at printed page 12541. Its own
    # Articles 2 and 3 follow the provisions inserted into the municipal law.
    "1991000237": ("https://www.ejustice.just.fgov.be/mopdf/1991/06/06_1.pdf#page=5",
                   "1419613c67bd7b3d397ccf43356fc17f38d6a5171daf1103b38e05579da41ae5", ("2", "3")),
    # The signed opinion-polling amendment runs from printed page 16919 to 16923.
    "1991000356": ("https://www.ejustice.just.fgov.be/mopdf/1991/08/01_1.pdf#page=3",
                   "7db63220bffbb4497dc31f022d94841a22b8e8f5fe525ab4520cea94f1332d94",
                   tuple(map(str, range(1, 9)))),
    # The Ducroire amendment starts at printed page 16091 and ends with Article 13.
    "1991003387": ("https://www.ejustice.just.fgov.be/mopdf/1991/07/19_1.pdf#page=3",
                   "b3bbacc07b16f3a910940b4e60d6716dc25aa763ece842fb8019d138b55a0236",
                   tuple("1 2 3 5 7 8 9 10 11 13".split())),
    # The company-law act starts at printed page 16516 and ends after
    # Article 56. Both columns were checked against the cited headings.
    "1991009960": ("https://www.ejustice.just.fgov.be/mopdf/1991/07/26_1.pdf#page=28",
                   "e3b54b3d1556d9bcf56e0e8a137ea35e47770069bd4a2c30418fb1c955bf11e7",
                   tuple("1 2 3 4 5 6 8 10 11 12 15 16 18 19 20 21 22 24 25 27 28 29 30 31 32 33 "
                         "34 35 36 37 38 39 40 41 42 43 45 46 47 49 51 54".split())),
    # Separate enactments printed at pages 16564 and 16624 of the same issue.
    "1991009961": ("https://www.ejustice.just.fgov.be/mopdf/1991/07/26_1.pdf#page=76",
                   "e3b54b3d1556d9bcf56e0e8a137ea35e47770069bd4a2c30418fb1c955bf11e7", ("1", "2", "3")),
    "1991009968": ("https://www.ejustice.just.fgov.be/mopdf/1991/07/26_1.pdf#page=136",
                   "e3b54b3d1556d9bcf56e0e8a137ea35e47770069bd4a2c30418fb1c955bf11e7", ("2", "3", "4")),
    # The insurance supervision decree starts at printed page 7477.
    "1991011036": ("https://www.ejustice.just.fgov.be/mopdf/1991/04/11_1.pdf#page=5",
                   "cd47860d58527621f28b7a2b7a8f25a746d116848fb680f73538f788aafa23b8",
                   tuple("1 2 3 5 9 14 16 19 20".split())),
    # The mine-damage guarantee fund law starts at printed page 12540.
    "1991011134": ("https://www.ejustice.just.fgov.be/mopdf/1991/06/06_1.pdf#page=4",
                   "1419613c67bd7b3d397ccf43356fc17f38d6a5171daf1103b38e05579da41ae5", ("1",)),
    # Wallex's 1992 version of the parent decree attributes these provisions
    # to the 4 July 1991 amendment governing the regional housing society.
    "1991027374": ("https://wallex.wallonie.be/contents/acts/10/10668/4.html",
                   "a26bb41c8781dc15cb088c34192685f067b731566613191277df2147bd9603a8", ("2", "3", "4")),
    # Two distinct Walloon waste amendments, at printed pages 20408 and 25916.
    "1991027418": ("https://www.ejustice.just.fgov.be/mopdf/1991/09/18_1.pdf#page=52",
                   "9035bb4b529a7379ce5d02d9e1534f14ec6560181227395387825845ef839eaa",
                   (*map(str, range(1, 25)), "24bis", *map(str, range(25, 30)))),
    "1991027530": ("https://www.ejustice.just.fgov.be/mopdf/1991/11/20_1.pdf#page=64",
                   "8327db146bb92c47c2bb1386d6e39a30b16aab4da21a22fb28c94f715378f887",
                   (*map(str, range(1, 18)), "17bis", "18", "19")),
    # The Judicial Code amendment starts at printed page 19066 and ends
    # at the signature of 3 August 1992. Both language columns were checked.
    "1992009825": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/31_1.pdf#page=2",
                   "c014fb658de98d458129fb740cddace9bf3641c5e4f4c26d04a7f6b7c3167b66",
                   tuple("1 7 9 10 13 15 16 17 21 25 27 29 31 33 40 41 43 44 46 47 48 50 51 54 58".split())),
    # The apprenticeship amendment starts at printed page 17635.
    "1992012717": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/07_1.pdf#page=3",
                   "e3d8c8d026a62e608626ea004853a239ad562da376a1cae7bf8c30ec87247dfa",
                   tuple("4 5 6 7 8 9 10 13 15 16 21".split())),
    # The decree of 21 January 2000 publishes the whole official German
    # translation of the 6 July 1992 consumer-credit amendment as its annex.
    "1992011222": ("https://etaamb.openjustice.be/fr/arrete-royal-du-21-janvier-2000_n2000000033.html#document_text",
                   "88460f60a2064e624bd61665ef7b19137ec9a2a62f1d5decde2a5b8fc41d2dd8", ("3", "6", "7", "9")),
    # The child-labour law starts at printed page 18860. Its own headings
    # are distinct from the replacement provisions quoted under Article 1.
    "1992012719": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/28_1.pdf#page=4",
                   "9db62e3d6f99f23abc1f795b3fb09ebbc5e3f299fac66754c4eac9caa7106fb8",
                   ("1", "5", "6", "7", "8")),
    # The expansion decree starts at printed page 18877 with its own numbered articles.
    "1992027346": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/28_1.pdf#page=21",
                   "9db62e3d6f99f23abc1f795b3fb09ebbc5e3f299fac66754c4eac9caa7106fb8",
                   tuple("1 2bis 3 3bis 4 7 7bis 8 10 12 12bis 13 14 15 16 18 19".split())),
    # Wallex prints the original transport and waste-decree amendments,
    # identified by their title, date, and Gazette pages 27256 and 27671.
    "1992027565": ("https://wallex.wallonie.be/sites/wallex/contents/acts/9/9515/1.html",
                   "3f5fc7415cf6d6b7c7127d9fb7b3957c4fa31bc259a35d1ed97ef9c363ba3a16",
                   ("3", "4", "5", "9", "10")),
    "1992027581": ("https://wallex.wallonie.be/de/contents/acts/8/8196/1.html?doc=4784",
                   "129e8f1e6592881249ac0542491d48e487bdf0a3a190a05b22907542cfcda752", ("2", "5")),
    # The Brussels planning amendment runs from printed page 18218 to the promulgation.
    "1992031284": ("https://www.ejustice.just.fgov.be/mopdf/1992/08/19_1.pdf#page=26",
                   "a43659852c54c54351c18ee26c85e3d07e69861114b052183ffcfb00fd9fe5b9",
                   tuple("2 5 15 18 20 22 24 25 27 29 32 33 34 35 36 37 38 39".split())),
    # The signed postal decree follows the report and opinion. Its cited
    # headings appear on printed pages 21123, 21124 and 21126.
    "1992014242": ("https://www.ejustice.just.fgov.be/mopdf/1992/10/01_2.pdf#page=11",
                   "c9c5e8bd2275cf046e99f480f7be5b7b086ad880c7d50d3296591c74ea227c2b",
                   tuple("2 4 5 6 7 8 9 11 13 24".split())),
    # The transport amendment is dated 21 May 1991 and begins at printed
    # page 20523 of the 25 September 1992 edition.
    "1992014245": ("https://www.ejustice.just.fgov.be/mopdf/1992/09/25_1.pdf#page=3",
                   "cc77dc19bae766130ec810cf1b919dbb9c6da3403bd64ada307b19e25e5c842c",
                   tuple(map(str, range(1, 8)))),
    # The German original and French translation of the training decree
    # show Articles 1–3 on printed pages 20487–20488.
    "1992933102": ("https://www.ejustice.just.fgov.be/mopdf/1992/09/24_1.pdf#page=31",
                   "a20710b63673e2cf485905fa28d8f15c90afaf3e853f2ee9958c8018fc7d2dda", ("1", "2", "3")),
    # The notarial journal reprints the Judicial Code amendment in full
    # and identifies its Gazette publication as 20 February 1993, page 3894.
    "1993009107": ("https://bib.kuleuven.be/rbib/collectie/archieven/rnb/1993-2842.pdf#page=41",
                   "879380be16406c22918398bf61e52c7f0afc7f3a14123e5618b906dfa4b2327c",
                   tuple("6 8 9 10 11 13 15".split())),
    # The original issue prints headings 1–18 on PDF pages 4–32. The Refli
    # publication record confirms the same date, title, and printed page 17176.
    "1993009679": ("https://www.ejustice.just.fgov.be/mopdf/1993/07/21_1.pdf#page=4",
                   "c6528b1b7c3b76e1de54c65d58529c18ea497178e420f543c39adfbd55760696",
                   tuple(str(i) for i in range(1, 19))),
    # The National Bank's bilingual coordination names the exact decree
    # and Gazette date in its notes to the insurance supervision law.
    "1993011003": ("https://www.nbb.be/doc/cp/fr/vo/wg/pdf/law_09-07-1975_03_2011.pdf#page=15",
                   "31414ffe69d6dcadf1c43e707422c17fbea980287e8d2606a52e70efaac6a19a",
                   ("1", "2", "3", "5", "6")),
    # Wallex publishes all five operative headings of the special law.
    "1993021147": ("https://wallex.wallonie.be/files/pdfs/8/11423_Loi_sp%C3%A9ciale_sur_les_relations_"
                   "internationales_des_Communaut%C3%A9s_et_des_R%C3%A9gions_18-05-1993-.pdf#page=1",
                   "d86dcda2144e82377f59ef7dcdc11edba857a24df3854f70153f6a9323c1f682",
                   ("1", "2", "3", "4", "5")),
    # Separate Brussels ordinances in the 26 November 1993 issue, at
    # printed pages 25407 and 25395 respectively.
    "1993031399": ("https://www.ejustice.just.fgov.be/mopdf/1993/11/26_1.pdf#page=21",
                   "d1474de88f9fefe66bd7bd2d936342a16da6421aebeb6e1f29d47465061e13a0",
                   tuple("3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 "
                         "31 32 33 34 35 37".split())),
    "1993031401": ("https://www.ejustice.just.fgov.be/mopdf/1993/11/26_1.pdf#page=9",
                   "d1474de88f9fefe66bd7bd2d936342a16da6421aebeb6e1f29d47465061e13a0",
                   tuple("7 8 9 13 15 16 17 18 21 25 27 28 29 30 31 32 33 34 35 36".split())),
    # Article 1 makes the numbered changes to the earlier budget law.
    "1993000355": ("https://www.dekamer.be/FLWB/PDF/48/0457/48K0457004.pdf#page=1",
                   "b0d53b3edc6ed367c9d69b1e08d5b51603f52187f1c9c9b9732aeeb50406f764", ("1",)),
    # The Senate text matches the enacted Code provisions for company mergers and divisions.
    "1993003563": ("https://www.dekamer.be/digidoc/DPS/K2344/K23441986/K23441986.pdf#page=1",
                   "49424216906ce24c9504c5a3e53ba8d897b10345346f3f130d5392d3b1a07279",
                   ("1", "2", "3", "4", "5", "6")),
    # Kustcodex reproduces the operative Article 1 of the dunes decree.
    "1993036019": ("https://www.kustcodex.be/kustcodex-consult/plainWettekstServlet?lang=nl&wettekstId=700",
                   "72e11f56c95cf6a0d50e18ece105d8dcf2492c1a38412936aaf5f5c75624118e", ("1",)),
    # The royal decree adapting the radiocommunications law starts at printed page 9969.
    "1994014068": ("https://www.ejustice.just.fgov.be/mopdf/1994/04/15_1.pdf#page=3",
                   "680ea8a691d2dddb5af79c8e8b89b78526c3926a0f341b35322e0dcd4e7e0632", ("1", "3")),
    # The 1997 Wallex text of the parent employment decree attributes
    # amendments to each of Articles 1–6 of the 4 November 1993 decree.
    "1994027058": ("https://wallex.wallonie.be/contents/acts/11/11374/4.html",
                   "5217389748941835fa3d07905e491e04e3e112d19ca27dd910fd448ab0e096a7",
                   ("1", "2", "3", "4", "5", "6")),
    # Separate French originals in the 23 February 1994 issue.
    "1994027091": ("https://www.ejustice.just.fgov.be/mopdf/1994/02/23_1.pdf#page=24",
                   "313157bec086cd6d6abcfa920cf9672ec8a9c65c066e581cf8d45357127feebb",
                   tuple(str(i) for i in range(1, 19))),
    "1994027092": ("https://www.ejustice.just.fgov.be/mopdf/1994/02/23_1.pdf#page=30",
                   "313157bec086cd6d6abcfa920cf9672ec8a9c65c066e581cf8d45357127feebb",
                   tuple("1 2 3 4 5 6 7 8 10".split())),
    # Article 31 of the insurance decree is printed in an untagged paragraph.
    "1994011255": ("https://refli.be/fr/lex/1994011255",
                   "52d6b189ed28192282f6c120b8fce4f5707eb91f80c335fc04e745ebdc6ecc70", ("31",)),
    # These two signed decrees quote newly inserted articles. The reviewed
    # headings belong to the decrees themselves, outside the quoted text.
    "2006014273": ("https://etaamb.openjustice.be/fr/2006014273.html#document_text",
                   "9339f2ccc8b653ad47f81e4d840725b52587cba5c98d06f127f00a860930edb4", ("2", "3")),
    # Etaamb's transcription prints the publication identifier and the Article 69 heading.
    "2006202955": ("https://etaamb.openjustice.be/fr/arrete-du-gouvernement-de-la-communaute-francaise-du-2_n2006202955.html",
                   "c2f0b3007f82cc032425fafe05aceb6d43c4db40b53c22836934602c8547cf8f", ("69",)),
    "2007011174": ("https://etaamb.openjustice.be/fr/2007011174.html#document_text",
                   "ee4aade54fdf2882418c726a774499d97b1cbda37e81dc509c97807cc2914df8", ("1", "103")),
}


def wallex_headings(identifier, page, reference):
    direct = re.search(rf'<meta property="og:url" content="https://wallex\.wallonie\.be/eli/[^"]+/{identifier}(?:/[^"]*)?"', page)
    if not direct:
        title = re.search(r'<div id="title"[^>]*>(.*?)</div>', page, re.S)
        locator = re.search(r"M\.B\. du (\d{2}/\d{2}/\d{4}), p\. (\d+)\b", page)
        actual = refli.folded(refli.plain(title[1])) if title else ""
        expected = refli.folded(reference.get("title", ""))
        actual = re.sub(r"^0(?=\d)|\.(?=\s+-)", "", actual)
        expected = re.sub(r"^0(?=\d)|\.(?=\s+-)", "", expected)
        if (reference.get("Numéro") != identifier or not locator
                or locator.groups() != (reference.get("Publication", "").replace("-", "/"), reference.get("Page"))
                or actual != expected):
            raise ValueError(f"{identifier}: Wallex does not confirm the Gazette locator and act title")
    headings = re.findall(r'<p class="article-title">(.*?)</p>', page, re.S)
    return tuple(legalize.norm_label(m[1]) for heading in headings
                 if (m := re.fullmatch(r"Art\.\s+([0-9][0-9A-Za-z./-]*\.?)", refli.plain(heading))))


@dataclass(frozen=True)
class SignedAct:
    headings: tuple[str, ...]
    body: str
    date: str = ""


class OperativeText(HTMLParser):
    """Keep the text of the act and omit the mirror's expanded reference lists."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.reference_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "span":
            if self.reference_depth or "list" in (dict(attrs).get("class") or "").split():
                self.reference_depth += 1
        elif tag in ("p", "br", "li", "tr") and not self.reference_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "span" and self.reference_depth:
            self.reference_depth -= 1
        elif tag in ("p", "li", "tr") and not self.reference_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.reference_depth:
            self.parts.append(data)


def signed_article_labels(labels, *, extract=False):
    if labels == ("unique",):
        return True
    if not labels or any(not re.fullmatch(r"[1-9][0-9]*", label) for label in labels):
        return False
    if extract:
        return labels == tuple(sorted(set(labels), key=int))
    return labels == tuple(map(str, range(1, len(labels) + 1)))


def etaamb_signed_act(identifier, page, *, extract=False):
    """Read article headings and operative text from the same signed Gazette act."""
    identifiers = re.findall(r'<meta name="DC\.Identifier" content="([^"<>]+)"', page)
    if identifiers != [identifier]:
        raise ValueError(f"{identifier}: Gazette mirror does not confirm the publication identifier")
    document = re.search(r'<div id="document_text"[^>]*>(.*?)</main>', page, re.S)
    if not document:
        return None
    body = document[1]
    signature = re.search(r"\b(?:Donn[ée]|Fait) à [^<,]+,\s+le\s+(?=\d)|<p>\s*Promulguons\b|"
                          r"(?:<p>|(?<=\(\.\.\.\)))\s*(?:Bruxelles|Namur|Eupen),\s+(?:le\s+)?(?=\d)", body)
    if not signature:
        return None
    signed_text = body[:signature.start()]
    preamble = list(re.finditer(r"\b(?:arr[eê]tons|arr[eê]te|sanctionnons ce qui suit)\s*:", signed_text, re.I))
    if not preamble:
        return None
    operative = signed_text[preamble[-1].end():]
    headings = re.findall(r'<span class="p_article">([^<]+)</span>', operative)
    labels = tuple(legalize.norm_label(refli.plain(heading)) for heading in headings)
    if not signed_article_labels(labels, extract=extract):
        return None
    parser = OperativeText()
    parser.feed(operative)
    parser.close()
    signed_date = ""
    day = refli.folded(refli.plain(body[signature.end():signature.end() + 60]))
    stamp = re.match(r"(\d{1,2})(?:er)? ([a-z]+) (\d{4})\b", day)
    if stamp and stamp[2] in FRENCH_MONTHS:
        try:
            signed_date = date(int(stamp[3]), FRENCH_MONTHS.index(stamp[2]) + 1, int(stamp[1])).isoformat()
        except ValueError:
            pass
    body = "\n".join(line for text in "".join(parser.parts).splitlines() if (line := " ".join(text.split())))
    return SignedAct(labels, body, signed_date)


def etaamb_headings(identifier, page):
    act = etaamb_signed_act(identifier, page)
    return act.headings if act else ()


def collect(source, catalog, corrections, refli_pages, codex_cache, wallex_pages):
    base = legalize.load(source, legalize.copy_commit(source.parent)[1])
    reviewed, notices = refli.read_corrections(corrections)
    entries = catalog.entries + notices
    recovered = refli.attach_evidence(base, entries, reviewed)
    by_id = {entry.sid: entry for entry in entries}
    pending = defaultdict(set)
    for before, after in zip(base.art_rels, recovered.art_rels):
        if before.target != after.target and not after.art and after.target in by_id:
            pending[by_id[after.target].identifier].add(after.nr)

    def evidence(identifier, url, raw, headings, *, historical=()):
        articles = [label for label in dict.fromkeys(headings) if label in pending[identifier]]
        repealed = [label for label in historical if label in pending[identifier]]
        if articles or repealed:
            row = {"identifier": identifier, "url": url, "sha256": sha256(raw).hexdigest()}
            if articles:
                row["articles"] = articles
            if repealed:
                row["historical_articles"] = repealed
            return row

    for identifier in pending:
        for language in ("fr", "nl"):
            path = refli_pages / f"{identifier}-{language}.html"
            if not path.is_file():
                continue
            raw = path.read_bytes()
            page = raw.decode("utf-8")
            headings = refli.detail_articles(identifier, page, language)
            historical = refli.detail_articles(identifier, page, language, historical=True)
            if row := evidence(identifier, f"https://refli.be/{language}/lex/{identifier}", raw, headings,
                               historical=historical):
                yield row

        path = refli_pages / f"{identifier}-etaamb.html"
        if path.is_file():
            raw = path.read_bytes()
            headings = etaamb_headings(identifier, raw.decode("utf-8", errors="replace"))
            if row := evidence(identifier, f"https://etaamb.openjustice.be/fr/{identifier}.html#document_text",
                               raw, headings):
                yield row

    for identifier, url in WALLEX.items():
        path = wallex_pages / f"{identifier}.html"
        if identifier in pending and path.is_file():
            raw = path.read_bytes()
            reference = (refli_pages / f"{identifier}-fr.html").read_text(encoding="utf-8")
            fields = {name: refli.plain(value) for name, value in refli.FIELD.findall(reference)}
            title = refli.DETAIL_TITLE.search(reference)
            fields["title"] = refli.plain(title[1]) if title else ""
            if row := evidence(identifier, url, raw, wallex_headings(identifier, raw.decode("utf-8"), fields)):
                yield row

    for identifier, (url, digest, headings) in REVIEWED_PUBLICATIONS.items():
        articles = [label for label in headings if label in pending.get(identifier, ())]
        if articles:
            yield {"identifier": identifier, "url": url, "sha256": digest, "articles": articles}

    for row in REVIEWED_LOCATORS:
        labels = set(row.get("articles", ())) | set(row.get("dispositions", ())) | set(row.get("notices", ()))
        labels.update(row.get("aliases", {}))
        if labels.intersection(pending.get(row["identifier"], ())):
            yield row

    fetcher = Fetcher(codex_cache, min_interval=0, opener=gallilex._offline)
    for entry in codex.list_ids(fetcher):
        sid = entry["Id"]
        url = f"{codex.BASE}/WetgevingDocument/{sid}/VolledigDocument"
        path = cache_path(codex_cache, url)
        if not path.is_file():
            continue
        raw = path.read_bytes()
        full = json.loads(raw)
        metadata = full["Document"]
        identifier = str(metadata.get("Numac") or "")
        if identifier in pending and metadata["Id"] == sid:
            document = codex.parse_document(full, base.date)
            headings = (legalize.norm_label(node.label) for node in document.nodes if node.kind == "article")
            if row := evidence(identifier, url, raw, headings):
                yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--justel-dir", type=Path, default=Path("cache/legalize-be/be"))
    parser.add_argument("--catalog", type=Path, default=refli.SNAPSHOT)
    parser.add_argument("--dossier-corrections", type=Path, default=refli.DOSSIER_CORRECTIONS)
    parser.add_argument("--refli-pages", type=Path, default=Path("cache/evidence/articles"))
    parser.add_argument("--wallex-pages", type=Path, default=Path("cache/evidence/wallex"))
    parser.add_argument("--codex-cache", type=Path, default=Path("cache"))
    parser.add_argument("--out", type=Path, default=refli.ARTICLE_EVIDENCE)
    args = parser.parse_args()
    rows = sorted(collect(args.justel_dir, refli.read_catalog(args.catalog), args.dossier_corrections,
                          args.refli_pages, args.codex_cache, args.wallex_pages),
                  key=lambda row: (row["identifier"], row["url"]))
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows)} source records confirm headings in {len({row['identifier'] for row in rows})} publications")


if __name__ == "__main__":
    main()
