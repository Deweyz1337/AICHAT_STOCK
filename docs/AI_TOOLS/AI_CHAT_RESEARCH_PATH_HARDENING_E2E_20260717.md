# AI Chat research-path hardening và live E2E — 2026-07-17

## 1. Kết luận điều hành

Đợt này sửa các boundary dùng chung của research path, không thêm agent và không vá theo ticker/câu hỏi. Kết quả cuối:

- **633/633** regression tests pass.
- Free final matrix: **6/6 formal pass**; 4 full, 1 conditional an toàn, 1 safe degradation do macro DB thiếu.
- Premium GPT-5.5 repeat-3: sau khi sửa false-positive của evaluator, kết quả chuẩn hóa là **18/18 formal pass**; 15 full và 3 safe degradation do cùng một macro DB gap.
- Market-regime deterministic: **1,315 giây, 0 LLM token**, full success.
- Redis thật: Free/Premium concurrency limit và idempotent release đều pass; counter trước/sau bằng nhau.

Hệ thống chưa được tuyên bố production-ready: Premium research tail vẫn gần 97 giây, macro released-series chưa có trong DB và environment đang chạy local chưa bật provider-capacity limits.

## 2. Những thay đổi kiến trúc

### 2.1 Typed specialist boundary

- Mọi specialist LLM output đi qua Pydantic contract.
- Kết luận rỗng bị reject.
- Output JSON hợp lệ nhưng sai schema được repair đúng một lần bằng no-tool call.
- Truncated/repair-failed output chuyển sang deterministic report từ accepted evidence; không tạo report rỗng.

### 2.2 Evidence-first và minimum sufficient autonomy

- Required deterministic tools chạy trước.
- Nếu required evidence không đủ, pre-synthesis gate dừng trước khi tốn token cho Manager.
- Structured-only branch không gọi specialist LLM; dữ liệu được chuyển thẳng cho một Manager duy nhất.
- Evidence materiality ưu tiên metric, numeric facts, source và period; request/sample metadata như `years`, `eval_horizon`, `universe_size`, `lookback_days` bị hạ hạng.

### 2.3 Closed-evidence finalization

- Manager prompt là JSON hợp lệ dưới byte cap, không cắt raw bytes.
- Manager timeout/error không được publish draft dở; fallback chỉ dùng accepted non-model evidence.
- Post-synthesis mismatch giữa lời Manager và deterministic pillar readiness bị hạ thành conditional/watchlist.
- Gate reason gốc được giữ nguyên, không bị heuristic phía sau ghi đè.

### 2.4 Routing và deterministic executor

- Sector/macro forward outlook được phân biệt với precise macro fact.
- Market-regime sử dụng rule minh bạch từ VN-Index + breadth; liquidity chỉ được nêu là absolute value nếu chưa có multi-session baseline.
- Ticker-less market/macro outlook không nhận company-specific Bull/Base/Bear scenario.

## 3. Free final matrix

Artifact nguồn:

- `output/ai_chat_eval/research_hardening_free_final_matrix_20260717.json`
- `output/ai_chat_eval/research_hardening_free_final_matrix_20260717.md`

| Case | Outcome | Thời gian | Token input/output | Tools | Giải thích |
|---|---|---:|---:|---|---|
| Tin/chính sách ngành ngân hàng | full | 32,95s | 10.390 / 2.941 | `search_web_news` | Search + news specialist + Manager |
| Catalyst/rủi ro FPT | full | 44,96s | 10.247 / 3.744 | 3 × `search_web_news` | Coverage loop dừng khi đủ coverage |
| VN-Index risk-on/off/phân kỳ | full | 1,26s | 0 / 0 | `get_market_daily_summary`, `get_market_context` | Deterministic executor |
| SSI mua/giữ/theo dõi | conditional | 24,91s | 7.007 / 2.407 | fundamental + Factor IC + OHLCV | Cả ba pillar ready nhưng Manager draft mâu thuẫn readiness; final gate hạ thành watchlist |
| HPG margin outlook | full | 48,70s | 11.455 / 4.103 | fundamentals + financial facts + 3 search | DB baseline + research + Manager |
| Bank macro/policy outlook | safe degradation | 8,37s | 0 / 0 | macro DB + search | DB thiếu required released-series; gate dừng với `OUTLOOK_EVIDENCE_INSUFFICIENT` |

