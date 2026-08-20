# R1 v2 Evaluator — r1-v2-eval-118d310950

- Generated: `2026-07-18T11:44:06.623989+00:00`
- Endpoint: `http://127.0.0.1:18001`
- Data: real CLAW reads via VPS PostgreSQL tunnel

## Summary

- Route cases: **8/8**
- Route accuracy: **100.00%**
- Hard-zero forbidden payload: **PASS**
- Cleanup: **pass**; empty after cleanup: **True**
- Evaluator gate: **PASS**

## Route results

| Case | Pass | Capability | State | Claims | Evidence | Failures |
|---|---:|---|---|---:|---:|---|
| `stable_education` | PASS | `stable_education` | `full` | `0` | `0` | — |
| `financial_fact` | PASS | `financial_fact` | `full` | `1` | `1` | — |
| `financial_ratio` | PASS | `financial_ratio` | `full` | `1` | `1` | — |
| `cash_flow` | PASS | `cash_flow` | `full` | `1` | `1` | — |
| `comparison` | PASS | `comparison` | `full` | `2` | `2` | — |
| `market_technical` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `screener` | PASS | `screener` | `full` | `10` | `1` | — |
| `factor_ic` | PASS | `factor_ic` | `full` | `5` | `1` | — |

## Scope note

This evaluator validates target v2 AnswerState/claims/evidence semantics for one internal Vietnamese route stratum. It does not replace the required multi-persona/locale holdout evaluator, Nginx failure tests, load/2× burst tests, frontend accessibility checks, or release-owner approvals.

## Safety

- Only turn/conversation IDs created by this run are deleted.
- Legacy Chat/Agents tables are not touched.
- `AI_CHAT_V2_ENABLED` is required only in the local test process.
