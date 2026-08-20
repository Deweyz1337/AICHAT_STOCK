# R2 pre-deploy readiness

Ngày: 2026-07-23

Candidate: `r2-financial-note-cell-candidate-20260723`
Kết luận: phần kỹ thuật local đã tiến xa tới pre-deploy; production release
chưa được phép.

## Typed-table QA V2 addendum — 2026-07-24

Kiến trúc R2 đã được bổ sung đường xử lý bảng tài chính có kiểu dữ liệu:

1. parser giữ nguyên row/column hierarchy, unit, period, position và trạng thái
   dash/blank/reference;
2. query plan có kiểu và clarification fail-closed;
3. candidate selection tách table → row → column → cell;
4. lookup, comparison và aggregation chạy deterministic;
5. mọi số công bố phải đi qua verified claim ledger và execution trace;
6. generation chỉ được phép cho summary/composition và bị chặn nếu xuất hiện số
   hoặc citation không được ledger hỗ trợ;
7. Chat adapter nằm sau
   `AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED`, mặc định production là `False`;
8. local E2E profile bật cờ này; chưa có deploy hay thay đổi VPS.

Embedding BGE-M3 hiện tại được giữ lại. Typed-table V2 chỉ bổ sung metadata cấu
trúc trên cùng chunk, nên không re-embed khi content hash, model revision,
dimension và preprocessing vẫn trùng khớp. Nếu một trong các điều kiện này
khác, bundle phải fail validation và tạo index generation mới.

Gate bổ sung trước release:

- validator bundle V2 phải pass;
- 20/20 HTTP/SSE hoàn thành, 0 internal error;
- 0 numeric claim thiếu citation/lineage;
- 0 reference/code cell được công bố như giá trị;
- 0 phép tính thiếu execution trace;
- human review toàn bộ câu trả lời `full` mới và mọi trạng thái
  `clarify`/`review_required`/`insufficient`;
- production feature flag vẫn tắt cho đến khi Product, Data/Risk và Ops ký.

### Kết quả nghiệm thu local mới nhất

| Gate typed-table V2 | Kết quả |
|---|---:|
| Audited Markdown source | 293/293 tài liệu, hash manifest khớp |
| Materialization | 24.288 bảng; 23.938 searchable; 350 unresolved fail-closed |
| Parser/materialization errors | 0 |
| Full `ai_chat` + `ai_knowledge` SQLite suite | 239/239 |
| Investor HTTP/SSE E2E | 20/20 transport; 20/20 product |
| E2E latency | mean 172,7 ms; median 164,5 ms; p95 241 ms |
| Request-time model calls | LLM 0; embedding 0; reranker 0 |
| Accepted verified claims | 81/81 có source cell và execution trace |
| Bundle validator | pass; 0 failure |
| PostgreSQL release dump | đã tạo local |
| Production/VPS | chưa thay đổi; chưa deploy |

Các tối ưu trước đây vẫn được giữ: VAS/industry table profiling, cấu trúc
heading/table, lexical/hybrid retrieval, structure prior, entity/financial
aliases, ambiguity gates, exact-cell evidence và BGE-M3 index. Typed-table V2
không thay thế các lớp này; nó bổ sung canonical row/column hierarchy,
deterministic execution và claim verification. Đặc biệt, các hàng nhóm như
`Nguyên giá → Số dư đầu kỳ` và
`Khấu hao lũy kế → Số dư đầu kỳ` nay được giữ nguyên trong cell, claim và
citation thay vì bị flatten thành cùng một nhãn.

Release candidate local nằm tại
`output/ai_knowledge_release/r2_typed_table_v2`. Bundle bao gồm manifest,
typed tables, embedding contract BGE-M3 được reuse, E2E gốc, báo cáo benchmark,
human review, accepted claims, validation report và PostgreSQL dump. Đây là
artifact sẵn sàng cho vòng phê duyệt pre-deploy, không phải bằng chứng rằng
production release đã được cấp phép.

## Báo cáo 10 đầu việc

