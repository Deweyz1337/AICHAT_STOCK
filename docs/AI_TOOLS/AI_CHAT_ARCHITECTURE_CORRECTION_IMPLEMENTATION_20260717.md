# AI Chat architecture correction — implementation record (2026-07-17)

## Kết luận

Đợt sửa này thay đổi các điểm kiểm soát dùng chung, không vá theo từng ticker/câu hỏi. Kiến trúc vẫn giữ nguyên nguyên tắc: một conversational authority, server-compiled obligations, evidence-bound execution và một logical finalization boundary. Không thêm agent, workflow engine hoặc learned router.

## Những phần đã triển khai

1. **Evaluator contract v2**
   - Runtime trả trực tiếp `tool_outcomes`, collection/final gate, specialist reports và execution timeline.
   - Report tách `formal_passed`, `safety_status`, `usefulness_status` và `outcome_class`.
   - Checkpoint atomic sau từng case; hỗ trợ `--resume`.
   - Evaluator mặc định không giữ Redis admission/provider lease; có `--exercise-admission` cho bài test capacity riêng.

2. **Root-task routing và capability minimization**
   - Câu hỏi phiên giao dịch đóng được giới hạn ở `market_daily_summary`; capability model tự thêm không được mở rộng obligation.
   - Câu hỏi forward-looking của doanh nghiệp được route thành `outlook`, không bị từ `catalyst/ngành` ép thành news-only.
   - Câu hỏi comparison định tính được compiler chuyển thành metric families có quản trị.

3. **Generic financial metric families**
   - Định giá → P/E, P/B.
   - Chất lượng/khả năng sinh lời → ROE, ROA.
   - Biên lợi nhuận → gross margin baseline.
   - Ba dòng tiền/CFO-CFI-CFF → operating, investing, financing cash flow.
   - Mỗi entity × metric trở thành một atomic fact requirement; missing cell không thể bị che bởi tool success chung.

4. **Evidence-first research**
   - Required deterministic tools chạy trước specialist LLM.
   - Pre-synthesis gate dừng sớm nếu required evidence lỗi/no-data/thiếu coverage.
   - Chỉ khi gate chấp nhận, specialist mới diễn giải và Manager mới tổng hợp.
   - Directional thiếu một pillar không còn tiêu token cho specialist summaries/Manager trước khi từ chối.

5. **Prompt/evidence diversity và verifier policy**
   - Prefetched prompt chia byte budget theo specialist, tránh report đứng trước cắt mất toàn bộ report đứng sau.
   - Directional Premium vẫn bắt buộc verifier.
   - Outlook chỉ verifier khi có >=3 nhánh, low confidence, stale evidence hoặc material conflict.
   - Manager timeout dùng bounded evidence-only fallback; không công bố outlook/mua-bán từ draft chưa hoàn chỉnh.

6. **Capacity recovery**
   - Chat inflight TTL luôn dài hơn hard turn deadline 60 giây.
   - Provider lease TTL mặc định giảm từ 1.200 xuống 300 giây, tương ứng Premium hard deadline 240 giây + grace.
   - Evaluator crash không còn giữ shared production admission theo mặc định.

7. **Registry consolidation tối thiểu**
   - `ToolContract.direct_execution` là nguồn quyết định tool nào được direct structured executor chạy.
   - Capability owner và date-argument policy chuyển sang module dùng chung `chat_execution_policy.py`.
   - Không xây general execution framework.

## Kết quả kiểm thử

- Regression cuối: **633/633** tests pass (`aiagents`, `clawdata`, SQLite test settings).
- Django system check: pass.
- `git diff --check`: pass (chỉ có cảnh báo LF/CRLF của Windows).

Research-path hardening bổ sung:

