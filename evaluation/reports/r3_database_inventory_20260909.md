# R3 local database inventory — 2026-09-09

## Source and scope

The user clarified that Markdown imported from another database is the source
of truth for this work. Continue with the local database; external PDF searches
are not required. Do not confuse Markdown source hashes with PDF byte hashes.

Read-only SQL against the local restored PostgreSQL database found:

- 401 distinct active-source tickers, 1,103 documents and active versions.
- 140,306 Markdown chunks.
- 106 versions have source_metadata.known_as_of and rights_status. Every one
  has the same values: 2026-07-22 and internal-restricted. Their meaning has
  not been established as issuer publication dates or R3 rights approval.
- 53 versions have no tax_code in source metadata.
- Of the original 15 pilot tickers, only DGC has a version with those two
  metadata fields (DGC_BCTC_HN_Q1_2026.pdf). This source has no staged relation
  candidates in the earlier pilot export, so candidate-only exports missed it.
- Chunk metadata has no keys matching known/publish/url/right/origin/date.
- Ingestion job details contain chunks, typed_tables_v2, lifecycle, or reason;
  101 duplicate jobs record duplicate_source_hash.
- 2,204 R2 review records carry bulk_override=true, environment_scope=development,
  promotion_eligible=false. R2 test activation is not R3 relation approval.
- Graph source gate reviews contain two accepted temporal and two accepted
  rights decisions from the existing FPT review. No new approval is inferred.

published_at values are local activation timestamps in August 2026. They must
not be substituted for original publication dates.

## Available original dump

The original custom-format dump and README are already present under
C:/Users/PC/Downloads/drive-download-20260829T160941Z-1-001/.
The README identifies the source as
tradingweb_r2_combined_1103_e8_src_typed_candidate_20260826 and authorizes local
development on restored copies, not mutation of the source database.
The dump is confidential; do not commit or upload it. No restore is required
just to inspect the already restored corpus.

## Confirmed extraction gaps

PNJ has three active reports, not missing data. Its Markdown includes:

- Two-column enterprise-information matrices containing a labeled roster and
  multiple name-role pairs separated by br tags.
- Three-column tables with the honorific in a separate column from the name.
- Explicit appointments and departures after the reporting period. These dates
  must be preserved; a full report roster is not automatically the period-end roster.

DGC has a blank-name continuation row containing a departure date. The date
must attach only to the immediately preceding applicable person row.

## Execution boundary

Run extraction and staging across all 401 active tickers, recording independent
per-ticker errors. Preserve reviewed sets and the active release when extraction
membership changes. A successful staging run is not evidence of source-grounded
precision, complete coverage, temporal approval, or successful publication.

## Validation and known limitations

The first whole-corpus dry run completed 401/401 tickers without execution
errors and extracted 13,927 rows. This process started before the final PNJ
generic-heading correction; final persisted-batch totals are authoritative
for that later parser version. A fresh PNJ dry run resolves 58 candidates.

The dedicated SQLite chatbot/knowledge suite ran 773 tests successfully,
with three skipped. SQLite cannot validate PostgreSQL nulls-distinct constraints.
A separate broad run under settings_graph_test failed: that profile is intended
for graph schema tests and is not a substitute for the combined test profile.
Do not report a successful full PostgreSQL suite.

Staging uses get_or_create: existing pending candidate attributes are not
automatically refreshed by parser fixes. Reviewed and rejected records must
not be overwritten to force a new extraction result through.

The initial no-extraction list was BCE, BRC, BTP, CNG, DAT, DRH, FTS, HPA, PGI.
All nine have searchable Markdown chunks in the local DB; zero extraction
does not establish missing source data or absence of real-world relations.

## Completed all-company staging

The persisted batch completed 401/401 ticker attempts using the PNJ-capable
parser. It recorded 14,305 extracted candidates for successful tickers and
created 13,520 new candidates. The database now contains 14,405 candidates:
30 accepted, two rejected, and the remainder pending. These are extraction
counts, not a precision-reviewed graph.

