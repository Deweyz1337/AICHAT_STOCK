# R4 P2: persistence and recovery tickets

Date: 2026-10-05, Asia/Saigon. Owner: R4 lead. Status: P2-01 pure interface implemented and locally accepted (14 independent synthetic tests); P2-02–P2-05 remain design backlog. Persistence/recovery are not implemented or accepted. R4 remains unavailable.

The foundation ADR covers pure counters, DAGs and transitions. These objects cannot authorize source reads, reserve money, fence a worker or publish. Complete the missing P0/P1 evidence and authority contracts before promoting a repository to a runnable pipeline. P2 may progress on additive storage independently of graph readiness, but graph evidence retains the R3 gate.

## Decisions before the first migration

- Use PostgreSQL for the run, reservation, attempts, checkpoints, outbox, event and publication records in one transactional owner. Redis/Celery is delivery only. A checkpoint acknowledgement means its required inputs, outputs and usage references are durable together.
- Each operation takes a server-derived tenant/principal scope and branch `research`. Tenant/principal/idempotency key/branch uniqueness does not authorize a different request. Compare canonical request hash on duplicates before returning anything. Job IDs alone never grant access.
- Persist source/policy/validator versions separately from their current authorization epochs. Recheck current rights on paid I/O, evidence admission, resume, publish and artifact read. No unrestricted source rights can be reconstructed from an old request snapshot.
- Lease tokens bind run ID, plan version, lease epoch, authorization epoch, policy epoch, cancellation epoch and expiry. A scheduler increments the fencing epoch when acquiring/replacing a lease. Renewal is a scheduler operation with CAS; workers cannot revive an expired lease. Every effect uses the current token.
- Request cancellation increments cancellation epoch once. It blocks new paid I/O and publication immediately; provider calls already in flight still require usage reconciliation. `cancel_requested` and terminal `cancelled` stay distinct.
- Publication and settlement each have one durable business identity per run, with unique constraints and fenced transactional insertion. Provider invocation itself is at least once or unknown after a crash; do not advertise exactly-once provider calls.
- Reserve the full bounded worst-case allowance under a versioned internal policy; do not introduce real prices while economics approval is pending. Tokens/calls/time remain hard caps. A cost amount uses Decimal and an explicit currency/policy snapshot.
- A provider attempt is prepared durably before I/O. Mark outcome `not_sent | in_flight | confirmed | unknown`; unknown leaves tokens/cost unresolved and the bounded allowance held. Safe retries consume a new attempt identity and additional allowance unless provider-supported reconciliation proves the old outcome.
- Reconciliation determines confirmed charge plus unresolved hold. Refund only unspent allowance with no unresolved attempt. A cancelled/failed/expired execution may still have pending financial reconciliation. Neither unknown cost nor absent usage becomes zero.
- Run completion and answer sufficiency are independent. Publish only immutable validated artifacts from a closed accepted-evidence snapshot. Runtime events expose stage/state/gaps, never factual model drafts or chain-of-thought.

## Ownership and ordered tickets

| Ticket | New-file ownership | Contract and acceptance |
|---|---|---|
| P2-01 authority/economics domain | Luna coder: `domain/research_execution.py`; Luna test writer: `tests_research_execution.py`; lead: ADR review | Immutable scope/lease/provider-outcome/reservation records, epoch and expiry guards, Decimal reserve/settle/refund invariants; no storage guarantees claimed |
| P2-02 storage | Luna coder: new research model module and additive migration; lead owns any narrow `models.py` registration | Run, StepAttempt, Checkpoint, Outbox, Event, Reservation, Usage and Artifact; constraints and indexes reviewed before a migration runs |
| P2-03 repository | Luna coder: `infrastructure/research_repository.py`; independent tests: `tests_research_repository.py` | Atomic admission+reserve+outbox; duplicate/conflict and pending quota race; owner-scoped reads; CAS lease/cancel/checkpoint/publication/settlement |
| P2-04 dispatch/recovery | Luna coder: new research scheduler/outbox transport modules; tests separately owned | Redelivery dedup, heartbeat expiry, bounded scheduler retries, DLQ with safe error codes, sweeper and reconciliation; no private ChatService calls |
| P2-05 fault/concurrency acceptance | Independent Luna tests; lead integrates/reviews output evidence | PostgreSQL/Redis isolated fixtures; crashes across DB/queue/provider/checkpoint/publish/settle boundaries; only after this gate may P2 be declared ready |

