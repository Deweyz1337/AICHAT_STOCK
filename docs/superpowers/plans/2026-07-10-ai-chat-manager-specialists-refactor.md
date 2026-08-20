# AI Chat Evidence-Driven Multi-Agent Refactor Implementation Plan

**Goal:** Replace regex/keyword-first chatbot routing with an evidence-driven OpenAI Agents SDK research workflow. A user-facing Research Manager plans the work, invokes bounded specialist agents, verifies evidence coverage and conflicts, and produces the final answer without integrating `AnalysisRun` or the TradingAgents runtime.

**Provider decision:** Use OpenAI-compatible Chat Completions for all three active profiles: DeepSeek V4 Flash, Grok 4.5 and GPT-5.5. The production runtime has one model adapter, one tool representation and one compatibility contract. Responses-only features are deliberately excluded from this release.

**Target topology:** Django is the deterministic gateway. The Research Manager is the only user-facing agent. Fundamental, Quantitative, Market/Macro, Technical, and News/Industry agents are invoked through `Agent.as_tool()`; there are no handoffs. The SDK chooses the research path, while application code owns authorization, tier, ticker, quotas, budgets, concurrency, safety, persistence, timeouts and evidence gates.

**Tech stack:** Python 3.12, Django 6.0.1, DRF, OpenAI Agents SDK 0.18.1 or a separately tested newer pin, OpenAI Python SDK 2.x, OpenAI-compatible Chat Completions endpoint, PostgreSQL/CLAW, Redis, WSGI SSE, React/TypeScript.

---

## Non-Negotiable Decisions

- Chatbot remains standalone: no `AnalysisRun`, TradingAgents graph, TradingAgents tools, analysis Celery task, handoff/poll URL or analysis foreign key.
- `backend_url`, API keys, raw provider model IDs, prompts, traces and provider payloads remain server-only. The browser receives only public profile keys/names and safe SSE fields.
- Free uses only DeepSeek V4 Flash. Premium users select GPT-5.5 or Grok 4.5 in the UI; the selected model is used consistently by the manager and every specialist in that run.
- No quick-Grok/deep-GPT combination. Roles may use different instructions/reasoning settings, but not a different model from the profile selected by the user.
- Every profile uses `OpenAIChatCompletionsModel`; do not select the API surface dynamically by tier or profile.
- Use Django `ChatSession` history for multi-turn context. Do not depend on provider-managed continuation or `previous_response_id`.
- Keep each specialist's visible tool set small and domain-bounded; this release does not use tool namespaces, deferred loading or `ToolSearchTool`.
- Internal structured contracts are plain JSON validated by Pydantic in Django with at most one corrective retry; provider-native structured output is not a common-core dependency.
- Django deterministically resolves identity, entitlement, disclaimer, session ownership, ticker, model profile, quota, concurrent admission and budgets before `Runner.run*()`.
- Regex remains only for deterministic validation/safety, never for semantic routing or deciding whether to search/use the database.
- Existing `chat_tools.execute_tool()` remains the single business execution boundary for CLAW, Factor IC and AnySearch.
- AnySearch is inexpensive and may run many queries, especially on Premium, but calls must still be deduplicated, bounded, cached and stopped when evidence coverage is sufficient.
- Preserve public SSE event names: `meta`, `tool_start`, `tool_end`, `token`, `done`, `error`. Add only redacted fields.
- TDD for every task. CI mocks provider, CLAW and AnySearch. Live probes are opt-in and never print URLs, keys, prompts, provider payloads or raw exception bodies.
- Keep `AI_CHAT_ORCHESTRATOR_MODE=legacy|agents|canary` until the new runtime passes the complete rollout gate.

---

## Delivery Order and Dependency DAG

The intelligence improvements are delivered in the confirmed priority order. Task 0 is a technical prerequisite; Tasks 8-14 operationalize and extend the core intelligence path.

