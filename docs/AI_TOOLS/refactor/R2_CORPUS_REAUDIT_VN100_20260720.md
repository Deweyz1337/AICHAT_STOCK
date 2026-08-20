# R2 Corpus Re-audit — VN100 Markdown After First Repair

> Re-audit date: 2026-07-20  
> New source: `D:\Q126_25Y_24Y_vn100 audited`  
> Baseline: `D:\VN100_FINAL_FIX_GRAPH_MD` and
> [`R2_CORPUS_AUDIT_VN100_20260720.md`](R2_CORPUS_AUDIT_VN100_20260720.md)  
> Method: read-only full mechanical re-audit, direct SHA-256 comparison against
> the baseline, and targeted review of all previous quarantine reasons.  
> Readiness: **Local fixture gate passed; production gate open** — suitable for
> the R2 staging vertical slice with the accepted fixture subset.

> Final repair addendum: the SSI correction artifact and NLG ambiguous page
> comment have now been repaired. Both documents received new version IDs,
> immediate supersession links, repair-evidence rows and updated checksums.
> The complete mechanical validation now reports zero document/manifest/hash
> errors: 293 Markdown files, 293 manifest rows, 300 checksum entries and 26
> repair-evidence rows. R2 document mechanics are therefore clear for local
> fixture selection. The local package layout and provenance checks are now
> closed; production rights/ACL and broader source-fidelity checks remain open.

## 1. Executive result

The first repair pass was effective. All 23 documents in the previous minimum
quarantine set were addressed:

- 21 retained filenames but changed content or metadata;
- CMG and TCH FY2025 were renamed from `QUARTERLY` to `ANNUAL_AUDITED` and their
  `report_type` values were corrected;
- all five unresolved consolidated/separate scope values are now explicit;
- POW FY2025 expanded from 21 to 57 pages and now reaches the final subsequent-
  event note and sign-off;
- TCB's duplicated canonical page marker was removed;
- PVD's leaked generation text and unbalanced fence were removed;
- all 15 previously reasoning-contaminated files now pass the dialogue
  scan.

The corpus is no longer broadly blocked by the prior 23-file quarantine. The
local staging subset is accepted, while the remaining candidates and the
production publication boundary stay gated by rights, ACL and broader source
fidelity work.

## 2. New corpus inventory

| Item | Re-audit result | Change from baseline |
|---|---:|---:|
| Markdown documents | 293 | 0 |
| Unique tickers | 100 | 0 |
| Markdown bytes | 60,167,636 | +96,304 |
| Declared pages | 21,220 | +36 |
| Markdown table rows | 294,281 | +518 |
| Annual audited / quarterly | 196 / 97 | +2 / -2 |
| Consolidated / separate / unresolved | 259 / 34 / 0 | 0 / +5 / -5 |
| Invalid UTF-8 | 0 | unchanged |
| Unbalanced code fences | 0 | fixed |
| Duplicate raw-file hashes | 0 | unchanged |
| Files changed under same name | 21 | — |
| Renamed/reclassified documents | 2 | CMG, TCH |

The increase of 36 declared pages is fully explained by replacing the truncated
POW FY2025 document: 21 pages became 57 pages.

## 3. Previous P0/P1 blocker closure

| Previous finding | Re-audit status | Evidence |
|---|---|---|
| Model reasoning in 15 files | **Mostly fixed** | Only SSI FY2024 retains a generated correction note |
| POW FY2025 truncated | **Fixed** | 57 pages; note 39 and report sign-off are present |
| CMG fiscal annual classified quarterly | **Fixed** | `CMG__2026-03-31__HN__ANNUAL_AUDITED.md`; annual audited type |
| TCH fiscal annual classified quarterly | **Fixed** | `TCH__2026-03-31__HN__ANNUAL_AUDITED.md`; annual audited type |
| Five `consolidated: null` records | **Fixed** | All 293 records now have boolean scope |
| TCB duplicate page 13 | **Fixed** | Page count and marker sequence pass |
| PVD unbalanced fence/generation text | **Fixed** | Fence balance and dialogue scans pass |
| Missing tax code in 24 documents | **Open P1** | Unchanged; does not block ticker-only local pilot |
| Document-level language ambiguity | **Open P1** | Still 288 `vi`, five `vi-en`; bilingual sections need chunk-level tagging |
| Production source rights/provenance | **Open P0 for production** | New folder contains Markdown only |

## 4. Remaining document issues

> Resolution: both document issues in this section were closed after this
> re-audit. The descriptions are retained as audit history.

### P0 for full-corpus indexing — SSI correction artifact

