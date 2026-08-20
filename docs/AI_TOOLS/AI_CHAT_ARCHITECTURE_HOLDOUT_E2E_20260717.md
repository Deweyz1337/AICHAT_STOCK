# AI Chat Architecture Holdout E2E — 2026-07-17

## Mục tiêu

Kiểm tra kiến trúc hiện tại bằng 15 câu hỏi holdout, không thay đổi routing trong
quá trình chạy. Mỗi câu chạy độc lập trên `premium-gpt-5-5` và `free-1`, với
orchestrator Agents bật và legacy fallback tắt.

Phạm vi gồm education, market facts, ranking/screening, facts nhiều chỉ tiêu,
comparison, Factor IC, news, directional, market regime, macro và cash-flow.

## Kết quả định lượng

| Profile | Passed / 15 | Gate rate | Tổng thời gian | Trung bình | Token input + output |
|---|---:|---:|---:|---:|---:|
| `premium-gpt-5-5` | 12 | 80.0% | 341.3s | 22.8s | 77,357 |
| `free-1` | 11 | 73.3% | 427.5s | 28.5s | 103,882 |
| Tổng | 23 / 30 | 76.7% | 768.8s | 25.6s | 181,239 |

Các lookup/cross-company comparison có structured facts đầy đủ chạy trong
0.4–1.1s và không dùng LLM. Đây là bằng chứng rằng deterministic execution
đang hoạt động đúng cho dạng nghĩa vụ này.

## Kết quả theo case

| Case | Premium | Free | Nhận định kiến trúc |
|---|---|---|---|
| EPS education | pass | pass | Deterministic education, không gọi tool. |
| Dòng vốn ngoại gần nhất | safe insufficient | safe insufficient | Data freshness thiếu; không dùng số liệu cũ. |
| VN-Index/breadth/thanh khoản | pass | pass | Fact tool và renderer đúng. |
| Xếp hạng cổ tức tiền mặt | fail | fail | Obligation screen bị gắn thêm `factor_regime`; sai contract capability. |
| Samsung ngoài phạm vi | pass | pass | Scope boundary đúng. |
| VCB NII/dư nợ/tiền gửi | pass | pass | Atomic financial-fact coverage đúng. |
| So sánh MBB/VCB P/B/ROE/NIM/CIR | fail | fail | Fact route thắng comparison route; chỉ lấy MBB. |
| Factor IC FPT | false pass | false pass | State `full` dù answer nói không có số liệu xác minh. |
| HOSE P/B <= 1.5 | formal pass | formal pass | Coverage count không khớp evidence được trình bày; Premium quá dài, Free timeout fallback. |
| Tin/chính sách ngành điện | pass, hữu ích | false pass | Free manager timeout nhưng final state vẫn `full`. |
| SSI directional 3 pillar | safe insufficient | safe insufficient | Fundamental evidence thiếu; evidence gate đã chặn khuyến nghị. |
| Market regime | safe insufficient | fail | Premium route đúng nhưng evidence semantic không đủ; Free LLM route nhầm `live_fact`. |
| USD/VND database | pass | pass | Macro fact renderer đúng. |
| VNM operating/investing/financing CF | pass | pass | Financial metric registry đúng. |
| FPT vs VNM GM/ROE/P/E | pass | pass | Symmetric comparison và closed-evidence renderer đúng. |

`safe insufficient` là degradation đúng khi dữ liệu required thật sự không
có/freshness không đạt; không được xem như lỗi hallucination. Nó vẫn là feature
availability failure cần được theo dõi tách khỏi route failure.

## Phát hiện cần sửa theo kiến trúc

### P0 — Evidence acceptance không được suy ra từ tool success

`factor IC FPT`, `industry news` trên Free và screen P/B cho thấy tool/specialist
hoàn thành hoặc fallback đã xuất bản nhưng final answer không có evidence hữu ích.
Completion certificate hiện chứng minh capability đã được gọi, chưa chứng minh
required facts/results/citations đã được chấp nhận.

