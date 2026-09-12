# Đánh giá semantic router GLM-5.3-Flash — shadow mode

Ngày chạy: 2026-09-06  
Phạm vi: chỉ `backend/ai_chat`; không dùng hoặc thay đổi Trading Agent.

## Kiến trúc được kiểm thử

```text
User query
  -> explicit capability (nếu có thì bypass LLM)
  -> deterministic entity resolution
  -> GLM-5.3-Flash semantic compiler
  -> schema/whitelist validation
  -> obligation candidates
  -> deterministic coverage resolver
  -> R1 / R2 / R3 / R2+R3 / R4
  -> obligation and evidence validation
  -> answer hoặc fail-closed
```

Trong `shadow`, GLM được gọi và ghi telemetry nhưng obligation deterministic vẫn điều khiển route. Chỉ khi chuyển sang `primary`, semantic obligations hợp lệ và đạt ngưỡng confidence mới được dùng; code vẫn quyết định route theo coverage và vẫn fallback deterministic khi provider lỗi.

## Cấu hình đã xác nhận

- Base URL: `https://api.b.ai/v1`
- Model: `glm-5.3-flash`
- Mode: `shadow`
- Reasoning effort: `low`
- Timeout: `30s`
- Output budget: `2048`
- API key chỉ nằm trong `.env`, được Git ignore và không xuất hiện trong report/log.

GLM-5.3-Flash luôn bật reasoning, hỗ trợ `low`, `high`, `max` và JSON structured output. B.AI hướng dẫn retry/backoff khi gặp HTTP 429, nhưng retry đồng bộ không được bật vì có thể làm latency chatbot vượt quá giới hạn chấp nhận được. Tham khảo [GLM-5.3-Flash](https://docs.b.ai/llmservice/models/glm-5-3-flash/) và [B.AI API Reference](https://docs.b.ai/llmservice/api/).

## Các bộ kiểm thử

| Bộ | Chế độ | Số case | Semantic success | Answered | Answered có evidence | Avg end-to-end |
|---|---|---:|---:|---:|---:|---:|
| System natural | live, baseline 768 tokens | 160 | 72 (45.0%) | 22 | 22/22 | 5.24s |
| Finance additional | live, baseline 768 tokens | 100 | 82 (82.0%) | 12 | 12/12 | 8.46s |
| R3 readiness | live, 2048 tokens | 100 | 98 (98.0%) | 17 | 17/17 | 8.07s |
| R3 graph readiness | live, 2048 tokens | 240 | 219 (91.25%) | 95 | 95/95 | 10.53s |
| R3 graph readiness | static router, simulated exact coverage | 240 | không gọi LLM | — | — | — |

Tổng live: 600 case. Không dùng hai định dạng `.txt` và `.jsonl` của cùng một catalog như hai bộ độc lập.

Regression code: 742/742 test pass, 3 skipped.

## Kết quả A/B output budget

Baseline 100 câu có 18 semantic fallback:

- 10 `empty_content_length`
- 3 `invalid_content_json_length`
- 4 `invalid_obligation_count`
- 1 `unsupported_operation`

Chạy lại đúng 18 case với 2.048 tokens:

- 14/14 lỗi do cắt output được loại bỏ.
- Bốn follow-up provenance vẫn thiếu obligation.
- Sau khi bổ sung rule “source/period/scope/audit/evidence follow-up -> document_fact” và bắt buộc ít nhất một obligation, 5/5 case provenance chạy thành công.

Kết luận: 768 tokens không đủ cho model luôn-think; 2.048 tokens giải quyết phần cắt output nhưng tăng latency/token usage.

## Kết quả R3 live

- 240/240 turn hoàn tất.
- Semantic planner: 219 `shadow`, 21 fallback.
- Lỗi: 18 `request_timeout`, 1 `unresolved_entity`, 1 `empty_content_length`, 1 `relationship_predicate_required`.
- Route được ghi nhận: 79 R3, 149 R2, 12 R3+R2.
- Expected route thô: 52/240; trong đó:
  - Expected R3: 48/136 có R3.
  - Expected R2+R3 fusion: 4/88 có đủ hai route.
  - 16 fail-closed/clarify case không nên tính bằng phép so sánh route literal.

Static router với exact coverage giả lập tạo R3 candidate cho 224/224 case cần graph. Vì vậy khoảng cách giữa static và live chủ yếu đến từ coverage/release thực tế và fallback policy, không phải chỉ từ intent compiler.

Graph release active hiện tại:

- Release: `r3-fpt-initial-20260905-v1`
- 23 entities, 21 relations, 21 evidence receipts.
- Chỉ có FPT: 7 HĐQT, 3 ban điều hành, 7 công ty con, 4 công ty liên kết.

Do đó, các câu VNM/MWG/REE/GMD/PVD/SSI/VCB/BVH/HPG thường phải fallback R2 hoặc abstain. Metadata hiện gọi route đã thử là `selected_routes` ngay cả khi coverage là `none`; tên này có thể gây hiểu nhầm và nên được tách thành `attempted_routes` và `answering_routes`.

## Quyết định

Chưa chuyển sang `primary`.

Lý do:

1. Live R3 còn 8,75% semantic fallback, chủ yếu timeout 30 giây.
2. Latency trung bình 8–10,5 giây dù đây mới là bước routing.
3. GLM-5.3-Flash luôn reasoning; trung bình khoảng 747–820 tokens cho một semantic plan thành công.
4. Graph active chỉ phủ FPT nên primary routing chưa cải thiện được answer coverage cho phần còn lại.
5. Chưa có gold grading tự động cho tính đúng số liệu, kỳ, đơn vị, hợp nhất/riêng lẻ, kiểm toán và completeness.

## Thứ tự công việc tiếp theo

### P0 — trước khi primary

1. Giữ `shadow`; đặt latency/error SLO và circuit breaker cho semantic planner.
2. Tách `attempted_routes`, `coverage-qualified_routes`, `answering_routes` trong telemetry.
3. Stage và duyệt graph cho các issuer trong catalog qua identity, temporal, source-rights, relation-evidence và completeness gate; tạo release mới thay cho FPT-only release.
4. Rerun 240 live và yêu cầu route/evidence/completeness theo từng suite, không chỉ tổng số.
5. Gold-review các câu đã trả lời để kiểm tra financial truth.

### P1 — tối ưu semantic routing

1. Chỉ gọi LLM cho câu mơ hồ hoặc multi-intent; route rõ ràng vẫn dùng compiler rẻ/nhanh.
2. Thử model/classifier không always-on reasoning cho first-pass; giữ GLM làm second-pass.
3. Mở rộng typed schema cho provenance, temporal reference, coreference và fusion thay vì ép tất cả vào `document_fact`.
4. Thêm offline replay để so sánh deterministic obligations với semantic obligations mà không gọi lại R2/R3.

### P2 — primary canary

Chỉ bật canary khi semantic success, p95 latency, route agreement, evidence binding và gold answer accuracy đạt ngưỡng đã định. Canary phải có deterministic fallback, kill switch và không dùng chung API key/config với Trading Agent.

## Artifacts

- `output/ai_chat_eval/glm53_shadow/system_natural_160_20260906T184343.json`
- `output/ai_chat_eval/glm53_shadow/finance_catalog_20260906T190556.json`
- `output/ai_chat_eval/glm53_shadow/finance_catalog_20260906T193623.json`
- `output/ai_chat_eval/glm53_shadow/r3_live_20260906T195601.json`
- `output/ai_chat_eval/glm53_shadow/r3_static_router_20260906.json`

Các artifact là diagnostic report, không phải chứng nhận độ đúng tài chính.
