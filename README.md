# belgian-law-lean

Belgian law as Lean 4 data: the structure of each document and the typed relations between
documents. The Lean proof checker then proves, for each block of relations, the exact list of
relations that point at nothing.

The first source is the [Vlaamse Codex](https://codex.vlaanderen.be): Flemish law, and the
federal texts that the Codex holds.

> [!IMPORTANT]
> **This is not an official version of Belgian law.** It is a research project built from the
> open data of the Vlaamse Codex, and it can contain errors. For the authoritative text, use
> https://codex.vlaanderen.be and the Belgisch Staatsblad.

> [!NOTE]
> **Status: the first results are not published yet.** This page describes the method. The
> code, the Lean data, and the numbers arrive with the first release. When they arrive, a
> script fills each number on this page from the result files. No number is typed by hand.

The method is that of [lean-dutch-law](https://github.com/degrootruben/lean-dutch-law). The
result is different, because the Belgian sources are different. See [Limits](#limits).

## What is Lean, and why use it for law?

[Lean](https://lean-lang.org) is a *proof checker*: a program that accepts a claim only if
each step can be checked mechanically. Mathematicians use it to check proofs that are too long
to check by hand.

Here it does a simpler job. The Vlaamse Codex records relations between documents: this decree
"amends" that law, this article "see also" that article. This project writes down the structure
of each document (its headings and articles) and each such relation as data. It then states,
for each block of relations, "these are exactly the relations that point at nothing". Lean
checks that statement against the data. If one relation is missing from the list, or is in the
list when it does resolve, the check fails.

A script can do the same. The difference is that a small, well-studied checker (the Lean
kernel) checks the claim, not the program that produced it. The claims are public data that
any person can check again.

It does **not** interpret law. Lean sees numbers and names, not meaning.

## What the check proves

- A document relation that passes points at a document id that **exists** in the Codex.
- An article relation that passes points at an article that **exists** in the target document,
  with the article number that the relation states.
- The lists are exact. No failing relation is left out, and no passing relation is added.

## What it does not prove

- That a relation is correct in law. A relation "amended by" that names the wrong decree
  passes, if that decree exists.
- That the list of relations is complete. A relation that the Codex does not record is not in
  the data.
- Anything about a citation in the text of an article. The Codex does not tag those. This
  project does not search the text.
- Anything about the meaning of a rule. Interpretation stays with persons: lawyers, courts,
  the legislator.
- That the Codex data is right. The check is only as good as the source.

## How it works

1. **Download.** The tools request the Codex open data API at one request for each second.
   Each reply goes to a cache. A cached URL is never requested again.
2. **Records.** An adapter converts the source JSON to neutral records. A second source needs
   only a second adapter.
3. **Data.** A generator writes one Lean value for each document: id, NUMAC, type, date, flags,
   and each heading and article with its parent. **The article text is not in Lean.**
4. **Relations.** Each relation is a Lean value with the target it claims and the position
   where that target must be in the data.
5. **Proofs.** For each block of relations, theorems state the exact list of each class of
   fault. `decide +kernel` proves them. The kernel reads each claimed position and compares.
   One wrong position, or a list with one entry too many or too few, fails the build.

Core Lean 4 only: no Mathlib, no `native_decide`, no `sorry`, no axioms.

## Limits

- **Flemish scope.** The Codex holds Flemish law and the federal texts that Flanders needs. It
  is not all Belgian law.
- **No tagged cross-references.** The Dutch official data tags each cross-reference in the text
  of an article. The Belgian sources do not. Thus this project checks the relations that the
  Codex records between documents, not the citations in the text.
- **Dutch only.** The Codex has no French or German text.
- **No history.** The data holds the versions in force on the snapshot date.
- **Federal law (Justel).** The site of the federal consolidated legislation disallows
  automated download in its `robots.txt`. This project obeys that. Federal law from Justel needs
  a permission of FPS Justice or an official open data set.

## Sources and licence

- **Data:** Vlaamse Codex open data API, `https://codex.opendata.api.vlaanderen.be/api`.
- **Code:** MIT.

## Related work

- [degrootruben/lean-dutch-law](https://github.com/degrootruben/lean-dutch-law): the model for
  this project. It checks the tagged cross-references of all Dutch national law.
- [richardsondx/lean-canadian-law](https://github.com/richardsondx/lean-canadian-law) and
  [lexifina/lean-us-law](https://github.com/lexifina/lean-us-law): the origin of the method.
