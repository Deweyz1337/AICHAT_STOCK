# R3 remaining-group processing

Scope: local evaluation DB, 401 tickers / 1,103 active source versions.
Starting release: r3-db-reviewed-wave5-20260909-v1, 119 relations / 15 tickers.
Code and tests: Luna high after confirmed Spark quota exhaustion.

## Work by root cause, not repeated ticker batches

| Group | Required work | Completion evidence |
|---|---|---|
| Identity conflicts | Separate spelling normalization from entity collisions; compare source-local names and identifiers; preserve existing reviewed entities | Exact candidate/entity/source proof and an audited correction or a recorded conflict |
| Temporal evidence | Read the actual disclosure pages, including continued pages and written-out dates; distinguish report date from publication date | Source-stated publication date, correct issuer and period, resolving chunk IDs |
| Roster boundaries | Follow adjacent chunks within the same source; prove both start and end, preserve per-row evidence | Closed roster, exact cardinality and source-to-candidate match |
| Role dates | Verify appointment/departure dates against each person, independently of publication time | Explicit valid-from/valid-to proof and correct date-filtered answers |
| Governance scope | Separate executive rosters from combined board/accountant/pay tables | Supported predicate and role scope; do not approve an ambiguous whole table |
| Stale candidates | Reconcile retained pending rows with current extraction without erasing review history | Audited pending-only corrections; reviewed/rejected decisions remain protected |
| Rights/review gates | Apply local-development-only permission only to the source sets actually verified | Append-only gate records, dry-run validation, immutable release |

Blocker counts from the previous proposal tool overlap: one source or relation
set can trigger multiple checks. They are not counts of unique companies and
must not be added together. The new review queue assigns one primary group per
case and retains all secondary blockers.

## Durable processing rules

1. A case is a source version, predicate and reporting period, not an entire
   company. A ticker may have published and unresolved cases at the same time.
2. Record an input fingerprint from source and candidate evidence with every
   decision. Do not use timestamps alone to decide whether work is new.
3. Distinguish unreviewed, actionable, deferred, ready for approval and applied.
   A draft proposal is never equivalent to reviewer approval.
4. Keep an unchanged deferred case out of the active work list, but visible in
   the report with a reason and the evidence needed to unblock it.
5. Reopen a deferred case when the relevant evidence fingerprint changes.
6. Skip applied cases using current DB review state; do not infer application
   from a filename or an old output folder.
7. Preserve older outputs and append decisions. Never clear a folder of prior
   proofs merely to prevent stale drafts from reappearing.
8. Publish only validated eligible sets; rerun source-grounded chat checks and
   record the release ID before marking publication complete.

## Previously reviewed cases requiring recorded dispositions

- CHP annual 2025 executive proposal: the heading combines Ban Tong Giam Doc
  and Ke Toan Truong; do not re-offer the four-person set as newly verified.
- VID annual 2024 executive proposal: the same combined-heading issue; the
  three-person proposal needs predicate/scope reconciliation.
- MHC annual 2024 executive proposal: includes a board chair/legal
  representative with no executive title. Its separately verified board is
  already published; the executive set remains unresolved.

These are internal data-model/review tasks, not evidence that their companies
have no source data. TDW and AGG explicitly list the accountant within Ban Dieu
Hanh and were reviewed under that distinct source scope.

## Current implementation assignments

- Source proposal tool: bounded disclosure context, literal-date variants and
  corroborated issuer abbreviations; retain wrong-period and remuneration guards.
- Candidate reconciliation audit and durable queue: deterministic case IDs,
  fingerprints, primary groups, persisted dispositions and reopen behavior.
- Multi-chunk/date-bearing audit: ordered same-version source proof, closed
  boundaries and per-person temporal checks.

This document is a work checkpoint, not a claim that the remaining groups have
already been repaired or published.

## Baseline classification without double counting

The previous run contains 1,100 source-version blocker records. Assigning one
primary cause per record gives this initial prioritization (not company counts):

| Primary cause | Source-version records |
|---|---:|
| Disclosure/temporal evidence | 556 |
| Identity warnings, including inconsistent tax-code signals | 332 |
| Candidate/source or coverage reconciliation | 114 |
| Roster structure/boundaries | 56 |
| Issuer-name/ticker matching | 34 |
| Person role dates | 5 |
| Governance scope | 3 |
| Total | 1,100 |

Priority used: explicit identity warning, then disclosure/period evidence,
issuer matching, candidate reconciliation, role dates, governance, and remaining
roster structure. Secondary blockers are retained. The small date/governance
counts do not mean those are the only affected groups; higher-priority causes
can occur on the same source. These are diagnostic signals, not final proof
that an issuer identity or date is wrong. The durable relation-set queue may
have different totals because its unit is version + predicate + period.

## Identity-warning triage: identifier history is not automatically a conflict

Main inspected the actual source text for AAA, ADG and BHN. BHN explicitly
states historical business registration 0103025268 (issued 2008-06-16) followed
by enterprise registration amendment 7 with number 0101376672 (2025-08-01).
Both appear in the same paragraph of chunk
66ff78b76b01fdcccc876dee969827e0af1e5cfa95091a37ac883c16df802b36,
and are repeated in chunk
b3149bd8827c16decfa8393c2205fc0762eaf3843467ae3eac7707ce2b5cc5ef.
This supports an explicit historical-identifier mapping review, not a blanket
failure because two metadata tax_code values differ. No metadata was changed.