All shared-file integration tickets require a fresh protected-baseline check and a narrow diff. No existing `.env`, G2 settings, service restart, knowledge migration, ingestion, index, source publication or Trading Agents import belongs to these tickets. Do not commit existing R3 changes with R4.

## Required crash tests

| Failure boundary | Durable invariant |
|---|---|
| Before admission commit | No run, reservation or dispatch event survives |
| After admission commit, before dispatch | Outbox retains dispatch work; sweeper can enqueue it |
| Broker ack missing | Redelivery does not create a second active attempt/lease/publication |
| After attempt intent, before provider | Intent alone does not certify zero charge; outcome remains safe for reconciliation |
| Provider timeout or worker loss during I/O | Outcome is unknown, hold remains; retry cannot overrun hard caps |
| After usage/output, before checkpoint | Resume uses atomic durable receipt or reconciles the attempt; no invented evidence |
| Lease replacement/cancel/right revocation | Old worker cannot perform new paid reads, accept evidence, checkpoint or publish |
| After artifact insert, before client response | Retry returns the same authorized immutable artifact |
| Settlement race or crash | Unique settlement identity; ledger balances and pending hold converge |
| Event loss/reconnect | Owner-scoped snapshot plus monotone events converge without leaking drafts |

Measure queue wait, worker time, end-to-end time and cost separately. Standard-library or SQLite tests certify only local invariants. A database migration dry run, mocked queue or fixture provider does not establish runtime recovery or concurrent readiness.

## P2-01 reviewed pure interface

This ticket can follow the foundation review without a database or source. It certifies only the invariants below; it does not create an execution lease in storage or charge money. All records are frozen; constructors validate exact documented types. Use the foundation `ResearchContractError` and standard library only. No wire parser/schema is required for this internal ticket.

`ResearchAuthority(tenant_id: str, principal_id: str, authorization_epoch: int, policy_epoch: int, allowed: bool)`: IDs use foundation nonblank/no-surrounding-whitespace/128-char constraints; epochs are strict nonnegative ints; allowed is strict bool. The caller supplies current server-derived authority, never client acceptance labels.

`ResearchExecutionLease(run_id: str, request_hash: str, plan_version: int, tenant_id: str, principal_id: str, lease_epoch: int, authorization_epoch: int, policy_epoch: int, cancellation_epoch: int, valid_until: datetime)`: IDs/hash/version use foundation constraints; lease_epoch positive, other epochs nonnegative; valid_until aware. This is a token description, not proof that a token was committed.

`validate_execution_lease(lease, run, plan, authority, *, now, current_lease_epoch, operation) -> None`:

- Reject wrong dataclass/aware-time/bool-int types before comparisons. `operation` is `paid_io | admit_evidence | resume | publish`; current_lease_epoch is positive.
- Require current authority allowed, exact tenant/principal and authorization/policy epoch match, lease epoch equal to current DB epoch, and `now < valid_until <= plan.budget.deadline` with now before job deadline.
- Require lease/run/plan request hashes and plan versions agree, run ID match, current cancellation epoch match, and nonterminal/non-cancel-requested run.
- paid_io/admit_evidence require running; resume permits queued/running; publish requires publishing. Run state and answer sufficiency do not certify source admission/publication acceptance.
- Error codes: general `invalid_execution`; identity `lease_mismatch`; authority `authorization_changed`; replacement `stale_lease`; expiry `lease_expired`; use foundation `deadline_exceeded`, `terminal_run`, `cancellation_requested`, `stale_cancellation_epoch`, `invalid_transition` where applicable. Test one violating condition at a time; precedence among multiple violations is not a public promise.