Four ticker transactions failed and were rolled back: CTG, STB, TVB due to
invalid derived validity intervals; FPT due to reviewed membership drift.
The existing four-member FPT associate set was preserved. CTG's separately
tested former-role qualifier fix did not resolve a second bullet-list variant
combining two historical roles; a retry still rolled back. Do not mark CTG fixed.

Eight successful tickers returned no candidates: BCE, BRC, BTP, CNG, DAT, DRH,
FTS, HPA. There are identity warnings on 124 tickers. These need review, not
automatic approval.

Local batch details and per-ticker errors are retained at
output/ai_chat_eval/corpus_persist_20260909/
r3_corpus_staging_vn-financial-reports-r2-combined-wave2-20260813-v3.json.

The independently verified FRT Q1 plan was applied with 22 audited decisions
covering nine relations and two complete sets. It uses prior source verification;
no new external PDF research was performed during this DB-focused batch.
The activated release r3-fpt-frt-reviewed-20260909-v1 includes 30 relations,
32 entities, 30 evidence bindings and six complete sets across FPT and FRT.
The old FPT release is retained as retired. This is NOT an all-company release.

Docker had stopped before the first write-batch connection. It was restarted;
that failed attempt made no data changes. The later batch completed as above.
Frontend was restarted at port 5173. Restarting the B.AI-primary backend was
rejected by the execution approval layer; no end-to-end B.AI smoke test was
performed for this new release and backend availability must not be asserted.

## Follow-up DB-only diagnosis

Read-only verification on 2026-09-09 confirmed the active release still has
30 relations and 30 evidence bindings. Candidate status remains 30 accepted,
two rejected and 14,373 pending; this follow-up did not publish new relations.

Two additional temporal failures can be explained from local Markdown and
the current `_temporal_bounds` implementation, which collects numeric dates
before word-form dates and assigns first/last dates based on keywords anywhere
in the text rather than associating dates with individual events:

- STB Q1 chunk `4921d1296eecd18d45d4411efefdf6b3e30e64035afdc6f2815d1e6bc79ff334`
  lists appointment on 22 April 2022 and a resignation request on 12/06/2025
  for Nguyen Duc Thach Diem. Mixed date formats reverse the extracted bounds.
  A resignation request must not automatically establish an effective departure.
- TVB 2024 chunk `b2b0ed06575a4a211448e5b4777842e90cf72803398823acb7f63a0c1e694169`
  lists Chu Tuan An's dismissal on 16/01/2025 before his appointment on
  17/06/2024. Positional assignment reverses the interval. The same chunk
  separately records Ngo Long Giang's appointment after the reporting period;
  preserve the distinction between report-period and report-preparation rosters.

The user now requires 5.3 Spark at maximum reasoning for further code/test
authoring. A subsequent direct invocation succeeded with
`gpt-5.3-codex-spark` and `xhigh`, despite its absence from the exposed model
list. The literal `max` effort was rejected; `xhigh` is the highest supported
effort. Spark is assigned the parser fixes and regression tests; completion
and verification must be recorded separately.

FPT's read-only HAS_ASSOCIATE staging preview confirmed that the four extra
Q1 names come from chunk
`7a91de942d9f225ed761b8bf536bfc2613d0726d433b0d2d9b6ed42b3920b76e`:
investment consolidation changes at FTEL, share of associate profits,
dividends received, and other increases/decreases. These are movement-table
metrics, not company names. The four previously reviewed associates remain
supported by the separate actual roster. Do not expand the accepted set to
eight or relax the membership guard to accommodate these extraction errors.

The same exact dividends metric was found in NVL candidate
`0cebfaea-95eb-4b6a-a1bd-713d729b6193`. Its local source chunk
`639f533cf0fe380c886ae4275f48e4417d92e0c8c94394f7c85a5a2b977cb199`
explicitly labels the table as investment movements. It was rejected using
`evaluation/graph/r3_nvl_metric_rejection_20260909.json`, with appended review
`50e7ceb7-ab72-49b1-91c6-813ad3846f3c`. No source text or active release was
modified. This changes the counts to three rejected and 14,372 pending,
with the 30 accepted candidates unchanged before any subsequent staging.

## Spark fix verification and failed-ticker retries