`SSI__2024-12-31__HN__ANNUAL_AUDITED.md:2882` still contains:

```text
(Correction: 243.664.339.352)
```

The table row directly above already contains the corrected value
`243.664.339.352`. Delete the generated correction line, preserve the table
value, issue a new file hash, and rerun the dialogue scan. Until then, quarantine
this single document from embedding and Graph extraction.

### P1 — NLG page annotation is parser-ambiguous

`NLG__2026-03-31__HN__QUARTERLY.md` correctly declares 96 pages, but contains:

- canonical page 5 marker at line 122;
- `<!-- page: 5 - stamp / signature -->` later in the same page;
- canonical page 6 marker afterwards.

A broad `<!-- page:` parser therefore counts 97 markers and reports duplicate
page 5. Rename the annotation to something that is not a canonical page marker,
for example:

```text
<!-- stamp/signature extracted from page 5 -->
```

The production validator should only accept the strict canonical form
`<!-- page: N; source: ... -->` as page provenance.

### Not an issue — PVT `TBD`

`PVT__2026-03-31__HN__QUARTERLY.md:880` contains “Các khách hàng khác (TBD)”.
In context, `TBD` is a customer/unit abbreviation alongside `(QN)` and `(PĐV)`,
not a stale authoring placeholder. It must not be removed by a generic
placeholder rule.

## 5. Package-level gaps introduced by the repaired folder

The repaired corpus now includes `manifest/` with:

- 293 `review_required` document-version rows;
- 300 verified checksums;
- 26 repair-evidence rows;
- an empty quarantine registry;
- a package README.

The package now uses literal root-relative paths in both manifest and checksum
records. The seven declared missing targets, ten intentional exclusions and
fixture-source evidence are represented by dedicated JSONL records. The
remaining package-level work is rights/ACL/publication metadata and broader
source-fidelity review before atomic production release.

## 6. Revised readiness decision

### R2 local development

The local fixture gate is now **passed**. SSI and NLG were repaired, the
root-relative package artifacts and hashes were regenerated, and 8 fixtures
across 19 sector groups were compared against sampled source-PDF pages for
identity, statement headings, units, period columns, signs and selected key
totals. The deterministic validator reports zero errors.

This is a staging-readiness result, not a production publication approval:
rights/ACL metadata, the remaining full-corpus numerical audit and the absent
FPT 2025 source PDF remain open.

The deterministic validator and accepted fixtures are now in place. The next
implementation unit is R2.1/R2.2: knowledge persistence isolation followed by
a staging ingestion vertical slice. Model installation and the embedding
bake-off remain deferred to R2.3.

### Full-corpus local indexing

Do not index all 293 documents until rights/ACL and the broader source audit
are closed. The 8 accepted fixtures may enter the ticker-only R2 staging pilot
with `review_required`; files without tax code must not create ambiguous
subsidiary or related-party Graph entities.

### Production publication

Still not ready. Official source URI/object key, publication timestamp,
`known_as_of`, source rights, retention/takedown rules and corpus ACL remain
mandatory. The Markdown re-audit cannot prove numerical transcription fidelity
without the original PDFs/page images.

## 7. Immediate workplan

| Priority | Task | Re-check condition |
|---|---|---|
| P0 | Remove the SSI correction artifact | Done; dialogue scan returns zero and table value is preserved |
| P1 | Rename NLG stamp comment or enforce strict canonical marker grammar | Done; strict page markers reconcile |
| P1 | Regenerate manifest, audit, checksums, exclusions and missing-target files | Done; all hashes pass and seven missing targets remain explicit |
| P1 | Select sector-balanced fixture reports and compare them with source pages | Done for 8 accepted fixtures; remaining candidates stay gated |
| P1 production | Add source rights/URI/publication/known-as-of/ACL metadata | R23-D02 and document contract pass |
| P2 | Add chunk-level language and translation-pair metadata | Bilingual duplicates do not dominate retrieval |
| P2 Graph | Resolve missing tax codes/authority IDs before broad entity extraction | No ambiguous issuer/subsidiary resolution |

## 8. Acceptance condition for the next re-audit

The repaired corpus has moved from `Needs targeted revision` to an accepted R2
staging corpus for the 8-fixture pilot. Full-corpus production publication
still requires:

- mechanical P0 findings are zero;
- canonical page markers reconcile for every file;
- regenerated package checksums pass;
- every active file has an explicit lifecycle state and document version;
- the sector-balanced source comparison finds no material numeric/sign/unit
  errors, or all such files are quarantined; **the local pilot subset now
  satisfies this condition**;
- rights and ACL are closed for the intended serving boundary.
