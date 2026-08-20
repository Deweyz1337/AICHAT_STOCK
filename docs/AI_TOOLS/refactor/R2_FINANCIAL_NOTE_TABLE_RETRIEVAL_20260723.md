# R2 — Table-aware retrieval cho thuyết minh báo cáo tài chính

> Trạng thái: `page-table/v2 và shadow evaluation đã triển khai local; chưa
> promote, chưa đổi active index`
>
> Phạm vi: các bảng nhỏ và bảng tiếp diễn trong thuyết minh BCTC VN100
>
> Không thay đổi quyết định model: BGE-M3 vẫn là dense candidate đã pin; không
> thêm reranker vào kiến trúc serving.

## 1. Quyết định

R2 không tiếp tục coi một trang là đơn vị retrieval duy nhất. Kiến trúc mục tiêu
dùng hai lớp evidence:

1. `parent page chunk` giữ nguyên trang nguồn, dùng cho provenance, đọc lân cận
   và fallback;
2. `financial note table chunk` giữ nguyên từng bảng Markdown, gắn note/title,
   header, row label, đơn vị, reporting profile và liên kết ngược về page chunk.

Không xây template cứng theo từng doanh nghiệp. Hệ thống dùng:

- **source truth:** raw Markdown, page, line span, heading và bảng gốc;
- **reporting profile:** chế độ/mẫu do chính tài liệu khai báo, có hiệu lực theo
  kỳ báo cáo;
- **table family mềm:** inventory, deposits, FVTPL, related parties, segment...
  chỉ dùng cho query expansion/ranking, không được coi là kết luận kế toán;
- **company variation:** title/header/row label gốc luôn được giữ và có trọng
  số retrieval cao hơn alias chuẩn.

## 2. VAS và chế độ kế toán được dùng như thế nào

“VAS” không đồng nghĩa với một layout Markdown duy nhất. Cần tách:

- Chuẩn mực kế toán: nguyên tắc ghi nhận, trình bày và thuyết minh;
- chế độ kế toán/mẫu biểu: cấu trúc báo cáo áp dụng theo loại hình doanh nghiệp;
- tài liệu thực tế: có thể thêm/bớt chỉ tiêu, đổi wording, tách/gộp bảng và có
  layout riêng của kiểm toán viên/doanh nghiệp.

Taxonomy v1 vì vậy là **layered**, không phải một cột `sector`:

| Lớp | Ví dụ trong corpus | Cách sử dụng |
|---|---|---|
| Base regime | TT 200/2014 cho kỳ trước 2026; TT 99/2025 cho năm tài chính bắt đầu từ 2026 | alias, tên báo cáo, temporal metadata |
| Consolidation overlay | TT 202/2014; từ 2026 có TT 43/2026 sửa đổi/bổ sung | phân biệt riêng/hợp nhất và thay đổi presentation |
| Specialized regime | TCTD, CTCK, bảo hiểm | table-family prior và vocabulary chuyên ngành |
| Source-declared form | B05/TCTD-HN, B09-CTCK, B09-DN/HN, B09a-DN/HN | tín hiệu cấu trúc mạnh nhưng không hard-filter |
| Company formatting | heading, table title, columns, row labels thực tế | source truth và citation |

Nguồn pháp lý chính thức cho thấy:

- TT 99/2025 có hiệu lực từ 01/01/2026, áp dụng cho năm tài chính bắt đầu từ
  hoặc sau ngày đó và thay TT 200/2014; doanh nghiệp vẫn có quyền bổ sung chỉ
  tiêu phù hợp với hoạt động nhưng phải thuyết minh thay đổi
  ([Bộ Tài chính](https://www.mof.gov.vn/tin-tuc-tai-chinh/tin-chinh-sach-tai-chinh/tap-huan-trien-khai-thong-tu-so-992025tt-btc)).
- TT 43/2026 sửa TT 202/2014, áp dụng cho BCTC hợp nhất của năm tài chính bắt
  đầu từ 01/01/2026 và đã kịp áp dụng cho Q1/2026
  ([Bộ Tài chính](https://www.mof.gov.vn/tin-tuc-tai-chinh/tin-chinh-sach-tai-chinh/quy-dinh-moi-ve-phuong-phap-lap-va-trinh-bay-bao-cao-tai-chinh-hop-nhat)).
- TCTD có family báo cáo riêng gồm BCTC và thuyết minh theo chế độ NHNN đã được
  hợp nhất, sửa đổi bởi TT 49/2014, TT 22/2017 và TT 27/2021
  ([CSDL quốc gia VBPL](https://vbpl.vn/quangtri/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=154987&dvid=266)).
- CTCK dùng TT 210/2014 và phụ lục được sửa bởi TT 334/2016
  ([CSDL quốc gia VBPL](https://vbpl.vn/TW/Pages/ivbpq-luocdo.aspx?ItemID=110798)).
- Bảo hiểm nhân thọ và phi nhân thọ có mẫu thuyết minh/chỉ tiêu chuyên ngành
  riêng trong TT 199/2014 và TT 232/2012
  ([nhân thọ](https://vbpl.vn/TW/Pages/ivbpq-van-ban-goc.aspx?ItemID=110872),
  [phi nhân thọ](https://vbpl.vn/TW/Pages/vbpq-thuoctinh.aspx?ItemID=30429&Keyword=)).

Hệ quả: regulation chỉ là `prior`. Không được lấy một mẫu B09-DN rồi ép vào
B09-CTCK/B05-TCTD; cũng không được giả định hai doanh nghiệp cùng ngành có cùng
thứ tự note hoặc cùng tên hàng.

## 3. Audit thực tế trên corpus

Lệnh audit đã chạy trên toàn bộ `D:\Q126_25Y_24Y_vn100 audited`:

| Chỉ tiêu | Kết quả |
|---|---:|
| Documents parse thành công | 293/293 |
| Bảng trong phần thuyết minh | 24.288 |
| Bảng nhỏ (`row_count <= 12`) | 17.798 — 73,28% |
| Trang chứa hơn một bảng | 6.398 |
| Nhóm bảng cùng schema trải trên nhiều trang | 987 |
| Bảng chưa tìm được note number | 1.287 |
| Bảng chưa có đơn vị explicit/inferred | 3.596 |

Reporting profile phát hiện từ chính nội dung:

| Profile | Documents |
|---|---:|
| General enterprise | 212 |
| Credit institution | 51 |
| Securities company | 25 |
| Insurance | 5 |

Kết quả xác nhận yêu cầu của Product là đúng: gần ba phần tư bảng là bảng nhỏ.
Page-only embedding có thể làm chúng bị chìm; split theo token chung có thể phá
header/unit/note association.

Artifact audit:
[`r2_note_table_audit_20260723.json`](../../../output/ai_knowledge_eval/r2_note_table_audit_20260723.json)

## 4. Contract v1

Schema:
[`financial_note_table.schema.json`](../../../contracts/ai_knowledge/v1/financial_note_table.schema.json)

Mỗi table evidence bắt buộc có:

```text
table_id, table_group_key
document_version_id, parent_page_chunk_id
page_start/end, source_line_start/end
note_number, note_title, table_title
raw_markdown, row_count, column_count
column_labels, row_labels
table_family + family_version
reporting_profile
unit + unit_source
extractor_version
```

`unit_source` phân biệt:

- `explicit_near_table`;
- `explicit_context` được kế thừa từ context nguồn;
- `header_inferred`;
- `unknown`.

Không được âm thầm coi `unknown` là VND hoặc triệu VND.

## 5. Chunking policy cần bake-off

### Bảng nhỏ

- giữ nguyên toàn bộ bảng;
- kèm note path, title, unit và comparative-period headers;
- không tách từng row thành chunk;
- citation trỏ chính xác về table + page + source line.

### Bảng lớn

- split theo row group chỉ khi vượt token/row limit đã benchmark;
- lặp lại header và context trong retrieval text;
- raw evidence và source offsets vẫn là dữ liệu nguồn, không phải text tổng hợp;
- các segment phải chung `table_group_key`.

### Bảng tiếp diễn

- không nối mù các trang;
- group bằng note identity + canonical title + document version;
- retrieve segment phù hợp trước, sau đó bounded neighbor expansion;
- UI/citation phải hiển thị đúng page range của evidence thực dùng.

### Nhiều bảng trên một trang

- mỗi bảng là một candidate riêng;
- parent page không được chiếm nhiều slot chỉ vì có nhiều child hit;
- aggregation theo `table_group_key`/page sau candidate retrieval để tránh crowding.

## 6. Retrieval policy

Query cho note table dùng bốn nhóm tín hiệu:

1. ticker, kỳ, consolidated/separate — hard metadata filter;
2. note/table title và row label gốc — tín hiệu chính;
3. reporting profile + table family alias — soft prior;
4. dense semantic similarity — kênh bổ sung.

Ranking không được hard-filter chỉ vì table-family classifier không nhận ra
format mới. `other_financial_note` vẫn phải searchable.

Ví dụ:

- “cơ cấu tiền gửi khách hàng ACB” ưu tiên `customer_deposits`, row labels và
  B05/TCTD context;
- “danh mục FVTPL SSI” ưu tiên `securities_portfolio`, B09-CTCK và FVTPL title;
- “hàng tồn kho HPG gồm những gì” ưu tiên `inventory`, nhưng vẫn dựa vào title
  và rows thực tế của HPG;
- “doanh thu theo phân khúc VHM” ưu tiên `segment_information`, sau đó expand
  các page tiếp diễn cùng group.

## 7. Boundary với R3

R2 table extraction không tạo graph fact tự động.

R3 có thể dùng table evidence để tạo candidate:

```text
Company -> reports -> Note/Table
Table -> contains row/column/value candidate
Candidate -> evidenced_by -> table_id -> page -> document version
```

Chỉ fact đã normalize đúng unit, sign, period và entity mới được xét để promote
thành graph claim. `table_family` không đủ để tạo edge.

## 8. Trạng thái implementation

Đã làm:

- `financial-note-table-extractor/v1`;
- `vn-financial-reporting-profile/v1`;
- `financial-note-table-family/v1`;
- `financial-note-table-segmenter/v1`;
- `financial-note-table-evidence/v1`;
- `page-table/v2` dưới dạng opt-in; mặc định vẫn là `page-section/v1`;
- contract JSON Schema v1;
- audit 293 documents, zero parse error;
- unit provenance và continuation grouping scaffold;
- review packet phân tầng 300 bảng, đang chờ reviewer độc lập;
- benchmark draft 240 câu hỏi trên 12 báo cáo: 180 development và 60 holdout
  được niêm phong;
- shadow database `tradingweb_knowledge_note_table_eval`: 12 versions,
  2.215 chunks, trong đó 1.169 table child chunks; chỉ bật retrieval trong DB
  evaluation, `answer_acceptance` vẫn pending;
- 85/85 `ai_knowledge` tests pass.

Chưa làm, có chủ ý:

- chưa thay default/active `page-section/v1`;
- chưa mở holdout;
- chưa tạo dense embedding cho table child;
- chưa re-embed toàn bộ corpus;
- chưa đổi active/staged BGE index;
- chưa nối Chat serving;
- chưa promote table facts vào Graph.

## 9. Kết quả shadow development

Candidate `page-table/v2-bm25-development` được đánh giá trong đúng document
scope; không dùng holdout:

| Candidate | Hit@1 | Hit@5 | Hit@10 | Recall@30 | MRR |
|---|---:|---:|---:|---:|---:|
| Parent page lexical | 51,11% | 83,89% | 93,33% | 99,44% | 0,6505 |
| Table child lexical | 76,67% | 97,22% | 99,44% | 100% | 0,8635 |

Table child đạt các retrieval gate development. Cross-scope leakage bằng 0;
duplicate-group crowding top 10 trung bình 5,28%.

Audit ban đầu tìm thấy 30 development cases có `unit=unknown`. Trong số đó, 17
case có khai báo `Đơn vị:` ngay trước bảng nhưng extractor cũ chỉ nhận
`Đơn vị tính:`. Sau khi mở rộng đúng source pattern và bổ sung verifier ở cấp
row/header cho categorical, percentage, duration và count evidence, row
evidence verifier đạt `verified=180/180`, `not_found=0`. Không có default
VND/triệu VND nào được thêm.

Toàn bộ automated hard gates development hiện đạt. Human review chưa hoàn tất,
vì vậy `promotion_eligible=false` và holdout vẫn niêm phong.

Artifacts:

- [`note_table_human_review_packet.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/note_table_human_review_packet.v1.json)
- [`note_table_retrieval_benchmark_draft.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/note_table_retrieval_benchmark_draft.v1.json)
- [`note_table_shadow_development_eval.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/note_table_shadow_development_eval.v1.json)
- [`shadow_panel_stage.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/shadow_panel_stage.v1.json)
- [`shadow_panel_enable.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/shadow_panel_enable.v1.json)
- [`unknown_unit_source_audit.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/unknown_unit_source_audit.v1.json)
- [`blind_review_assignments`](../../../output/ai_knowledge_eval/r2_note_table_v2/blind_review_assignments)

## 10. Promotion sequence đã khóa

1. Hai reviewer độc lập hoàn thành 300 table audit cases; adjudicate mọi bất
   đồng. Không được tự gắn nhãn human-approved.
2. Review và sửa benchmark draft, freeze multi-relevance labels và hard
   thresholds.
3. Unit-evidence development gate đã đóng; tiếp tục giữ fail-closed cho các
   table/row mới không có source unit semantics.
4. Freeze candidate, sau đó mới mở 60 holdout cases đúng một lần.
5. Chỉ nếu human gate + development + holdout đều đạt mới tạo BGE-M3 embedding
   generation cho `page-table/v2`.
6. Re-index toàn bộ 293 documents trong generation mới, validate manifest/count,
   rồi atomic promote; `page-section/v1` vẫn là rollback generation.

Việc không chạy dense/full re-index ở trạng thái hiện tại là một hard-gate
decision, không phải thiếu implementation.

## 11. AI pre-review và investor UAT mở rộng

AI-assisted pre-review đã đối chiếu 300/300 cases với source: 69 clear, 231 cần
human confirmation do risk flags và không có confirmed extraction error.

Exploratory UAT mới gồm 240 câu hỏi nhà đầu tư trên 20 báo cáo ngoài formal
panel. Table-child lexical đạt Hit@5 92,50%, Recall@30 99,17% và evidence
verification 240/240. Kết quả thấp hơn development draft ở broad composition
và source-trace queries, xác nhận R2 cần multi-relevance planning và dense
channel thay vì hard-code thêm regex.

Chi tiết:
[`R2_NOTE_TABLE_AI_PREREVIEW_AND_INVESTOR_UAT_20260723.md`](R2_NOTE_TABLE_AI_PREREVIEW_AND_INVESTOR_UAT_20260723.md).

## 12. Cell-level answering slice

Đã bổ sung deterministic grid parser, Cell Evidence contract, query planner,
cell selector, development/negative benchmark và sealed holdout cho các bảng
nhỏ trong thuyết minh.

Development sau unit-provenance audit:

- 180/180 positive exact cell match;
- 60/60 negative abstention;
- structured table Hit@5 và Recall@30 đều 100%;
- period, raw/normalized/scaled value, sign, unit và citation đều 100% so với
  source-derived labels;
- 96/96 `ai_knowledge` tests pass.

Đây chưa phải production accuracy vì labels được sinh từ cùng parser. Hai
independent human-review packets đã được tạo nhưng còn trống; holdout vẫn sealed.

Execution record và thứ tự gate:
[`R2_FINANCIAL_CELL_EVIDENCE_EXECUTION_20260723.md`](R2_FINANCIAL_CELL_EVIDENCE_EXECUTION_20260723.md).