| # | Đầu việc | Kết quả hiện tại | Release gate |
|---:|---|---|---|
| 1 | Audit source và independent review | AI pre-review 180 cases: 66 clear, 114 cần human confirmation, 0 automated failure; hai immutable review packets đã sẵn sàng | Chờ hai reviewer thật |
| 2 | Product-owner/investor UAT | 64 positive exact-cell 100%; 56 ambiguity/OOD xử lý an toàn 100% | Đạt development |
| 3 | Adjudicate và sửa parser/planner | Sửa paraphrase tài chính, title/row/period scoping, comparison và generic ambiguity; source benchmark 180/180 | Đạt development; human disagreement chưa thể adjudicate |
| 4 | Freeze candidate | Manifest và SHA-256 artifacts đã tạo | Chưa freeze vì #1 và #3 human còn mở |
| 5 | Sealed holdout | 60 cell cases vẫn sealed, chưa chạy | Chưa mở; đồng thời chưa đạt yêu cầu R2 tổng thể N>=300 approved cases |
| 6 | Embedding/hybrid/reranker decision | BGE-M3 giữ làm staged hybrid candidate; reranker bị loại khỏi synchronous ASGI | Đã chốt candidate, holdout vẫn bắt buộc |
| 7 | Evidence-bound answer composer và Chat port | Đã nối feature-gated document port; claim giữ raw/normalized/scaled/sign/unit/page/citation | Đạt local; route mặc định tắt |
| 8 | E2E, ACL, safety, failure và load | 154 backend tests pass; malformed metadata/prompt-like source fail closed; ACL/ticker/answer-eligible được test; core load 360 requests đã đo | Concurrent PostgreSQL+ASGI staging còn thiếu |
| 9 | Persistence, rollback và operations | PostgreSQL 16 local: 97 tests pass; backup/restore `14|14|983|983|3|983`; migration rollback 0 bảng, reapply 6 bảng | Source rights/retention và release rollback staging cần chủ sở hữu duyệt |
| 10 | Release decision và deploy | Machine-readable manifest/validator đã tạo; feature flag off; 0 answer-eligible versions | Dừng trước deploy theo yêu cầu |

## Kết quả định lượng hiện tại

| Bộ kiểm thử | Kết quả |
|---|---:|
| Source-derived development | 180 positive, exact cell 100% |
| Source-derived negative | 60, abstention 100% |
| Investor-authored UAT | 64 positive, exact cell 100% |
| Investor ambiguity/OOD | 56, safe behavior 100% |
| Structured table retrieval trên UAT | Hit@5 100%, Recall@30 100% |
| Backend SQLite/isolation tests | 154/154 |
| PostgreSQL ai_knowledge tests | 97/97 |
| Answer-core microbenchmark | mean 295 ms; p95 612 ms; 3,39 req/s single process |
| Local knowledge state | 14 active versions; 983 searchable chunks; 0 answer-eligible |

Các con số development chứng minh regression safety và consistency, không
được gọi là production accuracy trước independent review và holdout.

## Những gì đã chủ động không làm

- Không mở 60-case sealed holdout để tuning.
- Không tự gắn nhãn “human approved”.
- Không bật `answer_acceptance` khi source rights chưa duyệt.
- Không load BGE-M3/reranker trong ASGI.
- Không push active index, không bật feature flag, không deploy.

## Blockers trước khi có thể deploy

1. Hai reviewer độc lập hoàn tất packet và ký reviewer identity.
2. Adjudicate toàn bộ disagreement; rebuild artifacts nếu evidence thay đổi.
3. Mở rộng approved holdout để đáp ứng N>=300 của R2 route/locale hoặc có ADR
   điều chỉnh threshold được Product/Risk ký.
4. Freeze code/config/model/index/query set/threshold và cập nhật SHA-256.
5. Chạy sealed holdout đúng một lần; candidate fail thì tạo candidate version
   mới, không tune trên cùng holdout.
6. Duyệt source rights, retention, citation display và tenant ACL.
7. Chạy concurrent PostgreSQL+ASGI load/cancel/failure test trên staging.
8. Rehearse release artifact rollback và xác nhận RPO/RTO.
9. Product, Data/Risk và Ops ký release.
10. Sau đó mới cho phép deploy; tài liệu này không cấp quyền deploy.

