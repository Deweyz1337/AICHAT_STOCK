# R2 Corpus Audit — VN100 Financial Statements Markdown

> Audit date: 2026-07-20  
> Source: `D:\VN100_FINAL_FIX_GRAPH_MD`  
> Method: read-only mechanical audit of the complete package plus stratified
> structural review across banks, securities, insurance, real estate, steel,
> consumer, utilities, oil and gas, technology, pharmaceuticals, aviation and
> agriculture/seafood. No file was ingested, embedded, copied or modified.  
> Verdict: **Needs targeted revision** for an R2 local pilot; **not eligible for
> production-wide indexing** in its current state.

> Re-audit note: the first repair pass has now been reviewed. See
> [`R2_CORPUS_REAUDIT_VN100_20260720.md`](R2_CORPUS_REAUDIT_VN100_20260720.md)
> for the revised, substantially improved status and the remaining issues.

## 1. Executive decision

The package is a strong ingestion candidate, not yet a publishable knowledge
corpus. Its packaging and traceability are substantially better than a loose
folder of Markdown files: filenames are canonical, checksums pass, page anchors
are widespread, the manifest declares intentional exclusions and missing
targets, and the reviewed sector samples contain the financial statements and
notes expected for their reporting regimes.

The blocking risk is content integrity in a bounded subset. At least 15 files
contain model working notes such as `Wait, let's...`, `Let me check...` or
`I will transcribe...`; one annual report is truncated; two audited fiscal-year
reports are classified as quarterly; and five documents have unresolved
consolidated/separate scope. These errors can create false chunks, false numeric
claims and false Graph relations if indexing begins without quarantine.

Decision:

1. Do not embed or extract graph claims from the complete package.
2. Quarantine the minimum 23 files in Appendix A.
3. Treat the other 270 files as **audit candidates**, not automatically accepted
   files; run source-backed sampling and the final ingestion validator first.
4. Start the R2 vertical slice only with a small accepted fixture set spanning
   the sector-specific statement formats.
5. Keep Graph extraction disabled until entity, period, scope and provenance
   contracts pass.

## 2. Corpus inventory

| Item | Result |
|---|---:|
| Markdown documents | 293 |
| Unique tickers | 100 |
| Total Markdown size | 60,071,332 bytes |
| Declared pages | 21,184 |
| Markdown table rows | 293,763 |
| Annual audited records | 194 |
| Quarterly records | 99 |
| Consolidated / separate / unresolved | 259 / 29 / 5 |
| `vi` / `vi-en` metadata | 288 / 5 |
| Package checksum entries verified | 298 / 298 |
| Missing target declarations | 7 |
| Duplicate raw document hashes | 0 |
| Invalid UTF-8 or replacement characters | 0 found |

The 293 documents reconcile to the intended 300 ticker-period targets minus
seven explicitly declared gaps:

- CMG: FY2024 and Q1-2026 target;
- FTS: FY2024;
- SBT: FY2025 and Q1-2026;
- TCH: Q1-2026 target;
- VCI: FY2025.

Non-calendar fiscal years exist and must remain first-class temporal metadata.
Examples include CTD, HSG, SBT and TCH. A label such as `Q1_2026` is a business
fiscal-period label, not necessarily a calendar period ending in March 2026.

## 3. What passed

### 3.1 Package integrity and reproducibility

- All 298 entries in `checksums.sha256` match the packaged files.
- All 293 Markdown files parse as UTF-8 and have readable YAML frontmatter.
- Manifest rows and Markdown filenames reconcile; no orphan manifest record was
  found.
- No two Markdown files have the same raw-file SHA-256.
- `exclusions.jsonl` and `missing_targets.jsonl` make source selection and known
  gaps explicit rather than silently dropping them.

`corpus_manifest.jsonl.content_sha256` is not the checksum of the final packaged
file. The packaged file checksum is the authority in `checksums.sha256`. This
semantic distinction must be named explicitly in the next schema, for example
`source_body_hash` versus `packaged_document_hash`.

### 3.2 Structure and citation potential

- Page comments generally form a continuous sequence and carry source image
  names such as `page_013.png`.
- The reviewed annual samples contain auditor material, primary statements and
  explanatory notes under sector-specific headings.
- Statement formats correctly vary by sector: bank, securities and insurance
  reports must not be forced through the industrial-company heading taxonomy.
- Tables are abundant and usually retain period columns, units and note
  references.
- Bilingual reports and translated sections are present, which is compatible
  with a multilingual embedding model when language and duplication are handled
  at section/chunk level.

### 3.3 Useful source-side audit artifacts

The package already supplies useful evidence for an ingestion registry:

- canonical ticker-period key;
- source PDF filename and historical source Markdown path;
- report period, type, language and consolidated scope;
- body-preservation audit record;
- complete-package checksums;
- explicit exclusions and unresolved targets.

These should be imported into a staging registry, not treated as the complete
production provenance contract.

## 4. Blocking findings

### P0 — Model reasoning leaked into financial content

At least 39 suspicious lines across 15 files contain drafting or visual-check
reasoning. Examples:

- `TCB__2024-12-31__HN__ANNUAL_AUDITED.md:498` — “I will transcribe...”;
- `DPM__2024-12-31__HN__ANNUAL_AUDITED.md:1920-1923` — model debates the
  printed label inside the final document;
- `GEE__2026-03-31__HN__QUARTERLY.md:1303-1311` — an uncertain number and
  correction dialogue occur next to a table;
- `PAN__2024-12-31__HN__ANNUAL_AUDITED.md:1186` — multiple candidate values
  remain in one table cell;
- `PNJ__2025-12-31__HN__ANNUAL_AUDITED.md:2096` — the row contains one value
  while the model note proposes another;
- `PVD__2024-12-31__HN__ANNUAL_AUDITED.md:3152-3158` — reasoning text followed
  by “Let's continue writing the file content”.

This is not cosmetic. Vector retrieval can surface the uncertain value, while
Graph extraction can turn either candidate into an evidence-backed-looking
claim. Every affected file must be regenerated from the source page or repaired
with page-level human verification, then receive a new hash and audit record.

### P0 — Incomplete annual report

`POW__2025-12-31__HN__ANNUAL_AUDITED.md` declares only 21 pages and ends in the
middle of accounting-policy notes (“Các khoản dự phòng phải trả”). It has only
13 Markdown table rows versus a corpus median of 917. The file is truncated and
must not enter retrieval.

### P0 — Incorrect temporal/report classification

Two fiscal-year audited reports are labeled `quarterly_financial_statement` and
named `QUARTERLY`:

- `CMG__2026-03-31__HN__QUARTERLY.md` states “Cho năm tài chính kết thúc ngày
  31 tháng 3 năm 2026” and its source is `CMG_BCTC_HN_2025_KT.pdf`;
- `TCH__2026-03-31__HN__QUARTERLY.md` states “Cho năm tài chính kết thúc ngày
  31/03/2026 (đã được kiểm toán)” and contains the audited annual statements in
  both Vietnamese and English.

The ingestion contract needs separate fields for `fiscal_year`,
`fiscal_quarter`, `period_start`, `period_end`, `duration_months`,
`audit_status` and `statement_frequency`. Calendar-date heuristics must not
derive report type.

### P0 — Unresolved consolidated/separate scope

Five files have `consolidated: null` while their filenames claim `SINGLE`:

- DSE FY2024;
- EVF Q1-2026;
- HCM Q1-2026;
- IMP Q1-2026;
- VIX FY2025.

Scope is a hard filter for financial retrieval and entity-period Graph claims.
The filename must not override unresolved frontmatter without source-backed
verification.

### P1 — Page-marker duplication and malformed generated content

`TCB__2024-12-31__HN__ANNUAL_AUDITED.md` contains page 13 twice; the second
marker is appended to a model instruction at line 505. The PVD FY2024 file also
has an unbalanced fenced block caused by leaked generation text. Page sequence,
fence balance and suspicious-generation phrases must become hard quarantine
rules.

### P1 — Entity metadata is incomplete

Twenty-four files lack `tax_code`. Ticker is adequate for the first listed-
company pilot, but tax code or another authoritative entity ID is important for
subsidiaries, renamed entities and Graph entity resolution. Missing tax code
should cause `review_required`, not document rejection, when ticker and issuer
are otherwise verified.

### P1 — Language metadata is document-level but content is section-level

At least 24 files contain English financial-statement headings while only five
records declare `vi-en`. Some files contain translated duplicate halves; others
contain bilingual disclosure or signature material. R2 should detect language
per chunk and tag translation pairs so duplicated Vietnamese/English content
does not dominate retrieval. TCH FY2025 is a clear bilingual duplicate currently
marked `vi`.

### P1 — Production provenance is not closed

The current manifest records a PDF filename and a historical local Markdown
path, but not an official disclosure URL/object key, publication timestamp,
rights classification, retention/takedown policy or source authority. Those
fields are mandatory before public publication even if local R2 development can
begin with private fixtures.

### P2 — Markdown representation varies materially

Most files use Markdown tables heavily, but POW FY2025 demonstrates that row
count alone is not a completeness test. Some source pages are represented as
plain aligned text, fenced text or bilingual repetitions. Chunking must preserve
heading/table/note relationships and use validation rules by document family,
not a single table parser for every sector.

## 5. Required repair and re-audit workflow

| Order | Action | Exit evidence |
|---:|---|---|
| 1 | Create immutable quarantine registry for Appendix A | File hash, reason code, status and owner recorded |
| 2 | Regenerate/repair the 15 reasoning-contaminated files from source pages | No suspicious phrases; changed hash; page-level reviewer evidence |
| 3 | Replace the truncated POW FY2025 file | Complete page range and complete notes |
| 4 | Correct CMG/TCH fiscal metadata and filenames | Source-backed frequency, fiscal year and audit status |
| 5 | Resolve five `consolidated: null` records | Verified scope in manifest/frontmatter |
| 6 | Add source URI/object key, publication/known-as-of and rights fields | Corpus registry passes R23-D02 |
| 7 | Run deterministic validators over all 293 files | No P0; reproducible validator report |
| 8 | Compare a stratified sample against the original PDF/page images | Numeric signs, units, period columns and notes verified |
| 9 | Accept a small sector-balanced fixture set | Explicit `accepted` status, never inferred from absence of errors |
| 10 | Start R2.2 ingestion only with accepted fixtures | Staging lifecycle and delete/supersede tests pass |

