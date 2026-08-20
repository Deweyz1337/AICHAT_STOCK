# AI Chat Manager + Specialists — Handoff: plan dang dở và phần đã hoàn thành

> **HISTORICAL / SUPERSEDED:** do not continue the Manager/Specialists runtime plan. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1.

**Ngày:** 2026-07-10
**Workspace:** `C:\Users\WE\Projects\TRADINGWEB`
**Plan gốc:** `docs/superpowers/plans/2026-07-10-ai-chat-manager-specialists-refactor.md`
**Rollout ops:** `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md`
**Design chatbot (legacy + dual mode):** `docs/AI_TOOLS_CHATBOT_DESIGN.md`

Tài liệu này mô tả **những gì được tiếp nhận khi plan còn dang dở**, và **những gì đã được implement / review / harden** trong phiên `/implement` tiếp theo. Không thay thế plan; dùng để onboarding, review diff, và quyết định canary.

---

## 1. Bối cảnh tổng thể

Mục tiêu plan: thay routing keyword/regex-first bằng workflow **OpenAI Agents SDK** (Chat Completions only):

- **Research Manager** (user-facing duy nhất)
- **5 specialists** qua `Agent.as_tool()` (không handoff): Fundamental, Quantitative, Market/Macro, Technical, News/Industry
- Django vẫn làm gateway: auth, quota, ticker, safety, budget, SSE, persistence
- Tool business duy nhất: `chat_tools.execute_tool()` (CLAW / Factor IC / AnySearch)
- **Không** gắn `AnalysisRun` / TradingAgents

**Provider contract:** mọi profile dùng `OpenAIChatCompletionsModel` (DeepSeek Free, Grok/GPT Premium). Không Responses API multi-surface.

**Mode switch (rollback):**

| Setting | Ý nghĩa |
|---------|---------|
| `AI_CHAT_ORCHESTRATOR_MODE=legacy` | Path keyword/router + `chat_llm` (httpx) — **default production** |
| `agents` | Full Agents SDK runtime |
| `canary` | Tenant-hash bucket + `AI_CHAT_AGENT_CANARY_PERCENT` |

---

## 2. Những gì tiếp nhận khi plan dang dở

### 2.1. Đã có sẵn (ước ~55–65% scaffold + core path)

Phiên trước (trước `/implement` hoàn thiện Tasks 4–14) đã để lại:

| Lớp | Trạng thái khi tiếp nhận |
|-----|--------------------------|
| **Task 0** — Chat Completions foundation | Gần xong: `chat_agent_model.py`, pin `openai-agents==0.18.1`, probe `probe_chat_agents_sdk`, logging WARNING cho openai/httpx, settings budget/canary |
| **Task 1** — Planner + specialists | Có: `chat_research_plan.py`, `chat_manager.py`, `chat_specialists.py`, `chat_prompts.py`; 5 specialists `as_tool()`, no handoffs |
| **Task 2** — Evidence ledger | Có: `chat_evidence.py`, `chat_agent_context.py` (EvidenceLedger + context) |
| **Task 3** — Tools / budget / dedupe | Có: `chat_agent_tools.py` FunctionTool → `execute_tool`; budget/dedupe trong context; **chưa** `chat_tool_policy.py` riêng |
| **Task 4–13** | Nhiều file **skeleton / thin**: search_research, synthesis, verifier, freshness, scenarios, session, stream, runtime wiring mode switch |
| **Task 8 wiring** | `run_chat_turn` dispatch legacy\|agents\|canary; SSE bridge skeleton khi mode=`agents` |
| **Live probes** | Chat Completions matrix 3 profile pass; E2E concept P/E + SSI directional (sau atomic specialist gate) |
| **Unit tests** | `tests_chat_agents` ~20 tests xanh |
| **Default** | **Vẫn `legacy`** — agents chưa bật production |

### 2.2. Thiếu / mỏng so với plan (khi tiếp nhận)

