# R4 foundation implementation review

Date: 2026-10-05, Asia/Saigon. Lead: Sol; coding/test owners: gpt-6-luna, reasoning max, each dispatched with fork_turns=none. Fast remains unverified because the tools do not expose actual service tier. This report covers additive foundation work and P2-01 pure guards, not full R4 acceptance.

## Result and boundary

The request, hash/idempotency helper, hard budget, bounded DAG plan, run state/cancellation and checkpoint metadata contracts now have implementation, wire schema, synthetic fixtures and independent tests. The default retrieve-to-finalize plan allocates one LLM call in total. Finalization reserve is a portion of that call/token cap, not another required synthesizer. Optional extra calls share the same job cap. No provider is called by these modules.

P2-01 adds owner/epoch/expiry lease descriptions and internal-credit cost reconciliation. These guards cannot create a durable lease, authorize a source, prove a complete attempt set, publish or apply a settlement/refund. Unknown/in-flight attempts retain a positive allowance hold and have actual_cost=None. Refund is absent until the attempt set is explicitly closed and fully resolved.

P0 and P1 remain partial: evidence/reference/admission, findings/artifact/events/API envelope, current source authorization and fixture evidence port are not implemented. Checkpoints contain identity, completed steps and counters only. P2 storage/outbox/recovery/concurrency, P3 evidence/model pipeline and P4–P6 remain unaccepted. No migration, knowledge write, ingest, publication, service restart, capability/catalog change, .env change, commit or push was performed by the R4 agents.

## Independent review fixes

1. Step constructors initially accepted an empty obligation tuple; the implementation now rejects it as required by the ADR.
2. Python datetime parsing initially accepted compact ISO and other syntax outside the wire contract. Wire input now requires RFC3339 with an offset and at most six fractional digits; serialization uses UTC.
3. A direct aware datetime comparison can compare local wall clocks across a DST fold. All foundation deadlines now compare UTC instants; lease guards do the same. The New York regression uses a 05:45Z deadline and 06:15Z current instant even though the local clock reads 01:45 and 01:15 respectively.
4. A year-1 positive-offset datetime can underflow when serialized in UTC. Constructors/policy inputs now reject an unrepresentable UTC instant with a domain error.
5. Internal cost arithmetic uses a separate bounded Decimal context. The policy accepts exact millionths up to 1e12 internal credits and up to 128 attempts; it never rounds an invalid amount into validity or inherits a caller's low precision. This remains simulated policy, not approved pricing.

## Test integrity and retained failures

The first independent foundation run (`foundation_tests_lead_001.log`) failed with three failures and one error. Lead review identified test construction errors separately from implementation bugs. The fixture path pointed to backend instead of repository root; the alleged missing-root fixture accidentally assigned both roots to retrieval; the alleged reserve-overflow fixture budgeted two calls for exactly two calls; the cancel-only fixture also had a stale checkpoint epoch. Tests were corrected to isolate the intended invalid conditions while retaining their rejection expectations.

Further test review moved an invalid constructor into its assertion, changed a purportedly invalid directional request to use two entities (one entity with a valid horizon is valid intent), and normalized the valid wire bundle to the ADR's UTC output. The bundle pins the actual canonical request hash across plan/run/checkpoint. These changes follow the written contract; no evidence gold, financial facts or policy expected output was relaxed. The original failure log is retained.

The first coexistence harness (`coexistence_regression_lead_001.log`) had four errors because its empty Django app registry could not import the existing knowledge models. The corrected harness registers the existing auth/contenttypes/ai_chat/ai_knowledge/clawdata apps and keeps DATABASES={} with no database setup. The second run passed 71/71; no aiagents module was imported. No existing regression file was edited.

The first combined run (`research_tests_lead_003.log`) found two failing type negatives because a test helper converted raw int/float inputs to Decimal before passing them to the constructor. The test owner changed the helper to preserve incorrect types and added direct bool/string rejection. The invalid-cost expectations remained unchanged; the failure log is retained.

## Reproduce and evidence

From `D:/VSCode/AICHAT_STOCK/backend`, use the repo Python runtime:

```powershell
..\.venv\Scripts\python.exe -m unittest ai_chat.tests_research_contracts ai_chat.tests_research_lifecycle ai_chat.tests_research_execution -v
```

The intermediate foundation run `foundation_tests_lead_002.log` passed 26/26 before extra temporal regression and P2 acceptance. Final lead run `research_tests_lead_final.log` passes 41/41 (27 foundation, 14 P2-01), including the 100-edge lifecycle matrix, RFC3339 shape/domain distinction, DST folds, UTC underflow, unknown-cost hold and exact six-decimal accounting under caller precision 2. Final protected comparison is 19/19 in `protected_check_final.json`. Additional evidence and remaining work are in [status](R4_PARALLEL_STATUS_20261005.md).

Protected baseline checks at start and after foundation review matched 19/19. A concurrent G2 financial-snapshot diff appeared in application/factory.py outside R4 ownership; R4 agents did not edit or revert it. This review does not certify all concurrent R3 changes or G2 readiness.

Next: fill missing P0/P1 evidence and authorization contracts, then P2-02 additive storage according to [persistence tickets](R4_P2_PERSISTENCE_TICKETS_20261005.md). PostgreSQL/Redis recovery and concurrency must use an isolated test environment; pure/SQLite/mock tests cannot satisfy that gate.
