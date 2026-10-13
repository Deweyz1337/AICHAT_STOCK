# AI Chat API/SSE v2 Contract

The default-off `complex_question_answer` branch follows the [R4 Complex Chat contract](R4_COMPLEX_CHAT_CONTRACT.md): admission returns the existing turn, SSE carries progress only, and guarded GET supplies the completed answer and citations. Optional `complex_revalidate_at` is the next required client validation time for this branch. No report endpoint is introduced.

The machine-readable source of truth lives in `contracts/ai_chat/v2`. This file is an implementation guide and must
not override those schemas.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health/` | Dedicated Chat process liveness |
| `GET` | `/ready/` | Dedicated Chat process database readiness |
| `GET` | `/api/v2/ai/chat/capabilities` | Return versioned enabled/disabled/gated descriptors |
| `GET` | `/api/v2/ai/chat/skills` | Return product-owned curated skill descriptors; gated skills are not executable |
| `GET/POST` | `/api/v2/ai/chat/conversations` | Owner-scoped conversation list/create |
| `POST` | `/api/v2/ai/chat/turns` | Admit a bounded R1 turn and return `202 + turn_id`; requires `Idempotency-Key` or body key |
| `GET` | `/api/v2/ai/chat/turns/{turn_id}` | Owner-scoped reconciliation snapshot |
| `POST` | `/api/v2/ai/chat/turns/{turn_id}/cancel` | Idempotent cancellation request |
| `GET` | `/api/v2/ai/chat/turns/{turn_id}/events` | Replay persisted SSE events; accepts `Last-Event-ID` |

Anonymous turns require the signed, HttpOnly `tw_chat_session` binding issued by the capabilities bootstrap. Missing
or invalid binding returns `UNAUTHENTICATED`. All turn,
event and evidence lookups apply tenant and principal ownership before returning a result.

### Temporal semantics

`known_as_of` is the latest knowledge, release or vintage date that execution may
use. A quarter or year written in the question is the requested observation
period and remains independent. For example, `GDP năm 2025` with
`known_as_of=2026-07-17` selects observations through 2025 while admitting only
releases/vintages available by 2026-07-17.

## Initial event contract

```text
id: 1
event: meta
data: {"capability_id":"financial_fact","state":"full"}

id: 2
event: token
data: {"text":"..."}

id: 3
event: done
data: {"state":"full","sequence":3}
```

This first slice persists the whole deterministic answer as one `token` event. Future provider streaming may emit
multiple token events, but sequence remains monotonic, replayable and unique by `(turn_id, sequence)`.

Execution starts when the owner opens the event stream. This gives the client a durable `turn_id` before work begins,
so it can cancel before execution, reconnect with `Last-Event-ID`, or reconcile through `GET /turns/{turn_id}`.

## Publication rules

- Structured financial and OHLCV claims must have an admitted `ChatEvidence` receipt.
- Disabled capabilities return `CAPABILITY_DISABLED`; they do not fall back to model memory.
- Provider/infrastructure exceptions are persisted as a terminal typed error without exposing raw exception details.
- A repeated idempotency key for the same owner returns the existing terminal turn.
- R1 does not expose raw prompts, provider model IDs, tool payloads, SQL or chain-of-thought.