Repairs must never silently overwrite an accepted version. A repaired document
gets a new `document_version_id`, content hash and supersession link.

## 6. Validator rules to implement before embedding

Hard quarantine:

- malformed frontmatter or invalid UTF-8;
- checksum mismatch;
- duplicate/gapped page sequence where the source does not explain it;
- model-dialogue and transcription-instruction phrases;
- unbalanced Markdown fences;
- audited/quarterly/fiscal metadata contradiction;
- unresolved consolidated/separate scope;
- probable truncation or abrupt ending;
- duplicate active ticker + fiscal period + scope + language version.

Review required:

- missing tax code or canonical entity authority;
- bilingual/translated duplicate sections;
- unusual fiscal year or transition period;
- restatement/supersession ambiguity;
- low-confidence table, unit, sign or note-reference structure;
- absent official source URI, publication time or rights decision.

Acceptance is a positive state produced by the validator plus review evidence;
it is not “not present in the quarantine list”.

## 7. Consequences for R2 and R3 design

For R2:

- the current page comments are suitable citation seeds;
- use sector-aware, section/table-aware chunking;
- store both body/source hash and packaged document hash with unambiguous names;
- use `known_as_of` from publication/disclosure time, not `period_end`;
- benchmark multilingual embeddings only after the accepted fixture set exists;
- do not let translated duplicates inflate retrieval rank.

For R3:

- resolve issuer by ticker plus authoritative ID, then subsidiaries and aliases;
- model fiscal periods explicitly rather than assuming calendar quarters;
- require each edge/claim to point to an accepted chunk and document version;
- exclude quarantined, superseded and unreviewed evidence from answer-eligible
  graph traversal;
- begin with low-ambiguity relations such as issuer-period-document,
  issuer-subsidiary and statement-note references before extracting broad
  financial claims.

## 8. Decisions now closed or still open

| Decision | Audit outcome |
|---|---|
| R23-D01 pilot scope | Partly closed: VN100, FY2024/FY2025/Q1-2026 targets, seven declared gaps; accepted fixture subset still to choose |
| R23-D03 Markdown conventions | Partly closed: UTF-8/frontmatter/page comments retained; quarantine and fiscal-period rules added |
| R23-D05 chunking | Direction closed: sector-aware section/table/note chunks; bake-off parameters remain open |
| R23-D06 embeddings | Correctly remains open until clean relevance fixtures exist |
| R23-D08 entity authority | Ticker baseline accepted; tax code/authority and alias review remain open |
| R23-D02 rights/ACL | Open and blocks production publication |

## Appendix A — Minimum quarantine set

The following 23 documents must not be indexed before repair or metadata
resolution:

1. `BAF__2025-12-31__HN__ANNUAL_AUDITED.md`
2. `CMG__2026-03-31__HN__QUARTERLY.md`
3. `DBC__2024-12-31__HN__ANNUAL_AUDITED.md`
4. `DPM__2024-12-31__HN__ANNUAL_AUDITED.md`
5. `DSE__2024-12-31__SINGLE__ANNUAL_AUDITED.md`
6. `EVF__2026-03-31__SINGLE__QUARTERLY.md`
7. `GEE__2026-03-31__HN__QUARTERLY.md`
8. `GVR__2024-12-31__HN__ANNUAL_AUDITED.md`
9. `HCM__2026-03-31__SINGLE__QUARTERLY.md`
10. `HDB__2024-12-31__HN__ANNUAL_AUDITED.md`
11. `IMP__2026-03-31__SINGLE__QUARTERLY.md`
12. `KOS__2025-12-31__HN__ANNUAL_AUDITED.md`
13. `OCB__2026-03-31__HN__QUARTERLY.md`
14. `PAN__2024-12-31__HN__ANNUAL_AUDITED.md`
15. `PNJ__2025-12-31__HN__ANNUAL_AUDITED.md`
16. `POW__2025-12-31__HN__ANNUAL_AUDITED.md`
17. `PVD__2024-12-31__HN__ANNUAL_AUDITED.md`
18. `PVT__2024-12-31__HN__ANNUAL_AUDITED.md`
19. `SSI__2024-12-31__HN__ANNUAL_AUDITED.md`
20. `TCB__2024-12-31__HN__ANNUAL_AUDITED.md`
21. `TCH__2024-03-31__HN__ANNUAL_AUDITED.md`
22. `TCH__2026-03-31__HN__QUARTERLY.md`
23. `VIX__2025-12-31__SINGLE__ANNUAL_AUDITED.md`

The set is deliberately a minimum. The remaining 270 documents become eligible
for source-backed acceptance review; they are not declared numerically faithful
without comparison to their original PDFs/page images.