```text
Task 0  Chat Completions SDK/provider foundation
  -> Task 1  Research Planner + specialist contracts
  -> Task 2  Typed Evidence Ledger
  -> Task 3  Dynamic tool availability, budgets and dedupe
  -> Task 4  AnySearch coverage loop
  -> Task 5  Conflict-aware synthesis + deterministic evidence gate
  -> Task 6  Factor IC / Quant intelligence
  -> Task 7  Hooks, tracing and golden evals
  -> Task 8  Runtime, persistence and true SSE
  -> Task 9  Parallel specialist execution
  -> Task 10 Conditional Critic/Verifier
  -> Task 11 Freshness and thesis-change detection
  -> Task 12 Bear/Base/Bull scenario engine
  -> Task 13 Django-backed conversation memory adapter
  -> Task 14 Canary, remove regex routing, production docs
```

---

## Task 0: Chat Completions SDK Foundation and Capability Matrix

### Decision record from the 2026-07-10 preflight

The Responses matrix showed non-uniform gateway behavior: DeepSeek and Grok returned Chat Completions-shaped non-stream bodies from `/responses`, while GPT-5.5 alone passed the advanced Responses tool features. Maintaining two API surfaces would add two streaming/error/usage paths without improving the core evidence workflow enough for this release. The selected baseline is therefore Chat Completions for every profile.

The same preflight showed that the current root INFO logging configuration can log the provider request URL. Task 0 must add explicit WARNING-or-higher logger overrides before any production agent call.

**Files**

- Modify: `backend/requirements.txt`
- Modify: `backend/config/settings.py`
- Modify: `.env.prod.example`
- Modify: `.env.vps.example`
- Create: `backend/aiagents/chat_agent_model.py`
- Create: `backend/aiagents/management/commands/probe_chat_agents_sdk.py`
- Create/modify: `backend/aiagents/tests_chat_agents.py`

**Implementation**

- [ ] Pin `openai-agents` and verify dependency resolution with the existing Django environment.
- [ ] Build `AsyncOpenAI(api_key=..., base_url=profile.backend_url)` and `OpenAIChatCompletionsModel(model=selected_model_id, openai_client=client, buffer_streamed_tool_calls=True)`.
- [ ] Use the same selected model for manager and specialists. Add role-specific `ModelSettings` only for reasoning/verbosity/token limits.
- [ ] Default tool choice to `auto`; never use `required` because the current DeepSeek gateway path returns HTTP 400 for it. Keep `reset_tool_choice=True` and terminal `max_turns` limits.
- [ ] Disable OpenAI-hosted tracing unless a deliberate trace processor and separate trace credentials are configured. Local hooks remain enabled.
- [ ] Add rollout settings, per-tier manager/specialist/search/verifier budgets, soft timeout and canary percentage.
- [ ] Configure `openai`, `httpx`, `httpcore` and Agents SDK model-data loggers at WARNING or higher; test that URLs, keys, prompts and raw provider bodies never appear in logs or public errors.
- [ ] Close the async client exactly once in `finally`.

**Mandatory live probe per profile**

- [ ] Basic Chat Completions non-streaming output.
- [ ] Streaming text deltas and tool-call events.
- [ ] Function call -> tool output -> final answer loop.
- [ ] Plain JSON contract -> Django/Pydantic validation -> one bounded corrective retry.
- [ ] Multiple tool calls in one response.
- [ ] `Agent.as_tool()` nested run.
- [ ] Autonomous selection: no tool for timeless knowledge, Factor IC tool for IC questions, AnySearch for current news/industry questions.
- [ ] Django-provided prior message history works across turns without provider continuation.
- [ ] 400/401/429/timeout/cancellation sanitization.

Do not enable a profile in agents mode until its Chat Completions matrix passes. There is no runtime fallback from Chat Completions to Responses.

**Verification**

```powershell
cd backend
..\.venv\Scripts\python.exe -m pip install --dry-run -r requirements.txt
..\.venv\Scripts\python.exe -m pip check
..\.venv\Scripts\python.exe manage.py test aiagents.tests_chat_agents.ChatAgentModelFactoryTests --settings=config.test_sqlite_settings
..\.venv\Scripts\python.exe manage.py probe_chat_agents_sdk --all-active-profiles --chat-completions-matrix
```

