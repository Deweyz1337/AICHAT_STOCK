# Trạng thái triển khai R4 song song

Ngày 05/10/2026, Asia/Saigon. Chat thực thi đã tiếp nhận plan, đọc nguồn kiến trúc/trust/runbook và bắt đầu lô nền additive. R4 chưa được bật; G2 vẫn G2_NOT_READY. Không commit/push, sửa .env, restart G2 hoặc ghi PostgreSQL knowledge.

## Tài liệu bàn giao

- [Kế hoạch triển khai song song](R4_PARALLEL_IMPLEMENTATION_PLAN_20261005.md): phạm vi, ranh giới R3/R4, phân công, mốc P0–P6, kiểm thử và điều kiện tích hợp.
- [ADR nền đã review](ADR_R4_ASYNC_RESEARCH_20261005.md): subset request/budget/usage/plan/run/checkpoint đã nghiệm thu bằng test synthetic.
- [Báo cáo review](R4_FOUNDATION_REVIEW_20261005.md): sửa code, giữ log thất bại, lý do sửa input test và giới hạn nghiệm thu.
- [Ticket persistence/recovery P2](R4_P2_PERSISTENCE_TICKETS_20261005.md): ranh giới transaction, lease, unknown cost và danh sách crash/concurrency acceptance; chưa triển khai storage.
- Baseline bảo vệ: output/r4_parallel_20261005/protected_baseline.json. Kiểm tra sau khi dừng agent: 19/19 file hiện hữu khớp baseline.

## Trạng thái công việc

| Phần | Trạng thái |
|---|---|
| Plan và chỉ dẫn | Đã tạo |
| ADR | Lead đã review interface nền và chốt ticket/file ownership; review thêm RFC3339/UTC/finalization reserve |
| P0/P1 implementation và test | Subset request/budget/plan/run/checkpoint đã nghiệm thu 27/27; P0/P1 toàn mốc còn thiếu |
| P2 | P2-01 authority/lease/cost thuần đã nghiệm thu 14/14; persistence/recovery chưa làm |
| P3–P6 | Backlog theo phụ thuộc; chưa nghiệm thu |
| Database, service, serving route và R3/G2 | Không bị R4 sửa; workspace R3/G2 tiếp tục có thay đổi riêng |

## Cấu hình yêu cầu cho chat mới

- Chat đích đã tạo: Triển khai R4 song song với R3; thread ID 01a10c86-c49d-7c12-ae78-7557c583ae27, host local, project AICHAT_STOCK.
- Lead: gpt-6.1-sol, reasoning xhigh.
- Coding/test/high volume: gpt-6-luna, reasoning max; Sol chia ticket và review.
- Người dùng yêu cầu Fast cho cả hai. Công cụ tạo chat/spawn hiện không có tham số service tier và không trả xác nhận tier thực tế. Chưa xác minh Fast; không thay cấu hình tài khoản toàn cục để tránh ảnh hưởng chat R3.

## Lô nền đã review ngày 05/10/2026

P0/P1 subset và P2-01 bắt đầu/nghiệm thu local ngày 05/10/2026. P0/P1/P2 toàn mốc chưa có ngày kết thúc vì các phần thiếu chưa đạt gate.

Baseline bắt đầu: 19/19 khớp, evidence `output/r4_parallel_20261005/protected_check_start.json`; HEAD vẫn 8d7c2d4 trên codex/g2-chat-runtime-checkpoint-20261005. Có thay đổi R3/G2 chưa commit và các thay đổi UI snapshot ngoài 19 file baseline; tất cả ngoài ownership R4.

| Owner | Model/effort đã yêu cầu qua spawn | File ownership |
|---|---|---|
| Lead Sol | gpt-6.1-sol/xhigh theo cấu hình chat bàn giao | ADR, status, ticket P2 và báo cáo review |
| r4_foundation_coder | gpt-6-luna/max, fork_turns=none | domain/research_contracts.py; application/research/{__init__,budget,lifecycle,checkpoints}.py |
| r4_foundation_tests | gpt-6-luna/max, fork_turns=none | tests_research_contracts.py, tests_research_lifecycle.py; schema và fixtures nghiên cứu v1 |
| r4_execution_coder | gpt-6-luna/max, fork_turns=none | domain/research_execution.py; application/research/execution.py |

