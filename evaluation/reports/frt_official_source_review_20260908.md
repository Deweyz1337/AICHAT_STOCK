# FRT official source follow-up — 2026-09-08

The source checker now enforces the expected local DB endpoint and a five-second
database connection timeout. The earlier long wait was a DB timeout while
Docker was stopped, not a PDF download failure. Docker was restarted and the
comparison completed successfully.

## Official references and byte comparison

The Vietnamese official IR financial-statement listing gives 2026-04-28 for
both Q1 reports. Page 1 of the official consolidated PDF explicitly states that
both separate and consolidated statements were published on that date.

| Source | SHA-256 |
|---|---|
| Stored FRT Q1 source | 3a873fd6eab413d066ab2f4f1817b28a5f67c96823bf3a72405b04f04bc12bbc |
| Official separate PDF | 772a30c50e6f50588ad1b9cd60a7944b32baa0e47cb2a46f052ebfa40bfd0d63 |
| Official consolidated PDF | df1b442e39e378a7de9c5906dbe9533cc529dbab7a354eb61112705c04e34160 |

URLs and comparison output are recorded in
`evaluation/graph/frt_q1_official_sources_20260908.json` and
`evaluation/reports/frt_source_hash_check_20260908.json`.

Visual inspection of page 3 confirms each PDF's respective separate/consolidated
cover. Page 4 of both has the same five board members and four executives,
including Nguyen Anh Nguyen's appointment on 2026-03-02, matching the stored
roster chunk. Company-only narrative on this page therefore does not establish
misclassification of the stored source. This corrects the earlier scope concern.

Different binary hashes do not prove different substantive content; signing,
compression or other PDF transformations can change bytes. No transformation
provenance has been established here. The available handoff download contains
only the PostgreSQL dump and README, not the original PDF with the stored hash.
Neither metadata nor gates were rewritten to claim a byte-identical match.

## Remaining source dependency

To finish exact-source verification, locate the original stored-hash PDF or its
ingestion provenance mapping. Alternatively, a governed ingestion of the
official binary would create a new source version and require migration of
evidence through the normal review process; it must not overwrite the existing
published version in place.

## Parser work

Code and tests for VHC blank-column financial tables were delegated to Luna high
as requested. The first full suite passed (766 total, 763 passed, three skipped),
but live pilot verification found two new BMP movement-label false positives.
They were returned to Luna for stricter inferred-name handling before acceptance.

Final Luna high revision requires explicit legal-entity naming evidence for
inferred unlabeled organization columns. Named-header abbreviation behavior is
preserved. Final live dry-run: 842 candidates, zero errors; VHC has one correct
Mai Thien Thanh associate, BMP has 45 candidates (the previous OCR garbage
`\\\\ S \\ G D Z Z` is also removed), and PNJ remains at zero.
This is not a claim of full precision review or complete recall.

Final full suite: 768 tests total, 765 passed, three skipped. No corpus staging,
gate acceptance or graph publication was performed in this follow-up.
