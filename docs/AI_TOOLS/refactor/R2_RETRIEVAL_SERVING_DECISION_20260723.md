# R2 retrieval và serving decision

Ngày: 2026-07-23
Trạng thái: candidate decision; chưa cho phép production deploy

## Kết luận

R2 không chọn một model để xử lý mọi query. Serving được chia theo bản chất
công việc:

1. Tra một khoản mục/cell trong thuyết minh: PostgreSQL lexical/metadata tạo
   candidates, structure prior và deterministic cell selector quyết định kết
   quả.
2. Câu hỏi paraphrase rộng, composition hoặc source trace: hybrid lexical +
   BGE-M3 được giữ làm candidate mở rộng recall.
3. BGE reranker không chạy đồng bộ trong ASGI trên VPS CPU hiện tại.
4. Mọi câu trả lời có số liệu phải đi qua unit/sign/period/citation gate. Dense
   retrieval hay LLM không được tạo hoặc sửa số.
5. R3 chỉ nhận verified evidence có provenance; không xây graph từ answer text.

## Bằng chứng đo được

| Candidate | Chất lượng development | Tài nguyên/độ trễ đo được | Quyết định |
|---|---|---|---|
| Structured table + cell selector | UAT Hit@5 100%; exact cell 100%; negative 100% | Không load model; answer-core microbenchmark mean 295 ms, p95 612 ms khi quét evidence đã preload của cả tài liệu | Serving path cho point lookup |
| BGE-M3 dense | Hit@5 75%; Hit@10 85%; MRR@10 0,6163 trên 20 query pilot | Load 112,5 s; peak RSS 2.466 MB; query encode 11,07 q/s; document encode 0,279 doc/s | Chỉ dùng index/background và candidate expansion có version |
| Hybrid lexical + BGE-M3 | Hit@10 90%; MRR@10 0,6234 trên pilot; broad simulation tốt hơn dense-only | Phải giữ exact model revision, 1024 dimensions, preprocessing và normalized cosine cùng index | Candidate cho broad retrieval, chưa là dependency của cell lookup |
| BGE reranker | Rerank top-30 đạt Hit@10 95%, MRR 0,689 trên 20 query development | Load 112,2 s; 600 pairs mất 1.351,2 s; 0,444 pair/s; peak RSS 2.779 MB | Không chạy synchronous trên VPS CPU |

Các số trên thuộc các bộ development khác nhau, không được so sánh như một
leaderboard thống nhất và không thay thế approved holdout.

## Kiến trúc serving đã khóa

```text
Chat request
  -> capability/tenant/ticker gate
  -> PostgreSQL ACL + answer-eligible filter
  -> lexical/metadata candidates
  -> table reconstruction
  -> deterministic planner + cell selector
  -> evidence-bound composer
  -> claims + exact citation receipt
```

Feature flag là `AI_CHAT_R2_DOCUMENT_ENABLED`, mặc định tắt. ASGI không load
embedding hoặc reranker. Nếu BGE-M3 được bật sau gate, query embedding phải ở
process/service tách biệt và phải trỏ đúng immutable index generation. Không
mix model, revision, dimension hoặc preprocessing giữa query và document.

### Cập nhật local E2E ngày 2026-07-24

Deterministic point-lookup serving đã được nối thêm các lớp bảo vệ sau:

- parse và lọc sớm `period_end`, report type và consolidation scope;
- fallback cùng kỳ khi metadata report type của nguồn không nhất quán;
- ưu tiên bảng thuyết minh chi tiết, hạ formal-statement index table;
- chuẩn hóa tiêu đề có số note và từ số kèm số trong ngoặc;
- loại cột mã số/STT/Thuyết minh/note reference khỏi financial values;
- gắn document period cho cột `Số cuối kỳ`, không tự gắn cho `Số đầu kỳ`;
- deduplicate cell evidence trước selector;
- phần trăm tại cell không kế thừa đơn vị tiền của bảng;
- query mở đầu bằng `Trong ...` không còn làm topic splitter lỗi.

Fresh-20 Chat E2E sau thay đổi đạt 20/20 turn hoàn tất, 0 internal error,
5 evidence-bound answer được human review chấp nhận, mean 224,4 ms và p95
327 ms. Kết quả chi tiết:
`output/ai_chat_eval/r2_e2e_20_20260724/r2-e2e20-b6ff5b337a.md`.

Kết quả này chưa cấp quyền production: 15/20 câu còn fail-closed vì ambiguity,
row/column orientation, unit/value review hoặc chưa đủ period evidence.
BGE-M3/hybrid vẫn không được load trong ASGI và chưa được kích hoạt bởi cập
nhật này.

## Phạm vi ngôn ngữ

Document explanation pilot chỉ công bố locale `vi`. Tên doanh nghiệp/ngành/sự
kiện đã có i18n trong structured database không đồng nghĩa thuyết minh BCTC đã
có retrieval judgments và answer composer cho `en`, `zh-CN`, `zh-TW`.

## Performance action

Microbenchmark 360 requests trên evidence đã preload cho thấy p95 612 ms và
3,39 requests/s ở một process. Đây chưa phải capacity của PostgreSQL/ASGI.
Trước release cần:

- chỉ đưa top-K table candidates vào selector, không quét cả document;
- đo PostgreSQL FTS, connection pool và concurrent ASGI trên staging;
- đặt timeout/circuit breaker và giữ fail-closed;
- nếu hybrid được bật, benchmark query embedding service riêng;
- chỉ thêm reranker khi có model nhỏ hơn hoặc inference service đáp ứng latency
  và memory budget đã ký.

## Rollback

- Tắt `AI_CHAT_R2_DOCUMENT_ENABLED` để ngắt route tức thời.
- Index được publish theo generation và atomic active pointer; giữ previous
  active generation.
- Parser/evidence/composer đều có version trong receipt.
- Không promote document chưa đạt `answer_acceptance=accepted`.
