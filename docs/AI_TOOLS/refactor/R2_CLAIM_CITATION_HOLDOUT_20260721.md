# R2.5 claim/citation untouched holdout v1

> Date: 2026-07-21  
> Status: one-shot holdout passed; safe-link mechanism passed; compliance pending  
> Serving: disabled

## Reservation

The holdout was reserved before source review, label creation, ingestion,
embedding or retrieval. It is document-disjoint from claim/citation development
and both consumed retrieval holdouts:

| Ticker | Sector | Period | Pages | Chunks |
|---|---|---|---:|---:|
| CTG | Banking | 2025 | 88 | 88 |
| FRT | Retail | 2025 | 46 | 46 |
| DPM | Fertilizer and chemicals | 2025 | 50 | 50 |

The isolated corpus is `vn100-r2-claim-citation-holdout-v1`, containing 184
page-aware chunks. It is not merged with development or any serving corpus.

## Source audit

All Markdown documents pass UTF-8, immutable SHA-256, contiguous page-marker
and metadata checks. Primary PDFs were verified by hash and visually sampled at
cover, main financial statement and material-note pages:

- CTG: pages 1, 14 and 60;
- FRT: pages 1, 11 and 37;
- DPM: pages 1, 11 and 26.

The sampled values and table structure match the prepared Markdown. This is a
sampled source audit for retrieval/citation eligibility, not a complete
character-by-character transcription certification.

## Sealed labels and gate

The set has 12 cases: nine positive exact extracts and three negative claims
where one numeric digit is changed. It covers main statements, notes, continued
tables and tables whose units/header context are separate from the target row.

The frozen candidate is `exact-extract-claim-verifier/v1` over the already
passed vector-primary/lexical-agreement retrieval candidate. It may pass only
when all of these are true:

- status accuracy = 1.0;
- retrieval support recall = 1.0;
- citation precision = 1.0;
- citation completeness = 1.0;
- false verified, fabricated quote, scope violation and citation-page mismatch
  all equal zero;
- exactly one evaluation run is used.

The verifier remains raw exact-match only. No semantic entailment or LLM
verification is introduced for this test.

## Result

The frozen BGE-M3 worker completed 184/184 vectors in 1,023.059 seconds
(0.18 chunks/second). The sealed holdout was then opened exactly once and
passed every pre-declared gate:

| Metric | Result |
|---|---:|
| Status accuracy | 1.000000 |
| Retrieval support recall | 1.000000 |
| Citation precision | 1.000000 |
| Citation completeness | 1.000000 |
| False verified | 0 |
| Fabricated quote | 0 |
| Scope violation | 0 |
| Citation-page mismatch | 0 |
| Pipeline latency p50 / p95, excluding query embedding | 74.146 / 109.936 ms |
| Batch query embedding | 7.073 s |

The immutable result is
`output/ai_knowledge_eval/claim_citation_holdout_v1_20260721.json`, SHA-256
`42ceaebec3dd969c02a6741e4f9de696d0b10e4b0b7bd87f6274450677edcc56`.
The holdout is now consumed and must not be rerun or used for tuning.

This closes the exact-extract retrieval/citation quality gate. The separate
safe-link policy mechanism has also passed its fail-closed test, but it does
not activate Chat: all current sources remain rights-pending and
`answer_acceptance=pending`; therefore zero real source links are available.
Compliance/Data approval, an authorized source controller and user-visible
anchor usability testing remain required. See
[`R2_SOURCE_LINK_ACL_GATE_20260721.md`](R2_SOURCE_LINK_ACL_GATE_20260721.md).