| Item plan | Khi tiếp nhận |
|-----------|----------------|
| `chat_tool_policy.py` | Missing (policy rải rác) |
| `chat_parallel.py` (Task 9) | Missing |
| `chat_thesis_snapshot.py` (Task 11) | Missing |
| `chat_types.py` (Task 8) | Missing |
| `fixtures/chat_golden/manager_specialists.json` (Task 7) | Missing |
| `tests_chat_factor_ic.py` (Task 6) | Missing |
| `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md` (Task 14) | Missing |
| Coverage loop AnySearch | Helper có, **chưa wire** production tool path |
| Conflict synthesis / watchlist | Mỏng |
| Parallel specialists | Chỉ decision/meta hoặc chưa có |
| Stream cancel ↔ context.cancelled | Chưa chắc / incomplete |
| Per-specialist tool budgets | Global `TOOL_ALREADY_CALLED` dễ starve multi-specialist |
| Golden evals 40 cases | Chưa |
| Xóa keyword routing (Task 14 end) | **Cố ý chưa** (cần canary observation) |

### 2.3. Worktree / git (khi tiếp nhận)

- Hầu hết module agents là **untracked** (`??`) hoặc dirty cùng legacy chat fixes, admin/policies
- Không có commit sạch “agents foundation only”
- Runserver local 8000/8001 + Vite có thể đang chạy cho dogfood legacy chat

### 2.4. Điểm quan trọng đã biết từ live probe (trước hoàn thiện)

1. DeepSeek planner JSON lỏng → cần retry + **planner fallback** (không regress về keyword routing tools)
2. Gateway có thể spam multi specialist/tool dù `parallel_tool_calls=False` → cần **atomic specialist register** + per-tool caps
3. Factor IC bị lặp với variant args → dedupe phải vượt exact-JSON
4. Directional “có nên mua” cần classifier Unicode (evidence gate), **không** dùng làm semantic router chính trên agents path

---

## 3. Những gì đã làm trong phiên hoàn thiện (`/implement`)

### 3.1. Phạm vi làm việc

**Implement remaining plan tasks (4–14 code + docs), giữ default `legacy`, không xóa keyword routing.**

Quy trình: implementer → general reviewer → fix → re-review (2 vòng fix; kết thúc **0 open issues**).

| Metric | Giá trị |
|--------|---------|
| Review rounds (có findings) | 2 |
| Issues fixed (cộng dồn) | ~18 (bugs + suggestions + nits) |
| Tests cuối | **78 OK** (`tests_chat_agents` + `tests_chat_golden` + `tests_chat_factor_ic`) |

### 3.2. Theo từng task plan

#### Task 4 — AnySearch coverage loop

- Hoàn thiện `chat_search_research.py`: sector dimensions, Free/Premium budget, query/URL dedupe, early-stop khi coverage đủ, follow-up khi conflict
- **Wire production:** first `search_web_news` trong SDK path → `run_coverage_search_for_context` → `execute_tool`
- `network_calls` chỉ tăng khi có network attempt thật; không seal `coverage_completed` khi 0 network
- Free required dims = `min(budget, 4)` để early-stop reachable
- Budget đọc `AI_CHAT_AGENT_SEARCH_CALLS_*` + remaining ToolBudget

#### Task 5 — Conflict-aware synthesis + evidence gate

- Conflict matrix, material conflicts
- `SynthesisDraft` / watchlist downgrade khi conflict hoặc stale
- Directional gate: fail-closed thiếu pillar; Unicode directional classifier cho safety
- Manager prompts: explain disagreements, không force consensus

#### Task 6 — Factor IC quant

- Assessment: horizon, sample, mean IC, ICIR, decay, regime; **không** expected-return / target price language
- `backend/aiagents/tests_chat_factor_ic.py` (fixtures sparse/universe/regime)

#### Task 7 — Hooks, metrics, golden

- `chat_agent_hooks.py` + `chat_metrics.py` (agent/tool/search/verifier events)
- **40** cases: `fixtures/chat_golden/manager_specialists.json`
- Load/assert trong golden tests (plan/specialists/tools/safety shape — **không** assert prose)

#### Task 8 — Runtime, SSE, persistence

- `chat_types.py`: public SSE names + `sanitize_sse_payload`
- Stream bridge: cancel event shared, backpressure, map agent/verifier → `meta`
- Runtime: plan → (optional pre-consult) → manager → gate → verifier → thesis/scenarios → persist ToolCall/Usage/metadata
- Không silent legacy fallback trừ `AI_CHAT_AGENT_FALLBACK_LEGACY`

#### Task 9 — Parallel specialists