Owner test độc lập đã viết thêm `tests_research_execution.py` cho P2-01; không sửa implementation của hai coder. Cả ba subagent đều dùng model/effort được chỉ định riêng qua spawn, không kế thừa Sol.

Fast vẫn chưa xác minh: spawn không có service_tier và không trả tier thực tế. Đã đọc [official OpenAI Fast mode docs](https://developers.openai.com/api/docs/guides/fast-mode); metadata tier khả dụng không chứng minh tier xử lý. Kiểm tra UI qua computer-use dừng ở list_apps: cửa sổ có tên ChatGPT; [SKILL.md](C:/Users/PC/.codex/plugins/cache/openai-bundled/computer-use/26.930.31730/skills/computer-use/SKILL.md) yêu cầu theo guidance có quy tắc “Do not automate the ChatGPT desktop app UI”. Không đọc/chụp/điều khiển cửa sổ đó, không đổi cấu hình tài khoản/chat R3.

Môi trường `.venv`: Python 3.12.10; jsonschema, tzdata, Django, psycopg, Redis và Celery đã có. Test dùng unittest và dữ liệu synthetic; không có live LLM.

Bằng chứng cuối: `research_tests_lead_final.log` pass 41/41 (27 nền + 14 P2-01), gồm ma trận 100 transition, schema/domain distinction, plan một LLM call, cancellation/deadline/checkpoint, DST-fold/UTC-underflow, lease epochs và unknown cost/Decimal precision. `coexistence_regression_lead_002.log` pass 71/71 và aiagents_imported=False; harness không tạo DB. Test thuần/synthetic không chứng minh readiness concurrent runtime.

Giữ nguyên các log thất bại `foundation_tests_lead_001.log`, `coexistence_regression_lead_001.log`, `research_tests_lead_003.log`. Lead xác nhận các sửa input/helper/harness theo ADR; không hạ expected policy output, đổi gold nguồn hay sửa file R3. Các lỗi constructor/datetime được sửa trong implementation có owner riêng.

Review đã sửa constructor nhận obligation rỗng, giới hạn cú pháp datetime wire, chuyển so sánh deadline sang UTC và chặn UTC underflow bằng lỗi domain. Policy Decimal của P2-01 dùng millionth internal credits, giới hạn amount/attempt count và context số học riêng; không có giá thật hoặc debit.

Baseline cuối: 19/19 khớp (`protected_check_final.json`); HEAD vẫn 8d7c2d4. `application/factory.py` có diff mới cho G2 financial snapshot trong lúc R3/G2 đang làm; file này ngoài ownership R4 và không bị sửa/hoàn nguyên bởi các agent R4.

Danh sách 13 file source/test/schema của lô đã được pin hash trong `accepted_source_inventory.json`; không có thay đổi sau acceptance. Các micro-ticket Luna đã dừng sau review; không có agent R4 tiếp tục ghi file ngoài phiên nghiệm thu này.

Phần còn thiếu để kết luận đầy đủ P0/P1: evidence/reference/admission/finding/artifact/event/API contracts, source authorization, evidence port/fixture adapter và completion acceptance. P2 cần durable transaction/outbox/fencing/reconciliation và PostgreSQL/Redis test cô lập. Pass unittest hay SQLite không thay các gate này.

Bước tiếp theo theo phụ thuộc: bổ sung evidence/authorization/finding/artifact contracts và adapter giả cho phần P0/P1 còn thiếu; sau đó P2-02 storage additive và P2-03 transactional repository. Không cần đợi toàn bộ R3; chỉ kết luận dùng graph mới cần release/dữ liệu/coverage R3 tương ứng. Catalog và capability R4 giữ off.
