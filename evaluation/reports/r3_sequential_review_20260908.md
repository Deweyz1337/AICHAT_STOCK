# Sequential R3 review — 2026-09-08

## Repository

Safety fixes were committed as `009a18d` and pushed to
`chatbot-semantic-r3-release`. The obsolete remote name
`codex/chatbot-semantic-r3-release` was removed after the new branch was pushed.

## FRT source review and reconciliation

Read the 27 persisted candidates and their four distinct source chunks.
Rejected two merged-person candidates through `review_graph_candidate`, with
append-only decisions and checked-in evidence artifacts:

| Candidate | Review decision ID |
|---|---|
| 0d47546b-7628-4101-b994-f27cef600d6e | 607c54e7-b02d-449e-9e4d-faa0be4f90ef |
| 1c473ad5-55d9-4ae3-9ef5-347dfea4f7c9 | 620dbe42-4f44-4085-8cdb-26cf07083f06 |

No candidate was deleted or accepted. FRT now has 25 pending and two rejected
candidates. Rejected objects and prior evidence remain available for audit.

The annual 2025 enterprise-information roster includes Nguyen Anh Nguyen with
an explicit appointment on 2026-03-02. Reporting period 2025-12-31 alone must
not make him a member at that date. Remuneration tables also include CFO/chief
accountant roles; those are not automatically a complete executive-board list.

The Q1 source chunk `94b962e5439abdbf0ec0928b50c8712163139971542e5eb6e6fc9011815feb49`
supports five board members and four executives, with the explicit appointment
date retained. Its source filename says consolidated, while the narrative
uses company-only wording. This is a scope discrepancy to verify, not proof
that the file is misclassified.

The official [FRT IR page](https://frt.vn/en/investor-relations), inspected using
the browser's FINANCIAL STATEMENTS filter, lists both reports on 2026-04-28:

- [Separate Q1 report](https://cdn.frt.vn/cms/20260428_FRT_Separate_Financial_Statements_for_1_Q2026_5040671942.pdf)
- [Consolidated Q1 report](https://cdn.frt.vn/cms/20260428_FRT_Consolidated_Financial_Statements_for_1_Q2026_b543f60004.pdf)

The page footer gives business registration 0311609355. These public references
have not yet been matched to the exact stored Vietnamese source hash. No
publication timestamp, source metadata or rights gate was written on the basis
of a filename or signing date. Q1 stored tax-code metadata remains missing.

## Diversified pilot

Dry-run all 15 tickers: initially 848 candidates, zero command errors. Sample
triage identified VHC accounting movement rows incorrectly treated as entities.
Inspected source chunk
`ceba81326d486af373baa42d2125eedfdd56354e57e57d6f69a431a5686cc6ec`:
date balances and share-of-profit rows are not associate company names.

Added conservative exclusions for movement labels, retaining actual company
names and abbreviations. Final dry-run: 842 candidates, zero command errors:

| Ticker | Candidates |
|---|---:|
| VCB | 121 |
| SSI | 48 |
| FPT | 57 |
| MWG | 38 |
| FRT | 25 |
| HPG | 104 |
| DGC | 13 |
| VNM | 53 |
| SAB | 63 |
| PNJ | 0 |
| REE | 121 |
| GMD | 95 |
| VHC | 0 |
| PVD | 58 |
| BMP | 46 |

This is extraction triage, not a completed precision review of all candidates.
The VHC source contains a real named associate in an earlier table which the
current parser misses; eliminating false positives does not establish recall.
No full-wave persistence or automatic gate approval was performed.

## Release readiness

Re-ran the pilot gate audit. Its `pending_target_counts` include rejected
targets because the current implementation counts all non-accepted rows:
420 relation targets, 258 identities, 26 temporal, 26 rights, 49 completeness.
These counts must not be described as exclusively pending after rejection.

Dry-run `publish_graph_release --all-eligible` selects only FPT: 21 relations,
21 evidence bindings, 23 entities, four reviewed complete sets. The ACTIVE
release remains `r3-fpt-initial-20260905-v1`. No multi-issuer release was created.
Post-publication diversified evaluation remains dependent on an eligible new
release, so it has not been reported as completed.

Also fixed the live catalog observer so an explicit empty `answering_routes`
is not replaced with a guessed capability route; legacy fallback needs evidence.

## GLM connectivity check

The approved bounded script sent three synthetic questions and the semantic
compiler prompt to B.AI; no corpus, chat history or environment file was sent.
All three responses passed schema validation: 4.610s, 3.922s and 14.609s.
The third comparison returned two relationship obligations. Mean latency was
7.714s. This small check proves connectivity for this process, not production
reliability or successful integration in the previously sandboxed API server.
Shadow remains unchanged. Full diversified reliability evaluation is outstanding.

## Tests and remaining sequence

- Full suite: 765 tests total, 762 passed, three skipped.
- After extending the final movement-label exclusion: 26 focused tests passed.
- SQLite does not validate PostgreSQL concurrency/nulls-distinct constraints.

Next required work: exact FRT source/scope matching, dated roster review,
candidate-level precision review and PNJ/VHC extraction recall, then source
identity/time/rights and completeness decisions. Publish only after these
dependencies are satisfied; run diversified financial-answer evaluation after
publication. The task is not complete merely because extraction and dry-run
commands succeeded.