Spark xhigh completed the temporal-event and investment-movement-label fixes
in graph_staging.py and tests_graph_foundation.py. Main review caught a
misspelled resignation-request guard; Spark corrected it and added a separate
non-parenthetical request regression. Final SQLite output: 36 foundation tests
OK; combined ai_chat/ai_knowledge suite ran 780 tests, OK (skipped=3), meaning
777 passed and three skipped. This is not a full PostgreSQL test-suite result.

FPT's preview now extracts exactly the four actual Q1 associates. Subsequent
local staging retries all succeeded: FPT created 20 candidates, CTG 90, STB 61,
and TVB 20, totaling 191 additional pending candidates. The original all-company
batch's four failed ticker transactions have therefore been retried successfully;
the original batch artifact remains unchanged as historical evidence.

Read-back verified CTG Nguyen Tran Manh Trung's current-role start as
2024-10-17 without the former-role end, STB Nguyen Duc Thach Diem's board start
as 2022-04-22 without treating the resignation request as effective departure,
and TVB Chu Tuan An's start/end as 2024-06-17 / 2025-01-16. Separate role rows
and reporting periods remain distinct and pending review.

Current candidate totals: 14,596 overall, 30 accepted, three rejected, 14,563
pending. The active release remains r3-fpt-frt-reviewed-20260909-v1 with 30
relations. No new release was activated. Existing pending rows across other
tickers still require audited reconciliation; get_or_create does not refresh
old extracted attributes automatically. Identity, source-time, rights and
coverage reviews remain necessary before all-company publication.

## Expanded DB-only source review and publication

Source metadata alone understated the available evidence: 281 tickers / 685
active versions have early chunks matching disclosure-related text. An all-chunk
search found 90 tickers with no matches for `cong bo thong tin` / `ngay cong bo`
(queried with Vietnamese diacritics). These are discovery signals, not proof
of verified disclosure dates or proof that dates do not exist in other forms.

Direct source inspection also identified concrete blockers:

- AAT Q1 chunk ad49b3373a877bb35ea105966a7728fe6db48721832c575874f5de349190fd18
  is mixed board/executive/supervisory remuneration, not a six-member board
  roster. The old extraction assigned monetary values as roles.
- ABR annual source gives five board members, but remuneration duplicates and
  a CEO row were added as board candidates. Its subsidiary table includes a
  former subsidiary at 0% alongside the one current subsidiary; accepting both
  as current would contradict the explicit source cardinality of one.
- ABS annual 2025 disclosure chunk c39919f05f6af718cde20de3b9f9ae3aec8da5c2c7afb1f01ee41174d2f2cb24
  is dated March 2026 but its disclosure text says semiannual 2026. A matching
  keyword is not enough to approve that source's publication time.

ACC's explicit local disclosure states publication of the annual 2025 reports
on 2026-03-30. Five executive entries were independently checked against their
roster, including appointment/departure dates, then 14 gate decisions applied
using r3_acc_annual_exec_review_20260909.json. This does not approve its board
or associate sets. The annual executive roster includes departures; time-specific
answers must honor validity bounds.

AGG and ASP Q1 disclosures explicitly state publication on 2026-04-24 and
2026-04-29 respectively. Thirteen officer relations across four closed rosters
were independently verified and 34 gate decisions applied using
r3_agg_asp_q1_review_20260909.json. Sources were inspected only in local Markdown;
no new PDF or external issuer-site verification was performed. Source-evidence
URIs point to the exact local disclosure chunks. All new rights decisions are
approved-test / local-development-only under the user's explicit local test
publication request, not a public redistribution authorization.

Active release r3-db-reviewed-wave2-20260909-v1 now includes 48 relations across
ACC, AGG, ASP, FPT and FRT. Prior releases are retained as retired. This is
still NOT a release covering every company, period or predicate.

Spark subsequently exhausted quota. The user explicitly authorized Luna high
fallback; Luna took over the all-company readiness audit, strict source-review
proposal tooling, mixed-roster parser fixes and runtime validation follow-ups.
The backend was restarted locally at port 8001 with semantic planner disabled,
and the frontend at port 5173. B.AI was not called during these checks.

