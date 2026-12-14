# Belgian legal coverage audit

The public sources and the local snapshot were compared on 14 December 2026.

## Citation targets

All 14,984 recovered amendment relations resolve to a publication. Of those,
12,395 now resolve to an article, up from 11,286. The additional 1,109 links use
headings confirmed by the same NUMAC, or by the matching act title and Gazette
date and page. The source manifest records the evidence URL and checksum.
The remaining 2,589 relations retain their publication target and original
article label. Their cited dossiers, publication IDs and relation IDs are in
the unmatched-article export. [Article evidence](../data/justel-article-evidence.json) ·
[Unmatched article relations](../results/justel/unmatched_articles.csv.gz) ·
[Justel counts](../results/justel/counts.json)

## Official catalog comparison

| Scope | Public observation | Frozen Lex Iterata catalog |
|---|---|---:|
| Royal decrees | Justel displayed 101,339 alongside `Koninklijk besluit` | 57,401 classified as royal decrees |
| Ministerial decrees | Justel displayed 40,832 alongside `Ministerieel besluit` | 9,257 classified as federal ministerial decrees |
| Walloon orders | Justel displayed 8,026 alongside `Besluit Waalse Gewest` | 6,680 classified as Walloon government orders |
| Brussels orders | Justel displayed 5,453 alongside `Besluit (Brussel)` | 3,314 classified as Brussels government orders |
| German-speaking Community | DGLex listed 966 records under `DG - Erlasse` and 626 under `DG - Dekrete`. The corresponding Justel lists ended at pages 59 and 37. | 1,367 classified as government orders and 1,094 as decrees |

The four Justel figures appeared on result forms that also displayed the
10,000-result cap. The Justel ministerial category spans authorities.
Lex Iterata classifications depend on the title and issuing authority. Local
categories also include generic regional and ministerial orders, and the
official catalogs can include translations, notices, and coordinated versions.
DGLex describes a collection of legislation with an emphasis on applicable
coordinated texts. These scopes make the differences unsuitable as counts
of missing acts. [Justel search](https://www.ejustice.just.fgov.be/cgi_wet/rech.pl?language=nl) ·
[DGLex](https://ostbelgienlive.be/desktopdefault.aspx/tabid-6055/) ·
[Wallex scope](https://wallex.wallonie.be/home/que-contient-wallex.html)

The exact-identifier sample covered 79 records. The frozen mirror already
contained all 13 sampled Wallex orders, all 40 sampled German-speaking Community
orders and decrees, one royal decree from the Gazette, and 22 of 25 records
from the Brussels regional budget and accounting list. The remaining three
Brussels orders are included in Lean and the local search index with Gazette
links and independently verified headings. The sample is scoped to the listed
sources and search pages. [Identifier-level results](../results/coverage/official-identifier-sample.csv) ·
[Brussels regional list](https://be.brussels/fr/propos-de-la-region/valeurs-budget-et-strategie/budget-de-la-region-de-bruxelles-capitale/legislation-budgetaire-et-comptable-regionale) ·
[Imported publications](../data/official-publications.json)

A complete overlap count needs an official inventory with a publication identifier
per record and a defined treatment of versions. The Wallex filters returned no
usable result list during the check. The Justel cap limits inspection of broad
categories, and its robots file disallows the search and Gazette PDF paths for
automated clients. [Justel robots file](https://www.ejustice.just.fgov.be/robots.txt)

## Local ruling search

| Source | Distinct ruling records | Search rows |
|---|---:|---:|
| Court of Cassation abstracts from TradCAS and Libercas | 9,675 | 19,109 |
| Constitutional Court, selected years 1985, 2020, 2025 and 2026 | 499 | 998 |
| Brussels Court of Appeal competition listings | 70 | 134 |
| Gazette ruling records | 19 | 19 |

The local index has 346,472 rows across legislation and rulings. Cassation
results provide abstracts and link to a page in the Court's publication. Of the
Cassation records, 6,208 have a printed ECLI. The earlier annual volumes use
dated case numbers. The search snapshots cover selected official publications,
and gaps remain across decision years and courts. The Council of State and the
rest of Juportal still require separate source coverage. [Cassation publications](https://www.cass.be/Jurisprudence-Rechtspraak.html) ·
[Constitutional Court API](https://fr.const-court.be/apis) ·
[Competition catalog](https://www.belgiancompetition.be/en/decisions) ·
[Council of State access conditions](https://conseildetat.be/fr/accessibilite-numerique/) ·
[Input checksums](../results/coverage/search-inputs.sha256) ·
[Reproduce search](../REPRODUCE.md#local-search-index)