Sửa ở contract chung: mỗi ToolOutcome phải trả `accepted_facts`, `evidence_count`,
`freshness`, `result_quality`, `transient_error`; coverage chỉ complete khi các
fact requirement hoặc `minimum_items` được chứng minh bằng evidence accepted.
Finalizer phải từ chối `answer_state=full` khi output không đáp ứng answer
contract, kể cả manager fallback.

### P0 — Route invariants phải đứng trên model route

So sánh MBB/VCB bị bắt bởi metric fact route vì metric registry chạy trước
comparison intent. Market regime Free bị model route thành live fact.

Sửa ở normalized intent invariants, không thêm regex cho từng ticker:

- Hai hoặc nhiều entity + comparative operator => `comparison`, trước metric lookup.
- Ý định đánh giá/trạng thái/triển vọng (ví dụ regime, risk-on/risk-off,
  phân kỳ) => `outlook`, không thể hạ xuống `live_fact`.
- Model route chỉ là proposal; validator được quyền reject/normalize nếu trái
  semantic invariants của request và obligation graph.

### P1 — Tách operation của screening/ranking

`rank_cash_dividend_yield` không phải `stock_screening` + `factor_regime`.
ExecutionPlan phải biểu diễn operation (`rank`, `screen`, `lookup`, `compare`,
`synthesize`) và capability tối thiểu riêng. `minimum_items` phải đếm các item
được render có evidence, không đếm rows nội bộ hoặc tool success.

### P1 — Timeout/degradation là trạng thái có kiểu

Free bị manager timeout cho screening/news. Fallback được phép render output đã
được chứng minh, nhưng phải emit `degraded_partial` hoặc `insufficient`, reason
code `SYNTHESIS_TIMEOUT`, và không được pass release gate là `full` khi không có
answer content/evidence contract phù hợp. Scheduler là nơi sở hữu timeout/retry,
không để manager/finalizer tự che lỗi.

### P2 — Chi phí phải theo execution policy

Deterministic fact paths rất nhanh, trong khi một số fact/screen routes vẫn đi
qua specialist hoặc manager. Sau P0/P1, policy nên chọn closed-evidence renderer
khi all obligations complete và không cần diễn giải; chỉ dùng LLM synthesis khi
có explicit interpretive obligation. Đây là tối ưu topology, không phải giảm
chất lượng theo case.

## Artifact chi tiết

- Fixture: `backend/aiagents/fixtures/chat_quality/e2e_architecture_holdout_matrix_20260717.json`
- `output/ai_chat_eval/a4_new_premium_20260717.md`
- `output/ai_chat_eval/a4_informed_premium_20260717.md`
- `output/ai_chat_eval/a4_pro_premium_20260717.md`
- `output/ai_chat_eval/a4_new_free_20260717.md`
- `output/ai_chat_eval/a4_informed_free_20260717.md`
- `output/ai_chat_eval/a4_pro_free_20260717.md`

Các Markdown artifact chứa nguyên văn câu hỏi, câu trả lời, route, tool,
execution timeline, latency và token per case.

## Implementation update — 2026-07-17

Các P0/P1 nêu ở trên đã được triển khai sau baseline, không phải vá riêng từng
câu hỏi:

- `ToolOutcome` hiện phân biệt transport success với `accepted_facts`,
  `accepted_item_count`, `evidence_count` và freshness đã chấp nhận.
- Obligation coverage dùng evidence accepted; news/factor/ranking không còn
  complete chỉ vì tool trả envelope `ok`.
- Route proposal của model được normalise bằng invariants: multi-entity
  metric request là comparison; market risk-on/risk-off là outlook; ranking
  cổ tức là operation `rank`, không phải generic screen.
- Capability của route đã xác thực là authoritative; planner không thể tự
  thêm `factor_regime` hoặc screening vào cash-dividend rank.
- Stock screen, cash-dividend rank, financial lookup/comparison, macro fact
  và Factor-IC stock snapshot dùng closed-evidence renderer khi phù hợp.
- `SYNTHESIS_TIMEOUT`/unusable manager draft đi vào final gate. Một fallback
  không có câu trả lời được kiểm chứng không thể publish `answer_state=full`.