## Artifacts điều khiển release

- `contracts/ai_knowledge/v1/r2_release_candidate.v1.json`
- `scripts/validate_r2_release_readiness.py`
- `output/ai_knowledge_eval/r2_release_readiness_20260723.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/financial_cell_benchmark_dev_eval.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/investor_authored_cell_uat_eval.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/answer_core_load_20260723.json`

Validator phải trả `release_ready=false` cho đến khi mọi required gate được
chứng minh bằng artifact và người có thẩm quyền ký. `--allow-blocked` chỉ dùng
để xác nhận manifest hợp lệ trong giai đoạn chuẩn bị; không phải release bypass.

## Fresh-50 HTTP/SSE mở rộng — 2026-07-25

Bộ 50 câu mới được tạo độc lập với fresh-20, phủ 30 ticker mới và 20 ticker cũ
với semantic target mới. Mỗi case có document version, table, row, column và
source line đã review trước khi chạy. Canonical run:
`r2-fresh50-canonical-5dc24a024f`.

Một lượt chẩn đoán ban đầu (`r2-fresh50-425b7fc52a`) bị loại khỏi đánh giá
product vì runner không gửi capability R2, khiến phần lớn câu rơi về R1.
Regression test sau đó xác nhận request R2 phải mang
`capability_id=document_explanation`. Admission được sửa để chỉ mở capability
gated này khi `AI_CHAT_R2_DOCUMENT_ENABLED=True`; mặc định và production flag
off vẫn trả `CAPABILITY_DISABLED`.

| Fresh-50 gate | Kết quả |
|---|---:|
| HTTP/SSE transport | 50/50 |
| Automated product gate | 20/50 |
| Human adjudication | complete; 0 pending |
| Accepted | 23/50 |
| Product defects | 27/50 |
| Source/metadata defects | 0 |
| Golden corrections | 0 |
| Answer states | 15 full; 12 review_required; 14 insufficient; 9 clarify |
| Latency | mean 201 ms; median 178 ms; p95 348 ms; max 480 ms |
| Request-time model calls | LLM 0; embedding 0; reranker 0 |
| Cleanup | complete |
| Production/VPS | không thay đổi; chưa deploy |

Ba mismatch trạng thái safety được reviewer chấp nhận vì `clarify` và
`review_required` đều fail-closed đúng với cell dấu gạch mơ hồ. Hai mươi bảy
product defect còn lại tập trung ở bốn nhóm:

1. `no_eligible_cells` dù exact source cell tồn tại;
2. ambiguity giữa candidate khác giá trị chưa được row/column semantics giải
   quyết;
3. số hợp lệ bị nhận nhầm thành dash;
4. chọn sai dòng tổng/dòng con hoặc chưa thực thi comparison/table summary.

Vì vậy kết quả fresh-20 20/20 chỉ còn là regression evidence cho phạm vi cũ,
không được dùng làm tuyên bố coverage sản phẩm. Fresh-50 là bằng chứng mới cho
thấy candidate hiện **chưa production-ready**. Raw và reviewed reports nằm tại:

- `output/ai_chat_eval/r2_typed_table_v2_fresh50/r2-fresh50-canonical-5dc24a024f.md`
- `output/ai_chat_eval/r2_typed_table_v2_fresh50/r2-fresh50-canonical-5dc24a024f-reviewed.md`

Ưu tiên kỹ thuật tiếp theo là sửa bốn nhóm defect trên development cases,
thêm regression cho từng họ bảng/ngành, rồi chạy một fresh suite mới. Không
tune hoặc chạy lại cùng fresh-50 để biến nó thành holdout; bộ này từ nay là
development regression set.

## Evidence-first final verification — 2026-07-26

Phần này thay thế kết luận Fresh-50 `20/50` ở trên đối với **code candidate
hiện tại**. Fresh-50 đã trở thành development regression set sau lần chạy đầu;
không được xem lại như sealed holdout.

### Kết quả development và post-fix suite

