# Requested R3 all-company run and publication review

Review date: 2026-09-09

Scope: runtime artifacts and read-only database verification of the already-reviewed graph selection. No manual source review or B.AI was used.

## Execution history

1. The requested dry-run completed with exit 0: 401 unique companies, active 238 relations across 32 tickers, eligible 277 across 37 tickers, unpublished delta 39 relations across 5 tickers, and zero automatic approvals.
2. The first publication attempt failed closed with exit 1 because the queue reader left the reused connection in READ ONLY mode. No activation occurred.
3. The immediate retry stopped at import time with an `IndentationError`. Python did not reach database execution and no activation occurred.
4. After the transaction-local read-only fix and syntax/test verification, the guarded retry completed with exit 0 and activated `r3-all401-reviewed-20260909-v4`.

## Final runtime evidence

- Artifact: `output/ai_chat_eval/r3_all_company_pipeline/requested_publish_verified_retry_20260909/pipeline.json`
- Artifact SHA-256: `f82786935d2b2bc6ae8dd9be00ccdda9f6c091f7aa2fce2f082b606c679477d3`
- Inventory: 401 companies; zero failed states and zero automatic approvals.
- Active and eligible: 277 relations, 61 complete reviewed relation sets, 37 tickers.
- Eligible but unpublished delta: 0 relations and 0 tickers.
- Release preview status: `activated`.
- Selection fingerprint: `sha256:aaf1caf983661a7b58de459935d3660a5dcac54dc3b2cfc0e114d322eed3230d`.
- Preview manifest SHA-256: `9f6b28c817198203ac71494f490edb51445cba50d904e95c841cffea2f4fc493`.
- Immutable release fingerprint: `sha256:38a4454b3878f2b2ca51ca5155f49e543a4cc387a87636ad5f1c8e8908305380`.

The selection exactly matches the approved publish-only manifest `evaluation/graph/r3_all401_publish_only_manifest_20260909_v4.json`, which passed canonical self-hash validation before execution.

## Database verification

- `r3-all401-reviewed-20260909-v4` is the sole active release: 277 relations, 61 relation sets, 37 tickers.
- `r3-all401-reviewed-20260909-v3` is retired.
- Relation candidates remain 14,632 rows with content hash `0227641266ce0b2527451bd36c9a9b62`.
- Relation-set coverage remains 2,154 rows with content hash `22b5f61f77da499e13a1ae9906995def`.

## Final verdict

Publication succeeded for the complete pinned set of 277 relations that were already accepted, graph-eligible, and covered by complete reviewed relation sets. The previous active 238-relation release was replaced atomically; the approved delta of 39 relations is now active. No candidate or coverage content was modified, and no proposal draft received automatic approval.

This is not a claim that all 401 companies are fully reviewed or published. The wider workflow still contains pending, conflict, and reconciliation states. The source snapshot also has no active embedding-index id; this remains a chatbot capability warning, not a failure of the verified graph release.