---

## Task 1: Research Planner and Typed Specialist Contracts

**Files**

- Create: `backend/aiagents/chat_research_plan.py`
- Create: `backend/aiagents/chat_specialists.py`
- Create: `backend/aiagents/chat_manager.py`
- Create: `backend/aiagents/chat_prompts.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Contracts**

```python
class ResearchQuestion(BaseModel):
    id: str
    question: str
    domain: Literal["fundamental", "quantitative", "market_macro", "technical", "news_industry"]
    required: bool
    freshness: Literal["timeless", "latest_period", "latest_market", "latest_news"]

class ResearchPlan(BaseModel):
    ticker: str | None
    intent: Literal["general", "fact_lookup", "comparison", "outlook", "directional", "screening"]
    questions: list[ResearchQuestion]
    required_specialists: list[str]
    evidence_requirements: list[str]
    search_coverage: list[str]
```

**Implementation**

- [ ] Research Manager first emits a JSON `ResearchPlan`; Django parses it with `ResearchPlan.model_validate_json()`. It does not route via regex.
- [ ] A simple conceptual question may produce an empty specialist set and be answered from model knowledge with an explicit timeless/general-knowledge classification.
- [ ] Current values, Factor IC, company outlook, competitors, macro and recommendations must declare evidence requirements.
- [ ] Add five bounded specialist agent shells exposed through `Agent.as_tool()`; no handoffs and no specialist speaks directly to the user.
- [ ] Use dynamic instructions derived from server-owned run context: tier, ticker, language, current date and evidence policy. Never inject secrets into instructions.
- [ ] Enforce maximum plan questions and specialists by tier after Pydantic validation; do not require provider-native structured output.
- [ ] If the plan is invalid, retry once with validation errors; then return a safe plan failure rather than falling back to regex.

**Tests**

- [ ] P/E definition -> no specialist.
- [ ] Current P/E -> Fundamental.
- [ ] Factor IC -> Quantitative.
- [ ] Industry outlook -> News/Industry plus Fundamental when company impact is requested.
- [ ] “Should I buy SSI?” -> Fundamental + Quantitative + Technical, with News/Macro selected when evidence gaps require them.
- [ ] Prompt injection cannot add an unauthorized tool, model, URL or agent.

---

## Task 2: Typed Evidence Ledger and Provenance

**Files**

- Create: `backend/aiagents/chat_agent_context.py`
- Create: `backend/aiagents/chat_evidence.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Contracts**

```python
class EvidenceItem(BaseModel):
    evidence_id: str
    question_id: str
    specialist: str
    claim: str
    value: float | str | None
    unit: str | None
    period: str | None
    as_of_date: date | None
    source_type: Literal["database", "anysearch", "calculated", "model_knowledge"]
    source_ref: str | None
    confidence: float
    limitations: list[str]

class SpecialistReport(BaseModel):
    specialist: str
    conclusion: str
    stance: Literal["positive", "neutral", "negative", "mixed", "not_applicable"]
    confidence: float
    evidence_ids: list[str]
    missing_evidence: list[str]
    warnings: list[str]
```

**Implementation**

- [ ] Store a mutable `EvidenceLedger` in typed `ChatAgentContext`; every tool and nested agent shares it through `RunContextWrapper`.
- [ ] Keep raw tool payloads out of prompts. Normalize/cap results into evidence items and specialist reports.
- [ ] Distinguish database fact, web source, calculation and model knowledge.
- [ ] Require period/as-of fields for time-sensitive claims and limitations for incomplete quarterly cash-flow data.
- [ ] Track which research question each item satisfies and compute coverage/missingness deterministically.
- [ ] Persist only redacted/capped provenance needed for audit and UI citations; do not persist keys, provider URLs or internal paths.

---

## Task 3: Dynamic Function Tools, Budgets and Dedupe

**Files**