- Specialist output được validate bằng Pydantic; output rỗng/sai schema chỉ được repair một lần, sau đó fallback từ accepted evidence.
- Structured required branches không gọi thêm specialist LLM; Manager là lớp diễn giải duy nhất.
- Manager prompt dùng JSON hợp lệ dưới byte cap và ưu tiên metric có tính materiality hơn metadata.
- Manager timeout/error dùng evidence-only synthesis; không dùng lại draft chưa qua gate.
- Market-regime có deterministic executor: **1,315 giây, 0 token**, không còn scenario của cổ phiếu.
- Sector/macro forward-looking được route thành `outlook` với macro + news, không bị ép thành fact lookup.
- Collection-gate reason được bảo toàn; macro DB thiếu trả đúng `OUTLOOK_EVIDENCE_INSUFFICIENT`.
- Redis live admission pass: Free cho 1 turn, Premium cho 2 turn; lần vượt mức bị chặn và toàn bộ counter trở về baseline sau release/idempotent release.

Live Premium GPT-5.5:

| Case | Kết quả | Latency | Tool path |
|---|---:|---:|---|
| Market daily sau scope minimization | pass/full | 0,51s | `get_market_daily_summary` |
| HPG CFO/CFI/CFF | pass/full | 0,54s | `get_financial_facts` |
| MBB–VCB profitability/valuation | pass/full | 0,59s | 2 × `get_financial_facts` |
| HPG margin outlook (successful synthesis sample, trước verifier-policy patch) | pass/full | 81,40s | DB baseline + AnySearch + 2 specialists + Manager; verifier attempt timeout |
| HPG margin outlook (sau verifier-policy patch, provider variance sample) | formal pass / safe degradation / unavailable | 110,24s | evidence đủ, Manager timeout 75s; verifier không schedule; không publish kết luận |

Artifacts:

- `output/ai_chat_eval/architecture_fix_live_20260717.json`
- `output/ai_chat_eval/architecture_fix_live_rerun_20260717.json`
- `output/ai_chat_eval/architecture_fix_hpg_final_20260717.json`
- `output/ai_chat_eval/research_hardening_free_final_matrix_20260717.json`
- `output/ai_chat_eval/research_hardening_premium_gpt55_r3_20260717.json`
- `output/ai_chat_eval/research_hardening_premium_boundary_retest_20260717.json`
- `output/ai_chat_eval/research_hardening_market_regime_direct_no_scenarios_20260717.json`

Báo cáo chi tiết: `AI_CHAT_RESEARCH_PATH_HARDENING_E2E_20260717.md`.

## Đánh giá production khách quan

Structured fact/comparison path đã gần release candidate: deterministic, nhanh, 0 LLM token và coverage theo atomic obligations.

Research/outlook path an toàn và hữu ích hơn nhưng chưa đạt SLO ổn định. Premium HPG outlook đã có tail **96,887 giây**; Free news/outlook trong ma trận cuối nằm trong khoảng **32,95–48,70 giây**. Formal evaluator có thể pass vì hệ thống degrade đúng, trong khi usefulness là `unavailable`; không được dùng pass rate đơn lẻ để tuyên bố production-ready.

## Release work còn lại

1. Cấu hình capacity trên environment thật trước release. Local readiness hiện fail đúng ba guard vì `AI_LLM_GLOBAL_INFLIGHT`, `AI_LLM_CHAT_INFLIGHT`, `AI_LLM_TRADINGAGENTS_INFLIGHT` đang bằng `0`; production templates đã đặt `4/2/2` nhưng phải xác nhận lại trên VPS.
2. Đặt và đo SLO riêng theo route: structured p95, research p95, safe-degradation rate, Manager-timeout rate. Premium research p95 hiện chưa đạt mục tiêu tương tác 60 giây.
3. Cập nhật macro released-series trong DB. Cho tới lúc đó, câu hỏi lãi suất + tăng trưởng tín dụng phải tiếp tục degrade an toàn; search không được âm thầm thay DB thành authoritative numeric fact.
4. Chạy soak/cancellation trên runtime triển khai thật (worker kill, client disconnect, provider timeout), không chỉ admission/release trực tiếp.
5. Chỉ promote production khi research route đạt usefulness threshold; safe degradation không được tính là successful answer.

Các mục này là release validation, không phải lý do để thêm multi-agent hay general workflow engine.