- `chat_parallel.py`: Free → sequential; Premium multi-specialist → parallel eligible
- Pre-consult required specialists sau plan; **register specialist chỉ sau success** (timeout không burn slot)
- Ledger/tool/usage mutations locked cho concurrent

#### Task 10 — Verifier

- Premium-only; conditions: directional/outlook, multi-specialist, low conf, stale, conflict
- Fail-open; max 1 revision cycle

#### Task 11 — Freshness + thesis snapshot

- `chat_freshness.py`: age/stale by source type
- `chat_thesis_snapshot.py`: compact snapshot trên `ChatMessage.metadata` (không migration / không AnalysisRun); secret scrub

#### Task 12 — Scenarios

- Structured bear/base/bull builder; không fabricated targets
- Wire outlook/directional khi evidence đủ; heuristic label `bear:`/`base:`/`bull:`

#### Task 13 — Session memory

- `DjangoChatSessionAdapter`: compact history, ticker continuity, scrub secrets
- Không infer risk tolerance / portfolio

#### Task 14 — Rollout docs + canary readiness (**không** delete legacy routing)

- `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md`
- Env examples + `LOCAL_DEV_RUNBOOK` notes
- Default **vẫn `legacy`**
- `_KEYWORD_TOOLS` / `select_structured_tools` **giữ nguyên** cho rollback

#### Task 3 completeness extras

- `chat_tool_policy.py`: domain lists + `tool_enabled_for_context` (ticker, cancel, budget)
- Wired vào SDK `_enabled` / `invoke_sdk_tool`
- Per-specialist tool-once + arg fingerprint; global max caps
- Single search reservation: `ToolBudget` + `AlreadyReservedSearchBudget`

### 3.3. File tạo mới (phiên hoàn thiện)

| File | Mục đích |
|------|----------|
| `backend/aiagents/chat_parallel.py` | Parallel/sequential selection + run helpers |
| `backend/aiagents/chat_types.py` | SSE contracts + sanitize |
| `backend/aiagents/chat_thesis_snapshot.py` | Thesis snapshot metadata |
| `backend/aiagents/chat_tool_policy.py` | Domain tools + enablement policy |
| `backend/aiagents/tests_chat_factor_ic.py` | Factor IC realism tests |
| `backend/aiagents/fixtures/chat_golden/manager_specialists.json` | 40 golden contracts |
| `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md` | Canary/rollout/rollback |
| `docs/AI_CHAT_MANAGER_SPECIALISTS_HANDOFF_2026-07-10.md` | Tài liệu này |

### 3.4. Harden từ review (điểm dễ bỏ sót)

1. Coverage loop **không** chỉ unit-test — phải wire tool path
2. Tool policy phải vào SDK enable/invoke
3. Cancel SSE ↔ `ChatAgentContext.cancelled` + tool `CANCELLED`
4. Ledger lock khi parallel
5. Shared tools (`get_company_profile`, Factor market…) **per specialist**, không global once
6. Pre-consult failure **không** register slot
7. `network_calls` không đếm cancel/budget-fail
8. SSE sanitize không strip nhầm `input_tokens`

---

## 4. Kiến trúc sau khi hoàn thiện (tóm tắt)

```text
User message
  └─ run_chat_turn(mode)
       ├─ legacy  → keyword/router + chat_llm(httpx)     ← DEFAULT PRODUCTION
       └─ agents / canary(hit)
            soft-bind ticker + hard-refuse short-circuits (reuse legacy helpers)
            → Planner Agent → ResearchPlan (Pydantic + retry + safe fallback)
            → [Premium multi] optional parallel pre-consult of required specialists
            → Manager Agent + consult_* (as_tool) + domain FunctionTools
                 → execute_tool (CLAW / Factor IC / search)
                 → first search may run coverage loop
            → directional evidence gate (+ watchlist if conflict/stale)
            → optional Premium verifier (fail-open, 1 cycle)
            → thesis snapshot + scenarios when applicable
            → post_check + safety footer
            → persist ChatToolCall / ChatUsage / metadata
            → SSE: AgentStreamBridge (token/tool/meta/done/error)
```

---

## 5. Cố ý chưa làm (đúng gate plan)