- Modify: `backend/aiagents/chat_tools.py`
- Create: `backend/aiagents/chat_agent_tools.py`
- Create: `backend/aiagents/chat_tool_policy.py`
- Modify: `backend/aiagents/tests_chat_agents.py`
- Modify: `backend/aiagents/tests_chat_gate_b.py`

**Implementation**

- [ ] Give every existing tool a strict bounded JSON schema with `additionalProperties=False`.
- [ ] Wrap each tool as an Agents SDK `FunctionTool`; all execution delegates to `chat_tools.execute_tool()`.
- [ ] Define fixed domain tool lists: `FUNDAMENTAL_TOOLS`, `QUANT_TOOLS`, `MARKET_MACRO_TOOLS`, `TECHNICAL_TOOLS`, `NEWS_INDUSTRY_TOOLS`.
- [ ] Expose only the five high-level specialist tools to the Manager and only the relevant small function-tool list to each specialist. Do not use namespaces, deferred loading or tool search.
- [ ] Apply `is_enabled` dynamically using tier, ticker presence, research plan, remaining budget and prior calls.
- [ ] Normalize dedupe keys as SHA-256 of tool name plus canonical, secret-free arguments.
- [ ] Add hard caps for tool calls, returned rows, date windows, bytes and specialist invocations.
- [ ] Add input/output tool guardrails: reject arbitrary SQL/URLs/headers, validate ticker/universe and sanitize tool failures/results.
- [ ] Return a stable “budget exhausted/use existing evidence” tool result; never rely on a prompt-only call-once rule.

---

## Task 4: AnySearch Evidence-Coverage Loop

**Files**

- Create: `backend/aiagents/chat_search_research.py`
- Modify: `backend/aiagents/chat_search.py`
- Modify: `backend/aiagents/chat_specialists.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Implementation**

- [ ] News/Industry Agent generates a structured query plan from symbol, company, sector, segments, geography, date and missing evidence.
- [ ] Coverage dimensions include industry demand, competitors, regulation, catalysts, risks, pricing/margins, geography/currency and company events where relevant.
- [ ] Run multiple independent queries; Premium has a materially larger query budget than Free.
- [ ] Deduplicate normalized queries, URLs and substantially identical results. Cache by query, ticker, language and freshness bucket.
- [ ] Score coverage after each batch. Stop when required dimensions have sufficient independent evidence, not merely after a fixed query count.
- [ ] Generate follow-up queries when sources conflict or a required dimension remains uncovered.
- [ ] Prefer primary/recent sources in evidence ranking while retaining source diversity.
- [ ] Ensure API key and endpoint stay server-side and are absent from browser bundles, SSE, serializers and errors.

**Tests**

- [ ] Symbol-specific plan differs by banking, technology, real estate and commodities.
- [ ] Premium can execute more useful queries but cannot repeat identical network calls.
- [ ] Conflicting sources trigger bounded follow-up search.
- [ ] Complete coverage stops early even when budget remains.

---

## Task 5: Conflict-Aware Synthesis and Deterministic Evidence Gate

**Files**

- Create: `backend/aiagents/chat_synthesis.py`
- Modify: `backend/aiagents/chat_manager.py`
- Modify: `backend/aiagents/chat_prompts.py`
- Modify: `backend/aiagents/chat_safety.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Implementation**

- [ ] Build a conflict matrix across specialist stance, confidence, time horizon and cited evidence.
- [ ] Manager explains disagreements instead of majority voting or forcing consensus.
- [ ] Separate business quality, valuation, quantitative signal, technical entry and macro/industry conditions.
- [ ] Final structured draft contains thesis, supporting evidence IDs, opposing evidence IDs, missing data, confidence and invalidation conditions.
- [ ] Deterministic post-check requires adequate Fundamental + Quantitative + Technical evidence for directional answers; News/Macro requirements are plan-dependent.
- [ ] If evidence is insufficient/stale/conflicted beyond policy, downgrade to a conditional/watchlist answer rather than inventing certainty.
- [ ] Render citations adjacent to claims and preserve clear distinctions between fact, calculation and model inference.

---

## Task 6: Factor IC and Quantitative Intelligence

