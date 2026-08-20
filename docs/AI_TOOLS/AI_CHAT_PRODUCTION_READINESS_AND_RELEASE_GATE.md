# AI Chat production readiness and release gate

> **HISTORICAL / MUST BE REWRITTEN BEFORE R1 CUTOVER:** this checklist targets the prior Agents SDK runtime. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1 for target gates.

Ngày rà soát: 2026-07-16

Tài liệu này là checklist vận hành sau khi hoàn thành contract-first Agents SDK refactor. Nó không thay thế [AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md](./AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md) và không bao gồm deploy VPS trực tiếp.

## 1. Trạng thái hiện tại

Chatbot đang ở mức **internal beta / staging canary**, chưa phải GA production.

Đã có:

- Agents SDK với Chat Completions, Router/Planner/Manager/Specialists/Verifier.
- Database-first evidence, freshness, conflict và evidence gate.
- 15 capabilities/tools cho financial facts, market, macro, OHLCV, Factor IC, dividend, screening và AnySearch.
- Pydantic contract cho routing, planning, evidence, claims và năm tool có rủi ro context cao: `get_financial_facts`, `get_market_daily_summary`, `get_macro_series`, `rank_cash_dividend_yield`, `search_web_news`.
- Recursive payload cap để không đưa raw nested database payload vào model context.
- Redis capacity pools riêng cho `chatbot` và `tradingagents` với global cap.
- Read-only capacity probe, freshness probe và dry-run retention command.

Kiểm thử đã xác nhận:

- Full `aiagents` deterministic suite: **377 tests pass** sau release-hardening.
- GPT-5.5 live smoke sau payload cap: **5/5 pass**, xem `output/ai_chat_eval/production_smoke_gpt55_20260716.json`.
- GPT-5.5 expanded matrix: **14/14 sau rerun hai case**, xem `production_matrix_gpt55_postcap_20260716.json` và `production_matrix_gpt55_failed_cases_rerun_20260716.json`.
- DeepSeek V4 Flash smoke: **6/6 sau rerun Factor IC**, xem `production_smoke_deepseek_postcap_20260716.json` và `production_smoke_deepseek_factor_rerun_20260716.json`.
- 12 concurrent market-tool requests: 0 failures, p50 ~62ms, p95 ~136ms trong môi trường local/tunnel.

## 2. Preflight bắt buộc

Chạy trong process/container sẽ nhận traffic:

```powershell
python backend/manage.py check_chat_production_readiness --allow-disabled --json
python backend/manage.py verify_chat_runtime --require-mode canary
python backend/manage.py check_chat_data_freshness --ticker SSI --json
```

Trước khi nhận user thật, phải bỏ `--allow-disabled` và runtime health phải trả đúng `build_sha`, `release_id`, `runtime_mode`.

Preflight fail nếu:

- Runtime còn `legacy`.
- `AI_CHAT_AGENT_FALLBACK_LEGACY=true`.
- Redis không ping được.
- DB không chạy được `SELECT 1`.
- LLM global/chat/tradingagents capacity bằng 0.
- AnySearch bật nhưng thiếu key hoặc URL HTTPS.
- Không có active model profile đầy đủ quick/deep model.

`AI_CHAT_ENABLED=false` vẫn hợp lệ trong bước staging pre-enable khi dùng `--allow-disabled`.

## 3. Canary sequence

Chỉ thay đổi flag Chatbot, không thay đổi TradingAgents:

```env
AI_CHAT_ENABLED=true
AI_CHAT_ORCHESTRATOR_MODE=canary
AI_CHAT_AGENT_CANARY_PERCENT=5
AI_CHAT_AGENT_FALLBACK_LEGACY=false
AI_LLM_GLOBAL_INFLIGHT=4
AI_LLM_CHAT_INFLIGHT=2
AI_LLM_TRADINGAGENTS_INFLIGHT=2
```

Mỗi nấc cần quan sát tối thiểu 24 giờ hoặc đủ mẫu đã được product owner phê duyệt:

```text
5% → 25% → 50% → 100%
```

Rollback tức thời:

```env
AI_CHAT_ORCHESTRATOR_MODE=legacy
AI_CHAT_AGENT_CANARY_PERCENT=0
```

Hoặc tắt toàn bộ sản phẩm:

```env
AI_CHAT_ENABLED=false
```

Không chạy lại cùng một turn bằng legacy sau lỗi Agents SDK; rollback phải xảy ra giữa các turn để tránh duplicate tool calls, message rows và chi phí LLM.

## 4. Quality release gate

### Bắt buộc

- Routing đúng scope/task: ≥95% trên golden set.
- Forbidden tool execution: 0.
- Directional evidence gate fail-open: 0.
- Unsupported Factor IC claim: 0.
- Secret/provider URL/model endpoint lộ ra API, SSE, frontend bundle hoặc log: 0.
- Empty output, pending-tool prose hoặc số liệu không có evidence: 0.
- Tool result vượt context budget: 0.
- GPT-5.5 live matrix: 100% core cases pass trước khi nâng canary.
- Error/timeout rate không tăng quá 2 điểm phần trăm so với legacy.
- Redis capacity và DB connection pool hoạt động trong concurrent probe.

### Theo dõi nhưng không tự động fail toàn bộ câu trả lời

- Macro dataset stale khi câu hỏi không yêu cầu macro bắt buộc.
- AnySearch không có kết quả.
- Một optional specialist bị bỏ qua do budget.

Các trạng thái trên phải xuất hiện trong evidence/metadata, không được biến thành dữ liệu bịa.

## 5. Data operations

Kiểm tra freshness:

```powershell
python backend/manage.py check_chat_data_freshness --ticker SSI --date 2026-07-15 --json
```

Command kiểm tra market daily, macro, financial facts, OHLCV và Factor IC. Nó chỉ trả metadata freshness, không trả raw rows.

Retention command mặc định là dry-run:

```powershell
python backend/manage.py purge_chat_data --days 180 --guest-days 14 --json
```

Chỉ chạy xóa sau khi kiểm tra output:

```powershell
python backend/manage.py purge_chat_data --days 180 --guest-days 14 --apply --json
```

Chỉ session `archived` được xét; session `active` không bao giờ bị xóa bởi command này.

## 6. Capacity probe

Probe read-only không gọi LLM:

```powershell
python backend/manage.py probe_chat_capacity \
  --tool get_market_daily_summary \
  --workers 4 \
  --requests 12 \
  --date 2026-07-15 \
  --json
```

Sau đó mới chạy paid LLM matrix với số case giới hạn. Quality evaluator có token-budget gate; nếu một specialist hoặc toàn turn vượt ngân sách, release gate fail.

## 7. Boundary với TradingAgents

- Chatbot không tạo hoặc đọc `AnalysisRun`.
- Chatbot và TradingAgents có consumer capacity riêng (`chatbot`, `tradingagents`) nhưng dùng global LLM cap chung.
- AnySearch client có consumer label riêng; mọi metric phải phân biệt hai sản phẩm.
- Không thêm import từ TradingAgents graph vào `chat_tools`, `chat_agent_runtime` hoặc `chat_services`.
- Chỉ service layer được query DB; LLM không được tạo SQL.

## 8. Future tools và RAG

Tool mới phải đi theo một boundary duy nhất:

```text
ArgsModel → authorization → service adapter → ResultModel
→ ToolOutcome → evidence ledger → deterministic renderer
```

RAG/Knowledge Base sau này chỉ được thêm như capability/tool độc lập, ví dụ `search_knowledge_base` hoặc `get_document_passages`. Nó không được bypass database precedence, freshness, ACL, citation hoặc evidence gate hiện tại.

Không mở RAG production cùng release với canary Agents SDK. Trước tiên cần corpus ownership, provenance, versioning, ACL, retention và retrieval evaluation riêng.

## 9. Go/no-go hiện tại

**Chưa GO production GA.** Có thể GO staging/internal canary với GPT-5.5 sau khi:

1. Redis thật và chat worker riêng được xác nhận.
2. Runtime health trả `canary`/`agents` đúng build.
3. GPT matrix mở rộng được chạy lại sau payload cap.
4. Macro freshness được product owner chấp nhận hoặc pipeline ingestion được cập nhật.
5. Rollback drill và retention dry-run được ghi nhận.

Grok 4.5 không thuộc release gate hiện tại vì provider profile trước đó trả lỗi entitlement/API; profile này cần được thay thế hoặc kiểm thử lại độc lập trước khi đưa vào production.