- Evaluator phân biệt `SAFE_EVIDENCE_DEGRADATION` với fail-open/routing/tool
  failure. Safe degradation vẫn được ghi nhận để theo dõi availability.

### Final holdout after implementation

| Profile | Passed / 15 | Full | Safe insufficient | Tổng thời gian | Token input + output |
|---|---:|---:|---:|---:|---:|
| `premium-gpt-5-5` | 15 | 13 | 2 | 272.7s | 63,114 |
| `free-1` | 15 | 12 | 3 | 262.0s | 81,125 |

Safe insufficient ở Premium: foreign flow stale và SSI thiếu fundamental
evidence. Free có thêm news synthesis timeout, được công bố là factual
unavailable thay vì câu trả lời `full` giả.

Final artifacts:

- `output/ai_chat_eval/a5_full_premium_final_20260717.md`
- `output/ai_chat_eval/a5_full_free_20260717.md`

Verification: `manage.py test aiagents --settings=config.test_sqlite_settings`
passed **415 tests**, `manage.py check` passed, and `git diff --check` passed.

### Direct structured executor update — 2026-07-17

Một execution policy chung đã thay thế việc gọi specialist LLM chỉ để lấy dữ
liệu có contract đóng. Policy chỉ áp dụng khi toàn bộ capability của request và
toàn bộ required tool của specialist thuộc danh sách canonical, server-owned:

- financial facts / comparison: `get_financial_facts`;
- macro, market daily, moneyflow: `get_macro_series`,
  `get_market_daily_summary`, `get_market_moneyflow`;
- Factor IC stock/market: `get_factor_ic_stock_snapshot`,
  `get_factor_ic_market`;
- cash-dividend rank và whitelist screen: `rank_cash_dividend_yield`,
  `screen_stocks`.

Direct executor vẫn đi qua cùng Pydantic contract, retry policy, receipt và
evidence ledger. Nó chỉ loại specialist/manager LLM khi LLM không thể tạo thêm
evidence admissible. News, outlook, directional, causal explanation và mọi
request có capability ngoài danh sách này vẫn giữ đường specialist research.

Trace có thêm `direct_execution`; `ExecutionPlan` logic không bị sửa để
evidence gate vẫn kiểm tra đầy đủ required obligations.

Live smoke premium (`premium-gpt-5-5`) trên 5 route structured: **5/5 pass**.
Factor snapshot, dividend rank và macro fact chạy lần lượt khoảng 0.65–0.89s,
0 LLM token; daily summary sau khi bổ sung taxonomy completed-session chạy
0.79s, 0 LLM token. Screen P/B chạy 9.20s, 0 LLM token (độ trễ là query DB,
không còn là specialist/manager synthesis).

Artifact: `output/ai_chat_eval/a6_direct_executor_premium_final_20260717.md`
và `output/ai_chat_eval/a6_daily_direct_final_20260717.md`.

### Chat screener read-model update — 2026-07-17

`screen_stocks` không còn gọi `fetch_stock_overview` của dashboard. Query cũ
luôn xây valuation history 3 năm, dividend history, volume history và technical
CTE (RSI/MACD) dù chatbot chỉ render ticker/name/P-E/P-B/ROE. Chat dùng
`fetch_chat_stock_screen` với projection và filter whitelist tối thiểu;
dashboard/API overview không bị thay đổi.

Parser server-side cũng chuẩn hóa câu tiếng Việt có dấu, `P/B`, `không quá` và
`tối đa`, rồi mới lập args whitelist. Điều này sửa semantic gap: điều kiện
`P/B không quá 1,5` phải xuất hiện trong `filters_applied` và SQL, không chỉ
tình cờ trả về các dòng P/B thấp.

Live premium E2E của câu HOSE/P-B ≤ 1.5: **pass**, 0 LLM token, **1.09s**
(baseline trước read-model: 9.20s); output đã công bố
`ordering=pb_ratio, exchange=HOSE, pb_ratio_max=1.5`.

Artifact: `output/ai_chat_eval/a7_fast_screen_semantic_final_20260717.md`.