Initial post-publication FPT/FRT smoke completed 2/2 with evidence and R3;
the old catalog still expects FRT R2. A newer four-case smoke exposed further
issues: catalog known_as_of was wrongly set to report-period dates, and natural
phrasing for ACC executives fell back to R2. These are not a clean smoke pass;
the catalog and runtime diagnosis are in progress. Do not hide diagnostic
failures by replacing them solely with easier questions.

## Wave 3: completed staging and live regression fixes

The final parser persist run completed 401/401 tickers without transaction
errors: 12,426 latest-extraction candidate rows, 36 newly persisted rows, and
24 tickers with no latest-extraction candidates. Stored candidates total 14,632;
the older pending rows are retained, not silently reconciled or approved.

ADP Q1 2026 (board 7, executives 2) and AFX annual 2025 (board 5,
executives 4) were independently reviewed against local disclosure and roster
chunks. ADP's next page was checked to rule out executive-table continuation.
Publication dates are source-stated 2026-04-20 and 2026-03-20 respectively.
The applied plan is r3_adp_afx_review_20260909.json.

Release r3-db-reviewed-wave3-20260909-v1 was activated with 66 relations,
68 entities, 66 evidence records, and 15 reviewed relation sets across ACC,
ADP, AFX, AGG, ASP, FPT and FRT. Earlier releases remain retired and recoverable.
The corrected readiness audit covers all 401 tickers / 1,103 active versions.
Seven tickers have some eligible graph relations; none has every active source
and relation set reviewed. This is not an all-company publication completion.

The ACC completeness bug compared a five-person disclosed annual roster with
four members active at year end. Integrity now checks the eligible roster for
the selected reporting period without the membership-date filter; answers
still filter appointments/departures at the requested date. Revocation and
other eligibility guards remain enforced. The fix does not alter source dates.

Live regression checks after runtime fixes completed 15/15 through the frontend
at port 5173, all answering through R3 with evidence. Fourteen answers are full;
FPT Q1 2026 correctly remains partial because only its 2025-12-31 board set is
published. FRT quarter parsing and ADP 'Ban Giam doc' recognition were fixed.
ACC returns four year-end executives, excluding Ngo Anh Quan. The diagnostic
yes/no question about him still receives a roster rather than an explicit
explanation; routing success alone is not complete semantic validation.
Evidence: output/ai_chat_eval/db_wave3_fixed_smoke_20260909/r3_live_20260909T160723.json.
B.AI remains disabled during these local checks.

## Additional source-review safeguards

The read-only proposal run covered all 401 tickers and 1,103 versions.
An initial BMC proposal incorrectly treated remuneration tables as officer
rosters. It was never applied. The proposal tool now rejects inherited
remuneration headings and monetary/remuneration headers, and requires a
closing section after a roster instead of treating chunk EOF as completeness.

Independent review of the revised 17 draft plans identified eight potentially
source-supported plans, with additional per-set narrowing required for MHC.
Its executive table includes a board chair/legal representative without an
executive title; only its separately supported board set is selected for the
next wave. Diacritic differences in entity names, conflicting disclosure dates,
and combined governance headings remain review blockers, not grounds for
automatic identity approval. Draft generation is never equivalent to approval.

## Wave 4: eight source plans applied and published

Main and an independent reviewer checked eight source plans, narrowed MHC to
its board only, previewed every plan, and applied 119 append-only gate decisions
for 44 additional relations. The selected sources and sets are:

| Ticker | Reporting period | Approved sets | Source-stated disclosure |
|---|---|---|---|
| DHC | 2025-12-31 | Board 5; executives 3 | 2026-03-30 |
| EIB | 2026-03-31 | Board 5 | 2026-04-28 |
| EVE | 2024-12-31 | Executives 3 | 2025-03-28 |
| MHC | 2024-12-31 | Board 3 only | 2025-03-28 |
| TBC | 2024-12-31 | Executives 4 | 2025-03-19 |
| TMS | 2024-12-31 | Board 7 | 2025-03-31 |
| TMT | 2024-12-31 | Board 7 | 2025-03-31 |
| TMT | 2026-03-31 | Board 7 | 2026-04-29 |