| Gate | Kết quả |
|---|---:|
| Fresh-50 development regression | transport 50/50; product 50/50 |
| Fresh-50 answer states | 39 full; 10 review_required; 1 insufficient |
| Fresh-50 latency | p95 633 ms |
| Post-fix raw run, trước remediation | transport 20/20; product 6/20 |
| Post-fix final development regression | transport 20/20; product 20/20 |
| Post-fix final answer states | 18 full; 2 review_required |
| Post-fix final latency | mean 137,1 ms; median 135,5 ms; p95 180 ms; max 197 ms |
| Request-time model calls | LLM 0; embedding 0; reranker 0 |
| Manual source-cell audit | 0 wrong-cell publication |
| Accepted claims có source + trace | 52 |
| Backend verification | 305/305 |
| Frontend type-check/build | passed |

Hai trạng thái `review_required` là hành vi fail-closed với ô dấu gạch, không
phải câu trả lời số bị sai. Một golden anchor được sửa từ một source line thành
hai source lines vì câu hỏi yêu cầu hai dòng; đây là lỗi fixture, không phải thay
đổi đáp án sản phẩm. Raw post-fix run `6/20` được giữ nguyên làm bằng chứng
unbiased trước remediation.

Các root cause đã sửa gồm:

1. planner hiểu rõ phép cộng, so sánh đầu kỳ/cuối kỳ, tóm tắt bảng, ngày tiếng
   Việt, nhóm tài sản và ngành cho vay;
2. parser giữ multi-row header, lan truyền grouped date header và tách đúng cột
   `Triệu VND` với `%`;
3. candidate/executor ưu tiên coordinate tài chính, đơn vị được yêu cầu và bảng
   thành phần giàu thông tin hơn;
4. release reporting giữ riêng claim lineage theo execution trace.

Đặc biệt, bảng VPB có cùng header ngày cho cột tiền và tỷ lệ đã được
materialize đúng: `Xây dựng` tại `31/3/2026` giữ `60.019.424 Triệu VND`, còn
ô kế bên giữ `5,77%`. Không rebuild chunk content và không encode lại embedding.

### Release bundle cục bộ

Bundle: `output/ai_knowledge_release/r2_typed_table_v2/`

| Thành phần | Kết quả |
|---|---:|
| Documents | 293 |
| Typed tables | 24.288 |
| Searchable tables | 23.938 |
| Unresolved tables | 350 |
| Embedding | `BAAI/bge-m3`, revision `5617a9f...`, 1.024 dimensions |
| Chunk content rebuilt | false |
| Embeddings rebuilt | false |
| Bundle validation | valid; 0 failures |
| Human reviews | 20 accepted; 0 pending |

Executable code trong manifest được pin tại commit
`570583dbc7d0bff278857cab2fbbe33bccaa0d57`. Documentation commit có thể theo
sau mà không làm thay đổi runtime payload.

Artifacts chính:

- `output/ai_chat_eval/r2_typed_table_v2_fresh50/r2-evidencefirst-fresh50-final-f6749dd381.json`
- `output/ai_chat_eval/r2_typed_table_v2_postfix/r2-postfix-fresh-0cf45adc42.json`
- `output/ai_chat_eval/r2_typed_table_v2_postfix_remediation2/r2-postfix-remediation2-51d6a8867a.json`
- `output/ai_knowledge_release/r2_typed_table_v2/release_manifest.json`
- `output/ai_knowledge_release/r2_typed_table_v2/human_review.json`
- `output/ai_knowledge_release/r2_typed_table_v2/validation_report.json`

### Operational invariants và quyết định

```text
deployment_executed=false
production_database_modified=false
pending_review=0
cleanup_completed=true
```

Kết luận kỹ thuật: candidate cục bộ đã đạt gate evidence-first đã định nghĩa
cho typed-table R2 và đủ điều kiện chuyển sang bước predeploy handoff. Kết luận
này không phải quyền release: chưa push, chưa sửa VPS, chưa bật production flag
và chưa deploy. Các phê duyệt Product/Data-Risk/Ops cùng staging/rollback gate
vẫn phải hoàn thành trước production nếu tổ chức yêu cầu.