`ResearchReservation(reservation_id: str, run_id: str, amount: Decimal, currency: str = 'internal_credit', policy_version: str = 'r4-internal-credit-simulation/v1')`: IDs as above, amount strictly positive and finite Decimal; currency/policy exactly these internal simulation values. No floats/coercion or approved real pricing is introduced.

`ResearchAttemptCost(attempt_id: str, allowance: Decimal, outcome: str, actual_cost: Decimal | None = None)`: ID as above, allowance positive finite Decimal, outcome `not_sent | in_flight | confirmed | unknown`. For not_sent actual_cost must explicitly be Decimal zero, meaning a separately certified non-dispatch (an intent row alone cannot certify this). confirmed requires a finite nonnegative Decimal no greater than allowance, including explicit zero. in_flight/unknown require actual_cost=None; zero is forbidden for either unresolved outcome. This ticket represents cost resolution only, not provider response content or token accounting.

`ResearchCostReconciliation(reservation_id: str, confirmed_charge: Decimal, pending_hold: Decimal, refundable_amount: Decimal | None, settlement_ready: bool)`: validate IDs, strict bool and finite nonnegative Decimal amounts; ready requires pending_hold=0 and a non-null refund; not ready requires refundable_amount=None. These fields describe a calculation, not an applied settlement/refund event.

`reconcile_costs(reservation, attempts: tuple[ResearchAttemptCost, ...], *, attempt_set_closed: bool) -> ResearchCostReconciliation`:

- Reject wrong types, mutable collections, duplicate attempt IDs and total attempt allowances above reservation amount. Do not silently deduplicate attempts, round floats or treat absent usage as zero.
- confirmed_charge sums actual confirmed and certified not_sent costs. pending_hold sums full allowances for in_flight/unknown.
- settlement_ready only when the attempt set is explicitly closed and no unresolved attempt exists. Only then set refundable_amount = reservation.amount - confirmed_charge; otherwise null, even if some amount is unallocated.
- Cancelling/failing/expiring a job never erases confirmed charges or unresolved holds. The transaction owner later proves the attempt set is complete, records a unique fenced settlement and applies the computed refund.
- Error codes: `invalid_cost`, `duplicate_attempt`, `reservation_exceeded`. Money resolution never changes token/call caps; provider attempts still pass foundation budget accounting and P2 repository admission.

Independent acceptance includes swapped tenant/principal/hash/plan/run/epochs, all four operation stages, stale/expired/equal-deadline/cancelled leases, zero/negative/nonfinite/float/bool money, duplicate attempts, unknown-as-zero, over-reservation, incomplete attempt sets, full/partial consumption and cancellation-preserved charge/hold. No P2 readiness claim follows from these pure tests.

Money policy clarification for this simulation version: every Decimal amount must be exactly representable in millionths of an internal credit, at most `1000000000000` credits. Do not round to make a value valid; extra nonzero fractional precision is rejected. At most 128 attempts may appear in one reconciliation. Arithmetic uses an explicit local Decimal context with sufficient precision for these bounds, independent of the caller's mutable global context. Test a caller context of precision 2 with six-decimal charges to ensure charge/hold/refund remain exact. This bound is an internal test policy, not product pricing or an entitlement.

## Environment evidence

The existing project `.venv` provides Python 3.12, Django, psycopg, Redis, Celery, jsonschema and tzdata. PostgreSQL 17 binaries and a Docker client are installed. Availability of an isolated PostgreSQL/Redis service has not yet been established. Do not use the active knowledge database as a shortcut. Any ephemeral test cluster must use a fresh directory/port, an explicit test-only database and loopback access; stop only processes started by the R4 test harness.

Sources: [plan](R4_PARALLEL_IMPLEMENTATION_PLAN_20261005.md), [foundation ADR](ADR_R4_ASYNC_RESEARCH_20261005.md), [trust spec](../AI_CHAT_DECISION_AND_TRUST_SPEC.md), [runbook](AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md), [BIG_REFACTOR](../BIG_REFACTOR.md).