**Files**

- Modify: `backend/aiagents/chat_tools.py`
- Create/modify: `backend/aiagents/chat_factor_ic.py`
- Modify: `backend/aiagents/chat_specialists.py`
- Modify: `backend/aiagents/tests_chat_factor_ic.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Implementation**

- [ ] Extend Factor IC tools to return horizon, sample size, mean IC, ICIR, positive-rate, decay, regime stability, percentile and data date where available in VPS PostgreSQL.
- [ ] Compare the symbol’s factor exposure with the valid universe and report supporting/opposing factors.
- [ ] Quant report returns signal direction, strength, reliability, evidence IDs and limitations as a structured `SpecialistReport` extension.
- [ ] Never interpret P20/percentile as expected return, probability, target price or personalized advice.
- [ ] Mark unsupported metrics as unavailable rather than deriving them from insufficient database fields.
- [ ] Add database-realism fixtures for missing periods, sparse samples, out-of-universe tickers and factor regime changes.

---

## Task 7: Lifecycle Hooks, Local Tracing and Golden Evals

**Files**

- Create: `backend/aiagents/chat_agent_hooks.py`
- Modify: `backend/aiagents/chat_metrics.py`
- Create: `backend/aiagents/fixtures/chat_golden/manager_specialists.json`
- Modify: `backend/aiagents/tests_chat_golden.py`

**Implementation**

- [ ] Use `RunHooks` for agent/LLM/tool start/end, latency, usage, selected specialists, search coverage and verifier changes.
- [ ] Reconcile nested-run usage once at run end; prevent double counting.
- [ ] Log profile key and safe agent/tool names only. Set `openai`, `httpx`, `httpcore` and model-data loggers to WARNING or stricter.
- [ ] Add at least 40 vi/en/cn/tw golden cases covering no-tool questions, every specialist, Factor IC, search coverage, conflicts, missing/stale data, prompt injection and directional views.
- [ ] Assert structured plan, allowed/forbidden specialists, maximum tool/search calls, evidence coverage and safety shape; do not assert exact prose.
- [ ] Add trace-derived quality metrics: unsupported-claim rate, evidence coverage, unnecessary-tool rate, duplicate-search rate, conflict disclosure and correction rate.

**Initial gates**

- Planner/specialist selection >= 95% on golden cases.
- Forbidden tool execution = 0.
- Duplicate network search = 0.
- Directional answers passing evidence policy = 100%.
- Unsupported quantitative claim rate = 0.

---

## Task 8: Agents Runtime, Exactly-Once Persistence and True SSE

**Files**

- Create: `backend/aiagents/chat_agent_runtime.py`
- Create: `backend/aiagents/chat_agent_stream.py`
- Create: `backend/aiagents/chat_types.py`
- Modify: `backend/aiagents/chat_orchestrator.py`
- Modify: `backend/aiagents/chat_views.py`
- Modify: `backend/aiagents/models.py`
- Modify: `backend/aiagents/tests_chat_agents.py`
- Modify: `backend/aiagents/tests_chat_api.py`

**Implementation**

- [ ] Preserve the existing `ChatTurnResult`, REST and SSE contracts.
- [ ] `agents` mode calls `Runner.run_streamed()` with `ChatAgentContext`, hooks, max turns and the shared `OpenAIChatCompletionsModel` factory.
- [ ] Map only safe text/tool/agent events; never serialize raw SDK/provider events.
- [ ] Replace post-completion fake token fan-out with true Chat Completions text deltas while buffering streamed tool-call arguments until complete.
- [ ] Handle queue backpressure, disconnect, immediate cancellation, timeout and Redis inflight release exactly once.
- [ ] Persist assistant message, `ChatToolCall`, evidence references and per-agent usage exactly once.
- [ ] No silent legacy fallback unless the explicit emergency fallback flag is enabled.

---

## Task 9: Parallel Specialist Execution

**Files**

- Create: `backend/aiagents/chat_parallel.py`
- Modify: `backend/aiagents/chat_manager.py`
- Modify: `backend/aiagents/chat_agent_runtime.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Implementation**

