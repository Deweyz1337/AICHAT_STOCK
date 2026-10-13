# R4 Complex Chat implementation contract

Approved scope: [plan dated 13/10/2026](R4_COMPLEX_CHAT_PLAN_20261013.md). This contract implements the Chat-only direction and supersedes standalone report publication for this branch. Previous report artifacts remain historical; no existing data is deleted.

## Execution and API

`complex_question_answer` is gated by default. An authenticated, currently entitled user submits a complex question through the existing `/api/v2/ai/chat/turns` endpoint. A single `ChatTurn` and its `ComplexChatRun` retain queue, progress, cancellation and answer state. Explicit capability selection cannot bypass disabled gates. Ordinary lookup and numerical comparison remain on their existing R1–R3 routes.

Admission is owner-scoped and idempotent. Reusing a key for a changed question, scope or another capability is a conflict. At most two pending complex turns are allowed per user. Queue expiry is 30 seconds; execution expires after 120 seconds. Each lease has an epoch, and cancellation or source-only recovery fences the previous worker. Once composition is durably marked dispatched, recovery never dispatches it again; an unknown provider outcome stays unknown.

The planner is deterministic and bounded to two entities, two periods, eight obligations, twelve source attempts and sixty-four evidence items. Direct source ports call R1 structured facts, R2 document extraction and R3 relationship retrieval without invoking a nested Chat/model executor. Calculations use exact admitted operands and local decimal arithmetic. The composition adapter performs at most one dispatch, with 16,000 input and 2,048 output token ceilings. It has no source tools or retry loop.

The dedicated Celery queue is `ai_chat_complex`; `run_complex_chat_worker` is the explicitly enabled command alternative. GET/detail/history/SSE never starts a provider call. SSE carries progress or completion metadata, never stored source text; the client reconciles using GET. Optional `complex_revalidate_at` bounds the visible lifetime of completed R4 content to at most twenty seconds before a fresh read. A changed account immediately hides the previous account's messages and fences late responses.

## Evidence and publication

Source identity must be reconstructed from trusted records, independent of source adapter metadata. A current grant binds tenant/principal, policy and authorization/source epochs, exact source version and SHA, locator, temporal scope, publication/revocation, and separate access/process/persist/display/external-processing rights. R3 additionally binds an active graph release and its anchor document rights. Graph topology and a capped query cannot prove complete relationship coverage.

All selected evidence is checked again before composition and before publication. Every stored citation is checked again for detail, history and context. Revocation, expiry, version/epoch drift or tampered answer bytes returns a source-free degradation response. Follow-up scope inherits only bounded source axes from an owned answer that is currently readable; facts are retrieved and verified again.

Source gaps produce partial/insufficient answers or clarification, not fabricated claims. Evidence-free deterministic clarification/out-of-scope/insufficiency templates require no model call or source disclosure. Confirmed token usage and confirmed monetary cost are separate: no price is invented, and dispatched calls with missing pricing retain unknown cost. Mock composition is labeled fixture; it does not establish real model quality or a billable charge.

## Configuration still required for live acceptance

Async admission also requires a `CELERY_BEAT_SCHEDULE` entry for `ai_chat.complex_chat.recover` at an interval of at most five seconds on `ai_chat_complex`. The durable run table is its outbox. A configured schedule is not proof that beat and workers are operating; that must be tested in a native environment. The manual-worker option is explicit and does not start a service.

Source policy v2 states the exact Chat owner, source tenant/corpus, `source_read`, expiry, epochs and rights rules. The source-scoped context is used only for direct source reads; all grants, Chat state and history stay bound to the original owner. Public mapping requires a current authorization epoch resolver. R1 uses its financial database alias; document/graph records use the knowledge alias. Annual and quarter flows must prove their duration basis, including FY versus Q4 at the same December 31 date; an unqualified ISO observation date requires clarification in this first version.

The production HTTP transport owns one child process for its single request, sends credentials through stdin, and kills only that child on a wall deadline. The injected HTTP-session path is for offline transport fixtures. Unknown usage or monetary cost remains unknown; no live provider has been tested by this build.

No credentials are read by this feature from `.env`. Runtime configuration must explicitly provide a dedicated enabled provider, model, HTTPS endpoint, compatible API kind, credential reference/key, current pricing and authorized test budget. Source configuration separately requires trusted record bindings, principal policy grants, published/versioned source data and an uncapped completeness proof where requested. No policy rights are inferred from publication alone.

Offline SQLite/mock tests verify local behavior only. Native database/queue concurrency, real provider quality/usage/cost and live source acceptance are separate gates. FULL 4h30 and release are not authorized by this implementation.

The first R1 source bridge admits governed statement cells and locally proven differences/growth. R1-derived ratio projections such as `gross_margin` and `net_margin` require governed numerator/denominator evidence and a dedicated ratio calculation contract; until that extension exists, those obligations return an explicit source-constraints gap. Supplying a model API key cannot remove this scope limitation.
