# R3 all-company pipeline review

Review date: 2026-09-09

Branch: `r3-all-company-pipeline`

Scope: orchestration code and automated runtime evidence only; no manual company/source audit.

## Verified evidence

- DB baseline: 14,632 candidates, hash `0227641266ce0b2527451bd36c9a9b62`; 2,154 coverage rows, hash `22b5f61f77da499e13a1ae9906995def`.
- Main dry-run and replay both exited 0 with 401 companies, active 238 relations / 32 tickers, eligible 277 / 37, unpublished delta 39 / 5, zero automatic approvals and zero failed companies.
- Candidate and coverage hashes remained exactly unchanged after both runs.
- Frozen script SHA-256: `3455124e5084d366e7abca5b25211b5afa78f3ab8144089918a4aea5fdc296e1`.
- Test evidence: 843 Django and 122 script tests reported passing; reviewer independently reran the final 17 core plus 9 runtime orchestrator tests successfully.

## Verdict

Approved for checkpoint commit. Read-only dry-run/replay and the guarded
apply/publish orchestration code pass review. The final patch preserves the
terminal action journal across repeated replays and compares the activated
IDs and immutable release manifest inside the transaction before commit.
No company/source approval or B.AI is involved.

## Acceptance matrix

| Requirement | Verdict |
|---|---|
| Default dry-run; no action execution | Pass |
| Exact 401-company and corpus/tenant scope | Pass |
| Publication and completeness as separate axes | Pass for relation/ticker output |
| Expected active, eligible, and delta counts | Pass |
| Dry-run/replay DB nonmutation | Pass |
| Zero automatic approvals; no B.AI/network/production DB | Pass |
| Apply/publish separation and manifest/hash guards | Pass |
| Durable repeated action replay | Pass |
| Atomic activated-selection comparison before commit | Pass |
| Exact set counts and blocker provenance | Declared reporting limitation |
| Valid approved mutation manifest | Not supplied; no mutation currently authorized |

No additional all-401 data or source review is required for code review.