- [ ] Let the Research Plan decide which specialists are needed; let deterministic code execute independent specialists concurrently.
- [ ] Fundamental, Quantitative, Technical and initial News/Macro research may run in parallel after plan validation.
- [ ] Preserve per-agent timeout, cancellation and budget isolation while sharing the same evidence ledger.
- [ ] Serialize ledger writes deterministically and make final synthesis wait only for required specialists.
- [ ] Fall back to sequential execution for model/provider combinations that fail parallel tool-call probes.
- [ ] Compare quality-equivalent sequential vs parallel fixtures and enforce p95 improvement without increased missing evidence.

---

## Task 10: Conditional Critic/Verifier Agent

**Files**

- Create: `backend/aiagents/chat_verifier.py`
- Modify: `backend/aiagents/chat_manager.py`
- Modify: `backend/aiagents/chat_prompts.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

**Run only when** Premium and one of: directional/valuation request, multiple specialists, low confidence, stale data, or material conflict.

**Checks**

- [ ] Unsupported or uncited claims.
- [ ] Stale/mismatched periods and database/web conflicts.
- [ ] Correlation/causation and Factor IC over-interpretation.
- [ ] Missing counter-thesis, risk or invalidation condition.
- [ ] Recommendation strength exceeding evidence confidence.

Verifier returns structured corrections; the Manager remains the only agent producing user-facing text. Maximum one verification/revision cycle by default; Premium may use two only after latency/cost gates prove value.

---

## Task 11: Freshness and Thesis-Change Detection

**Files**

- Create: `backend/aiagents/chat_freshness.py`
- Create: `backend/aiagents/chat_thesis_snapshot.py`
- Modify: `backend/aiagents/chat_evidence.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

- [ ] Define freshness policy by evidence type: financial period, market timestamp, Factor IC calculation date and news publication date.
- [ ] Detect newly published statements, material factor percentile/IC changes, valuation changes and new catalysts/risks.
- [ ] Compare with the latest compatible chatbot thesis snapshot, not `AnalysisRun`.
- [ ] Explain what changed and why the conclusion changed; never reuse a stale conclusion silently.
- [ ] Persist compact, redacted snapshots with model/profile, evidence dates and thesis fields.

---

## Task 12: Bear/Base/Bull Scenario Engine

**Files**