Plans and immutable per-target proof artifacts are under
evaluation/graph/r3_db_wave4_20260909/. The proposal tool's disclosure URI
initially used a content hash with a chunk-ID label; none of those draft plans
were applied before correcting it. These eight applied plans use actual
KnowledgeChunk.chunk_id values consistently in their URIs and review reasons.

Release r3-db-reviewed-wave4-20260909-v1 is active with 110 relations,
110 entities, 110 evidence records and 24 reviewed relation sets across
14 tickers. Its manifest SHA256 is
2235e226112effe8d5e293a1b15b2e288aaa795df256a7da6a0861f8e798f698.
Wave3 is retained as retired. Local development publication only.

All eight live questions in r3_db_wave4_smoke_20260909_vi.jsonl completed with
full R3 answers and evidence through port 5173. Main manually compared the
rendered names and counts against the source rosters: DHC 5+3, EIB 5, EVE 3,
MHC 3, TBC 4, TMS 7, TMT 7 in each period. No B.AI calls were made.
Result: output/ai_chat_eval/db_wave4_smoke_20260909/r3_live_20260909T161423.json.

This still leaves 387 tickers without published R3 relations, and unreviewed
periods/predicates within the 14 published tickers. All 401 tickers were audited;
an audit or R2 source publication does not constitute an R3 completeness review.

## Final checkpoint: wave 5

Two further source sets were reviewed and applied (26 gate decisions): TBC
2025-12-31 executives 4, disclosed 2026-03-13; and TDW 2025-12-31 Ban Dieu Hanh
5, disclosed 2026-03-30. TDW explicitly includes its chief accountant under that
heading, consistent with the previously reviewed AGG governance scope. TBC's
board remains blocked on name differences; its separate executive set matches.

Active release: r3-db-reviewed-wave5-20260909-v1, with 119 relations/evidence,
116 entities, 26 relation sets, and 15 tickers. Manifest SHA256:
a6982b3b1874bba05978dbde193add400ebd66177292d89d2af29cb0bd165859.
Wave4 and earlier releases remain retired, not deleted.

The final 10-case expansion smoke is full R3 with evidence in every case;
main compared all rendered names and counts to the source gold. The original
15-case regression catalog also completes through R3 with evidence: 14 full,
one correctly partial FPT Q1 2026 answer. These 25 transport/routing checks
do not establish all chatbot capabilities or B.AI operation.

Latest test run: 800 ai_chat/ai_knowledge tests, 797 passed and 3 skipped;
18 proposal-tool tests passed. Repository-wide testing also exposed 13 errors
outside this change: missing admin imports, unavailable yfinance/vendor import,
and PostgreSQL CREATE SCHEMA under SQLite. No claim of repository-wide green.

The final readiness audit covers 401 tickers / 1,103 versions, with 119 of
14,632 stored candidates eligible. There are 386 tickers with no published R3
relations; none of the 15 partially covered tickers has all active source sets
reviewed. The final read-only proposal rerun skips 26 reviewed sets and leaves
three draft executive sets (CHP, MHC, VID) requiring governance clarification,
plus source/group blockers across 1,100 versions. Blockers can overlap partially
approved versions and are not a count of companies missing from the database.

Next work is source-grounded pending-candidate reconciliation (especially
diacritic-preserving identity conflicts and combined governance tables),
review of multi-chunk rosters, and remaining temporal evidence. Do not mark
pending source/identity/rights gates accepted merely to reach 401 tickers.
All applied local-URN temporal references were independently audited and
resolve to actual chunk IDs; no historical correction was necessary.

Final local artifacts:
- output/ai_chat_eval/db_wave5_smoke_20260909/r3_live_20260909T161924.json
- output/ai_chat_eval/db_wave5_regressions_20260909/r3_live_20260909T161930.json
- output/ai_chat_eval/publish_readiness_wave5_20260909/r3_publish_readiness_vn-financial-reports-r2-combined-wave2-20260813-v3_20260909T091853Z.json
- output/ai_chat_eval/r3_source_review_proposals/ALL401_after_wave5_20260909/readiness.json

Backend remains on port 8001 with B.AI semantic planning explicitly disabled;
frontend is on port 5173. Raw source exports and DB dumps remain out of Git.