| Hạng mục | Lý do |
|----------|--------|
| Default `agents` | Cần canary observation + quality gates |
| Xóa `_KEYWORD_TOOLS` / router legacy | Chỉ sau 100% canary window (Task 14 end) |
| Live canary 5%→25%→50%→100% | Ops/production, không phải unit complete |
| Verifier 2 cycles Premium | Latency/cost gate riêng |
| Toàn bộ golden “remaining_planned” (CN/TW sector variants, guest quota…) | Có starter 40 cases; mở rộng dần |
| Memory helper implement-skill trên Windows | `fcntl` unavailable — không ảnh hưởng product code |

---

## 6. Cách kiểm tra nhanh

```powershell
cd C:\Users\WE\Projects\TRADINGWEB

# Unit + golden agents
.\.venv\Scripts\python.exe backend\manage.py test `
  aiagents.tests_chat_agents `
  aiagents.tests_chat_golden `
  aiagents.tests_chat_factor_ic `
  --settings=config.test_sqlite_settings -v 1

# Live capability matrix (opt-in, cần API keys)
.\.venv\Scripts\python.exe backend\manage.py probe_chat_agents_sdk `
  --all-active-profiles --chat-completions-matrix
```

**Dogfood agents local (không bật prod):**

```powershell
$env:AI_CHAT_ORCHESTRATOR_MODE="agents"
# hoặc canary:
# $env:AI_CHAT_ORCHESTRATOR_MODE="canary"
# $env:AI_CHAT_AGENT_CANARY_PERCENT="100"
```

**Rollback:** `AI_CHAT_ORCHESTRATOR_MODE=legacy`.

Chi tiết settings: `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md`, `docs/LOCAL_DEV_RUNBOOK.md`.

---

## 7. Ràng buộc non-negotiable (vẫn giữ)

1. Không `AnalysisRun` / TradingAgents graph
2. Single tool boundary: `execute_tool()`
3. Không leak secrets / provider URL / raw provider payload ra SSE, API, logs public
4. Free = DeepSeek profile; Premium model do user chọn; manager = specialists = cùng model
5. Chat Completions only
6. Public SSE: `meta`, `tool_start`, `tool_end`, `token`, `done`, `error`
7. Default orchestrator **legacy** cho đến khi rollout gate pass

---

## 8. Definition of Done — đối chiếu ngắn

| DoD plan | Trạng thái code (2026-07-10) |
|----------|------------------------------|
| Chat Completions single surface + factory | Có |
| Manager + 5 specialists as tools, no handoffs | Có |
| Typed ResearchPlan + evidence ledger | Có |
| AnySearch coverage + budgets | Có (wired + tests) |
| Factor IC không mis-sell return/target | Có + tests |
| Synthesis conflict / evidence gate | Có |
| Conditional verifier | Có |
| True SSE + cancel + persist | Có (harden cancel/budget) |
| Django session memory | Có |
| Golden fixtures | 40 cases có |
| Default agents + xóa keyword routing | **Chưa** (cố ý; sau canary) |
| Live canary observation windows | **Chưa** (ops) |

---

## 9. Gợi ý bước tiếp theo (ops / product)

1. Commit sạch tách nhánh agents (tránh gộp admin/policy dirty unrelated)
2. Staging: `AI_CHAT_ORCHESTRATOR_MODE=agents` internal Premium Grok → Free DeepSeek → GPT-5.5
3. Canary 5% → 25% → 50% → 100% theo rollout doc
4. Chỉ sau observation + quality gates mới: default `agents` và dọn keyword semantic routing
5. Mở rộng golden + live dogfood multi-language (vi/en/cn) câu directional / BCTC

---

## 10. Tóm tắt một đoạn

**Tiếp nhận:** foundation Agents SDK Tasks 0–3 (+ partial 4–13), live matrix 3 profile pass, ~20 unit tests, default legacy, nhiều module skeleton và thiếu wire production (coverage, parallel, policy, golden, thesis, rollout docs).

**Đã làm:** hoàn thiện code path Tasks 4–13, rollout docs Task 14 (không flip default, không xóa legacy routing), harden integration sau 2 vòng review (coverage wire, cancel, locks, per-specialist budgets, register-on-success, search reservation), **78 tests xanh**, sẵn sàng dogfood `agents` / canary khi ops bật.

---

*Tài liệu handoff nội bộ — không phải user-facing product copy. Cập nhật khi flip default mode hoặc xóa keyword routing.*