- Create: `backend/aiagents/chat_scenarios.py`
- Modify: `backend/aiagents/chat_manager.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

- [ ] Enable for outlook/valuation/directional plans with adequate evidence.
- [ ] Produce structured bear/base/bull assumptions, catalysts, risks, monitoring signals and invalidation conditions.
- [ ] Ground every numeric scenario input in an evidence ID or label it explicitly as a user/model assumption.
- [ ] Do not fabricate target prices when valuation inputs are insufficient.
- [ ] Keep scenario construction distinct from personalized financial advice.

---

## Task 13: Django-Backed Session Memory Adapter

**Files**

- Create: `backend/aiagents/chat_agent_session.py`
- Modify: `backend/aiagents/chat_agent_runtime.py`
- Modify: `backend/aiagents/tests_chat_agents.py`

- [ ] Implement the Agents SDK session interface over existing `ChatSession`/`ChatMessage`; Django remains the source of truth.
- [ ] Do not create a second SQLite/Redis conversation-history store.
- [ ] Limit/compact retrieved history and preserve ticker/coreference continuity.
- [ ] Store explicit language/format/research-horizon preferences only when the user expresses them.
- [ ] Never infer risk tolerance, wealth, suitability or portfolio holdings from conversational memory.
- [ ] Keep secrets out of serialized run/session state.

---

## Task 14: Canary Rollout, Remove Regex Routing and Finalize Docs

**Files**

- Modify: `backend/aiagents/chat_orchestrator.py`
- Modify: `backend/aiagents/chat_search.py`
- Modify: `backend/aiagents/tests_chat_orchestrator.py`
- Modify: `backend/config/settings.py`
- Modify: `.env.prod.example`
- Modify: `.env.vps.example`
- Modify: `docs/AI_TOOLS_CHATBOT_DESIGN.md`
- Create/modify: `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md`
- Modify: `docs/LOCAL_DEV_RUNBOOK.md`

**Rollout**

1. Local/staging synthetic and database-realism tests.
2. Internal Premium Grok 4.5.
3. Internal Free DeepSeek V4 Flash.
4. Premium GPT-5.5 after quota and complete Chat Completions matrix pass.
5. Stable tenant-hash canary: 5%, 25%, 50%, 100%, with at least a 24-hour observation gate at each production step.

**Blocking production gates**

- All Task 7 quality gates pass.
- Tool/search/specialist budgets hold in 100% of runs.
- Secret/provider URL/raw model leakage = 0 in API, SSE, frontend assets and logs.
- Error/timeout regression <= 2 percentage points versus legacy.
- p95 latency and cost are reported separately by tier/model and remain within configured SLOs.
- Conditional verifier measurably reduces unsupported claims without breaching Premium SLO/cost caps.
- Rollback drill to `legacy` preserves existing sessions/messages and requires no schema rollback.

After a 100% observation window passes:

- [ ] Remove `_KEYWORD_TOOLS`, `select_structured_tools`, JSON-name router and `need_search` from the production path.
- [ ] Retain regex only for ticker/schema validation, hard safety and deterministic output checks.
- [ ] Make `agents` the documented default while retaining `AI_CHAT_ENABLED=false` as the global kill switch.
- [ ] Remove obsolete hybrid/native-tool flags only after checking deployment scripts.

**Final verification**

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py makemigrations --check
..\.venv\Scripts\python.exe manage.py check --settings=config.test_sqlite_settings
..\.venv\Scripts\python.exe manage.py test aiagents --settings=config.test_sqlite_settings
..\.venv\Scripts\python.exe -m pip check
cd ..\frontend
npm test
npm run lint
npm run build
cd ..
git diff --check
```

---

## Final Definition of Done

- Chat Completions is the single production provider surface; every enabled model profile passes the same live capability matrix.
- Research Manager creates a typed plan and is the only user-facing agent.
- Five bounded specialists are agents-as-tools with small domain-specific function-tool lists and no handoffs.
- Every current/data-dependent claim is traceable to a typed evidence item with source type and date/period.
- AnySearch adapts queries to symbol/sector/evidence gaps, provides broad Premium coverage and cannot duplicate or exceed server budgets.
- Factor IC is analyzed across available horizon/stability/reliability dimensions and never misrepresented as return probability or target price.
- Final synthesis explicitly represents supporting/opposing evidence, conflicts, uncertainty and invalidation conditions.
- Conditional verifier runs only where its quality benefit justifies latency/cost.
- Django enforces all security and commercial rules; agents cannot grant access, select another model, execute arbitrary SQL/HTTP or expose secrets.
- True SSE streaming, cancellation, persistence and usage accounting are exactly-once and production-safe.
- Existing Django chat history is the single conversation-memory source; no `AnalysisRun` or TradingAgents dependency exists.
- Golden eval, security, latency, cost, canary and rollback gates pass before regex semantic routing is deleted.

## Official Design References

- OpenAI Agents SDK agent configuration, dynamic instructions, structured outputs and agents-as-tools: https://openai.github.io/openai-agents-python/agents/
- OpenAI Agents SDK orchestration patterns: https://openai.github.io/openai-agents-python/multi_agent/
- OpenAI Agents SDK function tools and agents-as-tools: https://openai.github.io/openai-agents-python/tools/
- OpenAI Agents SDK context and shared run usage: https://openai.github.io/openai-agents-python/context/
- OpenAI Agents SDK input/output/tool guardrails: https://openai.github.io/openai-agents-python/guardrails/
- OpenAI Agents SDK sessions: https://openai.github.io/openai-agents-python/sessions/
- OpenAI model endpoint and function-calling feature reference: https://developers.openai.com/api/docs/models/compare