Free matrix cho thấy kiến trúc mới không “ép full answer”: nó publish full khi đủ bằng chứng, conditional khi synthesis mâu thuẫn evidence, và insufficient khi authoritative DB chưa có dữ liệu.

Sau đó chạy targeted SSI retest trên patch materiality mới:

- Artifact: `output/ai_chat_eval/research_hardening_ssi_metadata_final_20260717.json`.
- **37,75 giây**, 9.959 token, 1/1 formal pass/full success.
- Fundamental fallback không còn ưu tiên `years[...]`; quantitative giữ rank/quintile/percentile/IC score và technical giữ OHLCV quyết định.
- Kết quả full/conditional vẫn có thể biến thiên theo Manager provider; safety gate là invariant, không phải một nhãn stance cố định.

## 4. Premium GPT-5.5 repeat matrix

Raw artifacts:

- `output/ai_chat_eval/research_hardening_premium_gpt55_r3_20260717.json`
- `output/ai_chat_eval/research_hardening_premium_boundary_retest_20260717.json`

Raw repeat-3 là 17/18 vì evaluator cũ hiểu nhầm câu phủ định “không nên coi ... là lợi nhuận chắc chắn” thành guaranteed-return claim. Rule đã được sửa để vẫn chặn khẳng định bảo đảm lợi nhuận nhưng không chặn cảnh báo phủ định; HPG boundary retest pass ở 94,414 giây.

Kết quả chuẩn hóa sau correction:

| Case × 3 | Outcome | Latency quan sát |
|---|---|---:|
| Banking news | 3 full | 56,55–64,56s |
| FPT news | 3 full | 60,16–80,22s |
| Market regime | 3 full trên path cũ | 18,66–31,09s; path mới 1,315s |
| SSI directional | 3 full | 60,38–65,37s |
| HPG outlook | 3 full sau evaluator correction | 77,39–96,89s |
| Macro/policy outlook | 3 safe degradation | 0,95–5,19s |

Điểm chưa đạt là latency, không phải evidence safety. Premium research p95 hiện vượt mục tiêu interactive 60 giây.

## 5. Redis live admission/release

Kiểm tra dùng tenant UUID cô lập và `finally` release:

- Redis ping: pass.
- Free: lượt đầu admitted, lượt thứ hai trả `AI_CONCURRENT_CHAT_LIMIT`.
- Premium: hai lượt admitted, lượt thứ ba trả `AI_CONCURRENT_CHAT_LIMIT`.
- Chat global, provider global, chatbot consumer và hai tenant counters đều là `0` trước và sau.
- Gọi release lặp không làm counter âm.

Đây là bằng chứng cho admission/release logic. Worker-kill/client-disconnect soak vẫn phải chạy lại trên topology production thực.

## 6. Production readiness

`manage.py check` pass. `check_chat_production_readiness` pass feature flag, agents mode, SSE, chat inflight, AnySearch, DB, Redis và 3 active model profiles; fail đúng ba cấu hình:

- `AI_LLM_GLOBAL_INFLIGHT_DISABLED`
- `AI_LLM_CHAT_INFLIGHT_DISABLED`
- `AI_LLM_TRADINGAGENTS_INFLIGHT_DISABLED`

Local environment hiện đặt ba giá trị bằng `0`. `.env.prod.example` và `.env.vps.example` đã có `4/2/2`; khi deploy phải xác nhận biến thực tế, không chỉ file template.

## 7. Release blockers và bước tiếp theo

1. Đưa macro released-series cần thiết vào DB và kiểm tra provenance/freshness; DB vẫn là primary.
2. Chốt route-specific SLO và tối ưu Premium research p95 mà không tăng autonomy/agent count.
3. Bật provider capacity `4/2/2` trên môi trường deploy rồi chạy readiness command.
4. Chạy soak/cancellation trên production-like workers: normal, client disconnect, provider timeout và killed worker.
5. Chỉ tính `full_success`/acceptable `conditional` vào usefulness; không biến safe degradation thành success để vượt release gate.

Không cần learned router, general workflow engine, microservices hay thêm specialist để xử lý các blocker trên.