AAA's 0403000550 is labelled a historical registration number, while its Q1
cover explicitly labels 0800373586 as MST. The precise relationship needs
additional source proof. ADG's two registration-number variants were not
resolved by the inspected text and remain a conflict to investigate. Never
generalize the supported BHN history mapping to all tax-code warnings.

## Recorded governance dispositions and queue verification

Five reviewed whole-table proposals now have durable dispositions in
evaluation/graph/r3_review_dispositions.json: CHP, MHC, VID, DLG and SVT.
DLG's executive-heading table includes a finance/accounting department head;
SVT's heading combines executives and chief accountant. As with the three
earlier cases, these need source-scoped candidate/predicate reconciliation,
not repeated approval attempts on the same unchanged table.

The registry contains exact case IDs and evidence fingerprints, review reasons,
expected DB state, next actions and reopening conditions. It does not change
source data or mark a relation accepted/rejected in the knowledge database.

The first full queue build contained 2,156 version/predicate/period cases:
29 accepted sets were recognized from the current DB and 2,127 required work.
After recording five dispositions, the rerun retains all 2,156 cases, excludes
the same 29 accepted sets and the five unchanged deferred cases from the active
list, leaving 2,122 active cases. The deferred cases remain visible with their
reasons. These are relation-set counts, not company or source-version counts.

Evidence: output/ai_chat_eval/r3_review_queue/baseline_20260909.json and
output/ai_chat_eval/r3_review_queue/with_dispositions_20260909.json.

## Repeat-run verification and current work queue

The fresh-proposal-directory replay and subsequent current-DB gate check both
retain 2,156 cases, with 2,122 actionable and 34 excluded from repeat work.
Evidence: output/ai_chat_eval/r3_review_queue/fresh_proposals_repeatcheck_20260909.json
and output/ai_chat_eval/r3_review_queue/live_gates_verified_20260909.json.
The latter run covers all 401 tickers and 14,632 stored candidates.

| Primary group | Actionable relation sets |
|---|---:|
| Disclosure / temporal evidence | 1,147 |
| Identity conflict signals | 649 |
| Roster boundaries | 274 |
| Person role dates | 29 |
| Stale candidates | 15 |
| Manual review | 6 |
| Governance scope | 2 |
| Total | 2,122 |

These are mutually exclusive primary assignments, not company counts or proof
that every signal is a confirmed defect. Secondary blockers remain attached.
The five deferred governance cases are additional internal reconciliation work,
not discarded cases. Their registry entries specify why and when to reopen.
Audit-input files currently supply provenance only; the queue does not yet
merge every signal from the separate multi-chunk and reconciliation audits.

Standalone verification passed 57 tests across the queue, source proposals,
multi-chunk proposals and smoke-catalog validation. This does not substitute
for Django integration tests or live chatbot checks.
The subsequent complete ai_chat + ai_knowledge SQLite suite passed 819 tests
with 3 skips (816 executed successfully). The initial role-date fixture
failure was corrected before this successful rerun.

## Publication checkpoint

Active release r3-group-temporal-issuer-20260909-v1 contains 130 relations,
130 entities and 130 evidence records across 29 reviewed sets and 18 tickers.
HRC, MSB and VPD were added using source-reviewed plans in
evaluation/graph/r3_group_temporal_issuer_20260909/.
Publication of these sets does not mean all source periods or all 401 companies
are complete. After restarting the backend with the issuer-subject fix, all
three live smoke cases (HRC, MSB and VPD) answer through R3 with full state and
evidence. The exact TNEX-of-MSB ownership question is unchanged. Evidence:
output/ai_chat_eval/r3_group_fixes_subject_verified_20260909/r3_live_20260909T170054.json.
B.AI remains disabled and has not been tested in this checkpoint.

## Economical batch execution adopted

Use deterministic local DB/scripts for discovery, grouping, exact matching and
repeat checks. Reuse existing audit artifacts; do not launch another corpus
scan or model review unless the relevant source, candidate state or policy
changed. Apply one verified root-cause correction across its eligible batch.
Use Luna high for necessary code/tests and bounded ambiguous-source review;
do not repeatedly dispatch agents to inspect unchanged cases. Keep B.AI off.
Run focused tests while iterating and the full relevant suite at integration
boundaries. These rules reduce duplicate work, not the source-review gates.

The first batch under this workflow filled missing role dates in 279 pending
candidates, appending 297 field-level correction records. The frozen plan was
sha256:018ce89059b60b2ea3ee1e7717ce9a67452900c874dc749bc0d6a89546a681be
under policy r3-role-date-reconciliation-v2-lock-and-scope-guards.
Preflight and writes occur within one transaction with row locks; tenant,
corpus, identity, extraction and source evidence must still match the plan.
No reviewed status, canonical entity, source publication date or release was
changed. This is candidate repair, not approval or new publication.

Evidence:
- output/ai_chat_eval/r3_role_date_reconciliation/guarded_economy_20260909.json
- output/ai_chat_eval/r3_role_date_reconciliation/after_economy_apply_20260909.json

The post-apply all-401 scan inspected the same 9,443 role candidates and proposed
zero remaining corrections under this rule. Thus the batch does not reappear
as new work on a repeat run. Conflicting dates and ambiguous rows remain outside
the automatic correction scope. Main reran all nine focused role-date tests
successfully; the worker's integration run reported 821 tests, 3 skipped.
