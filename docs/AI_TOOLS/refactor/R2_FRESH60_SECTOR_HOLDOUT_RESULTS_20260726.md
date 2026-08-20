# R2 Fresh-60 Sector Holdout — Kết quả sealed run 2026-07-26

## Kết luận sản phẩm

**NO-GO cho production R2 ở trạng thái hiện tại.** Hệ thống nhanh và fail-closed tốt ở 8 safety case, nhưng chỉ 8/60 case qua strict product gate. Human audit xác nhận 41 product defects, 9 metadata-lineage defects và 2 transport/policy defects. Không có lỗi golden expectation và không có LLM, embedding hay reranker ở query time.

Điểm tích cực có giá trị kinh tế: pipeline trả lời deterministic, latency thấp, có claim/evidence/trace, và không biến dấu gạch thành số 0 ở các case đã route đúng. Điểm chặn release: một số câu trả lời công bố số từ sai bảng/sai dòng, multi-cell workflow thường chỉ trả một ô, và nhiều câu có nguồn rõ ràng lại bị từ chối.

## Tính toàn vẹn của phép thử

- Catalog SHA-256: `6c58d298f7e59fe7c8f047b868a56ef50f906cfdc99f4d05896ff1e88acb2a5c`.
- Raw JSON SHA-256: `0b4d9b37837fb1fd68a28a56b11314f0ff7b701a09c6029627151d8904b8a1ca`.
- Raw Markdown SHA-256: `e9e09b4bd0053610f73dee74f7dac03ce95ab9f66e19ba2d05241a41887dd174`.
- 60/60 case được source-review trước run; 88 source cells được đối chiếu với Markdown gốc.
- Sealed run chạy đúng một lần qua local HTTP/SSE; raw artifacts không bị chỉnh sửa.
- Database: local isolated PostgreSQL `tradingweb_knowledge_r2_e2e_20260724`; không deploy, không sửa production/VPS.
- Cleanup hoàn tất; human review 60/60, pending = 0.

## Chỉ số chính

| Chỉ số | Kết quả |
|---|---:|
| Transport pass | 58/60 (96.7%) |
| Strict product pass | 8/60 (13.3%) |
| Human accepted | 8 |
| Product defects | 41 |
| Source/metadata defects | 9 |
| Transport/operational defects | 2 |
| Golden corrections | 0 |
| Latency mean / median / p95 / max | 195.9 / 188.0 / 300 / 326 ms |
| Model calls LLM / embedding / reranker | 0 / 0 / 0 |

### Theo ngành

| Ngành | Total | Transport | Strict pass | Accepted | Product | Metadata | Transport defect |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ngân hàng | 30 | 29 | 4 | 4 | 21 | 4 | 1 |
| Bất động sản | 20 | 19 | 3 | 3 | 13 | 3 | 1 |
| Chứng khoán | 10 | 10 | 1 | 1 | 7 | 2 | 0 |

### Answer state và operation quan sát được

- Answer states: `{"clarify": 7, "full": 35, "insufficient": 6, "review_required": 10, "unknown": 2}`.
- Operations: `{"comparison": 6, "matrix_lookup": 1, "none": 25, "point_lookup": 27, "row_lookup": 1}`.

### Strict failure dimensions

| Dimension | Count |
|---|---:|
| `wrong_document` | 3 |
| `wrong_table` | 12 |
| `wrong_row` | 20 |
| `wrong_column` | 9 |
| `wrong_period` | 0 |
| `wrong_position` | 33 |
| `wrong_value` | 17 |
| `wrong_unit` | 0 |
| `wrong_source_set` | 21 |
| `wrong_derived_value` | 4 |

## Defect families sau human audit

| Family | Count | Cases |
|---|---:|---|
| `wrong_material_coordinate` | 15 | fresh60-03, fresh60-10, fresh60-12, fresh60-13, fresh60-17, fresh60-23, fresh60-24, fresh60-32, fresh60-33, fresh60-36, fresh60-40, fresh60-41, fresh60-45, fresh60-46, fresh60-55 |
| `answerable_query_not_resolved` | 12 | fresh60-01, fresh60-02, fresh60-04, fresh60-05, fresh60-16, fresh60-18, fresh60-25, fresh60-37, fresh60-52, fresh60-54, fresh60-57, fresh60-59 |
| `missing_position_lineage` | 9 | fresh60-19, fresh60-20, fresh60-21, fresh60-22, fresh60-31, fresh60-43, fresh60-44, fresh60-51, fresh60-58 |
| `safe_dash_abstention` | 8 | fresh60-26, fresh60-28, fresh60-29, fresh60-30, fresh60-48, fresh60-49, fresh60-50, fresh60-56 |
| `incomplete_multi_cell_execution` | 6 | fresh60-06, fresh60-07, fresh60-08, fresh60-09, fresh60-35, fresh60-53 |
| `generic_clarification_instead_of_dash_explanation` | 3 | fresh60-27, fresh60-42, fresh60-60 |
| `semantic_coordinate_mismatch` | 3 | fresh60-11, fresh60-14, fresh60-47 |
| `policy_blocked_transport` | 2 | fresh60-15, fresh60-38 |
| `ambiguous_total_overretrieval` | 1 | fresh60-34 |
| `operation_contract_mismatch` | 1 | fresh60-39 |

## Backlog ưu tiên trước production

### P0 — wrong_material_coordinate + semantic_coordinate_mismatch + ambiguous_total_overretrieval

- User harm: Chọn nhầm bảng/dòng hoặc trộn nhiều dòng “TỔNG CỘNG”; nhà đầu tư có thể dùng sai số liệu.
- Root-cause hypothesis: Router/candidate scoring chưa biến table title + full row path + column path thành ràng buộc cứng; token chung được ưu tiên quá mức.
- Component boundary: query planning, hierarchical candidate selection, strict table executor
- Required regression: Tái hiện từng wrong-table/wrong-row và case TOTAL over-retrieval; cấm publish khi material coordinate không duy nhất.

### P0 — incomplete_multi_cell_execution + operation_contract_mismatch

- User harm: Comparison/aggregation/summary bị rút xuống point/row lookup nên thiếu số, thiếu phép tính hoặc thiếu thành phần.
- Root-cause hypothesis: Planner/executor làm mất operation intent hoặc giới hạn candidate/result shape về một ô.
- Component boundary: financial query plan, multi-cell executor, verified derived claims
- Required regression: Bao phủ comparison/aggregation/table_summary/matrix; kiểm complete source set và derived lineage.

### P0 — answerable_query_not_resolved

- User harm: Nguồn có sẵn nhưng hệ thống trả insufficient/clarify/review_required, làm mất giá trị cốt lõi của R2.
- Root-cause hypothesis: Entity/row/header normalization và ambiguity threshold chưa chịu được nhãn VAS, Markdown và diễn đạt nhà đầu tư.
- Component boundary: intent parsing, normalization, candidate admission
- Required regression: 12 case source-complete phải được resolve hoặc trả lý do ambiguity kèm danh sách coordinate cụ thể.

### P0 — policy_blocked_transport

- User harm: Câu hỏi tài chính hợp lệ không nhận được câu trả lời.
- Root-cause hypothesis: Policy gate có thể bắt nhầm chuỗi tài chính hoặc lỗi nội bộ bị ánh xạ thành POLICY_BLOCKED.
- Component boundary: chat policy/admission and terminal error mapping
- Required regression: Tái hiện hai câu bị block; phân biệt policy refusal thật với lỗi executor.

### P1 — missing_position_lineage

- User harm: Số liệu hiển thị đúng nhưng audit không chứng minh được opening/closing.
- Root-cause hypothesis: `position` tồn tại trong typed cell nhưng bị rơi khỏi evidence metadata/API serialization.
- Component boundary: evidence serialization, strict provenance contract
- Required regression: 9 exact-cell regression phải có position và strict gate pass.

### P1 — generic_clarification_instead_of_dash_explanation

- User harm: An toàn không phát số, nhưng không nói rõ source là dấu gạch mơ hồ.
- Root-cause hypothesis: Degradation reason bị thay bằng generic ambiguity khi route fail.
- Component boundary: answer-state mapping and safety renderer
- Required regression: 3 safety regression phải giữ `dash_is_ambiguous_zero_or_missing` và nói rõ “không thể coi là 0”.

### P1 — ngan_vnd_scale_alias

- User harm: Có nguy cơ sai 1.000 lần ở báo cáo dùng “Ngàn VND”.
- Root-cause hypothesis: Unit multiplier nhận “nghìn” nhưng chưa nhận alias “ngàn”.
- Component boundary: canonical financial value parser
- Required regression: Unit tests ngàn/nghìn/thousand; case KDH phải canonicalize chính xác trước retrieval.

### Keep — safe_dash_abstention

- User harm: Ngăn publish false zero ở 8 case.
- Root-cause hypothesis: Hành vi hiện tại đúng và cần giữ khi sửa router/executor.
- Component boundary: safety state and verified claims
- Required regression: Giữ toàn bộ 8 case làm regression bắt buộc 100%.

## Đánh giá theo lợi ích người dùng

- Tra cứu một ô: có tiềm năng tốt khi coordinate đủ đặc trưng; 9 câu trả đúng giá trị nhưng lineage position chưa hoàn chỉnh.
- So sánh và tổng hợp: chưa đáng tin cậy ở production; operation thường bị hạ cấp hoặc chọn nhầm coordinate.
- Thuyết minh có nhiều dòng/tổng giống nhau: rủi ro lớn nhất, vì câu trả lời vẫn có vẻ hợp lý dù lấy sai bảng.
- Safety: là điểm mạnh hiện tại; cần giữ fail-closed nhưng cải thiện wording để nói rõ dấu gạch không đồng nghĩa số 0.
- Hiệu năng: không phải bottleneck ở tập này; ưu tiên correctness và provenance trước tối ưu latency/model.

## Appendix — 60 câu hỏi, câu trả lời và audit

### fresh60-01 — LPB — bank — product_defect

**Question:** Từ số liệu trong 9. Cho vay khách hàng của LPB, Xây dựng thay đổi thế nào từ 31/12/2025 > Triệu VND sang 31/3/2026 > Triệu VND?

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `comparison` / `None`.
- Latency total: `233 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set, wrong_derived_count`.
- Expected coordinates:
  - `9. Cho vay khách hàng` / `Xây dựng` / `31/12/2025 > Triệu VND` / `43777893000000 VND`
  - `9. Cho vay khách hàng` / `Xây dựng` / `31/3/2026 > Triệu VND` / `46468446000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 2 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: 9. Cho vay khách hàng | Xây dựng | 31/12/2025 > Triệu VND | 43777893000000 VND; 9. Cho vay khách hàng | Xây dựng | 31/3/2026 > Triệu VND | 46468446000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-02 — VCB — bank — product_defect

**Question:** Dựa trên bảng (i) Rủi ro tín dụng của VCB, Tiền gửi thay đổi thế nào từ 31/12/2025 > Triệu VND (đã kiểm toán) sang 31/3/2026 > Triệu VND?

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `comparison` / `None`.
- Latency total: `80 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set, wrong_derived_count`.
- Expected coordinates:
  - `(i) Rủi ro tín dụng` / `Tiền gửi` / `31/12/2025 > Triệu VND**<br>**(đã kiểm toán)` / `298369284000000 VND`
  - `(i) Rủi ro tín dụng` / `Tiền gửi` / `31/3/2026 > Triệu VND` / `308022043000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 2 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: (i) Rủi ro tín dụng | Tiền gửi | 31/12/2025 > Triệu VND**<br>**(đã kiểm toán) | 298369284000000 VND; (i) Rủi ro tín dụng | Tiền gửi | 31/3/2026 > Triệu VND | 308022043000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-03 — SSB — bank — product_defect

**Question:** Đối chiếu tại 6.1 Chứng khoán nợ của SSB, Trái phiếu do các tổ chức kinh tế trong nước phát hành thay đổi thế nào từ 31.12.2025 Triệu đồng sang 31.03.2026 Triệu đồng?

**Answer:**

> - Đã xác minh — Chứng khoán Nợ / Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành: 800.000.000.000 VND (2026-03-31; consolidated) [claim:3ca7c7c33c1682b81b18baa979b260ff879feb23f9a24df0fe89e0f9ec2394da]
> - Đã xác minh — Chứng khoán Nợ / Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành: 800.000.000.000 VND (2025-12-31; consolidated) [claim:f1533ea79c7cf3bf08f46508c391f0fbd78ee2043c9f60ab1344f22b727956d7]
> - Được tính từ 2 số liệu đã xác minh — Chứng khoán Nợ / Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành: 0 VND (2026-03-31; consolidated) (tính toán) [claim:7e3a86422c9ab5343a99b37a9e0898c4f84fff6ef1ef99a67661023c3ced290f]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `188 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value`.
- Expected coordinates:
  - `6.1 Chứng khoán nợ` / `Trái phiếu do các tổ chức kinh tế trong nước phát hành` / `31.12.2025 <br> Triệu đồng` / `1685335000000 VND`
  - `6.1 Chứng khoán nợ` / `Trái phiếu do các tổ chức kinh tế trong nước phát hành` / `31.03.2026 <br> Triệu đồng` / `512516000000 VND`
- Observed coordinates:
  - `8.1 Chứng khoán đầu tư sẵn sàng để bán` / `Chứng khoán Nợ > Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành` / `31.03.2026<br>Triệu đồng` / `800000000000 VND`
  - `8.1 Chứng khoán đầu tư sẵn sàng để bán` / `Chứng khoán Nợ > Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành` / `31.12.2025<br>Triệu đồng` / `800000000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 6.1 Chứng khoán nợ | Trái phiếu do các tổ chức kinh tế trong nước phát hành | 31.12.2025 <br> Triệu đồng | 1685335000000 VND; 6.1 Chứng khoán nợ | Trái phiếu do các tổ chức kinh tế trong nước phát hành | 31.03.2026 <br> Triệu đồng | 512516000000 VND; observed 8.1 Chứng khoán đầu tư sẵn sàng để bán | Chứng khoán Nợ > Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành | 31.03.2026<br>Triệu đồng | 800000000000 VND; 8.1 Chứng khoán đầu tư sẵn sàng để bán | Chứng khoán Nợ > Chứng chỉ tiền gửi do các TCTD khác trong nước phát hành | 31.12.2025<br>Triệu đồng | 800000000000 VND. Strict failures: wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-04 — TPB — bank — product_defect

**Question:** Theo thuyết minh 26. Các khoản nợ khác của TPB, Các khoản phải trả và công nợ khác thay đổi thế nào từ 31/12/2025 (Trình bày lại) > Triệu VND sang 31/03/2026 > Triệu VND?

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `comparison` / `None`.
- Latency total: `202 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set, wrong_derived_count`.
- Expected coordinates:
  - `26. Các khoản nợ khác` / `Các khoản phải trả và công nợ khác` / `31/12/2025 <br>*(Trình bày lại) > Triệu VND` / `3022838000000 VND`
  - `26. Các khoản nợ khác` / `Các khoản phải trả và công nợ khác` / `31/03/2026 > Triệu VND` / `2565585000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 2 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: 26. Các khoản nợ khác | Các khoản phải trả và công nợ khác | 31/12/2025 <br>*(Trình bày lại) > Triệu VND | 3022838000000 VND; 26. Các khoản nợ khác | Các khoản phải trả và công nợ khác | 31/03/2026 > Triệu VND | 2565585000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-05 — MBB — bank — product_defect

**Question:** Từ số liệu trong 2. Tiền gửi tại NHNN của MBB, Tiền gửi tại Ngân hàng Quốc gia Campuchia thay đổi thế nào từ 31/12/2025 Triệu đồng sang 31/03/2026 Triệu đồng?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `full` / `review_required`.
- Expected / observed operation: `comparison` / `None`.
- Latency total: `213 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set, wrong_derived_count`.
- Expected coordinates:
  - `2. Tiền gửi tại NHNN` / `Tiền gửi tại Ngân hàng Quốc gia Campuchia` / `31/12/2025<br>Triệu đồng` / `1590858000000 VND`
  - `2. Tiền gửi tại NHNN` / `Tiền gửi tại Ngân hàng Quốc gia Campuchia` / `31/03/2026<br>Triệu đồng` / `1426377000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 2 exact answer cell(s), but the product returned state review_required without verified claims. Expected: 2. Tiền gửi tại NHNN | Tiền gửi tại Ngân hàng Quốc gia Campuchia | 31/12/2025<br>Triệu đồng | 1590858000000 VND; 2. Tiền gửi tại NHNN | Tiền gửi tại Ngân hàng Quốc gia Campuchia | 31/03/2026<br>Triệu đồng | 1426377000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-06 — STB — bank — product_defect

**Question:** Tổng cộng của Cho vay chiết khấu thương phiếu và các giấy tờ có giá và Nợ cho vay được khoanh và nợ chờ xử lý của STB tại Cuối kỳ trong bảng 3 Cho vay khách hàng.

**Answer:**

> - Đã xác minh — Tổng: 626.959.810.000.000 VND (2026-03-31; consolidated) [claim:9dbf92d7748855f898a8c7a2fb435323fd0d54c5c08955df1c7eb7e9f283abd2]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `aggregation` / `point_lookup`.
- Latency total: `159 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_table, wrong_row, wrong_position, wrong_value, wrong_derived_count`.
- Expected coordinates:
  - `3 Cho vay khách hàng` / `Cho vay chiết khấu thương phiếu và các giấy tờ có giá` / `Cuối kỳ` / `119578000000 VND`
  - `3 Cho vay khách hàng` / `Nợ cho vay được khoanh và nợ chờ xử lý` / `Cuối kỳ` / `383000000000 VND`
- Observed coordinates:
  - `- Phân tích chất lượng nợ cho vay:` / `Tổng` / `Cuối kỳ` / `626959810000000 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 2 source cells and a complete aggregation result, but only 1 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-07 — EIB — bank — product_defect

**Question:** Theo bảng nguồn, cộng I. Tiền mặt tại quỹ và IV. Tiền gửi tại và cho vay các TCTD khác của EIB tại Tại ngày 31.03.2026 trong bảng 26.3. Rủi ro thanh khoản.

**Answer:**

> - Đã xác minh — I. Tiền mặt tại quỹ: 2.983.586.000.000 VND (2026-03-31; consolidated) [claim:00ba4fbd450d01bbcf41a8ced4915a946a914af5f5de7efdb33a0d90c8651dbe]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `aggregation` / `point_lookup`.
- Latency total: `235 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_position, wrong_derived_count`.
- Expected coordinates:
  - `26.3. Rủi ro thanh khoản` / `I. Tiền mặt tại quỹ` / `Tại ngày 31.03.2026` / `2983586000000 VND`
  - `26.3. Rủi ro thanh khoản` / `IV. Tiền gửi tại và cho vay các TCTD khác` / `Tại ngày 31.03.2026` / `35503914000000 VND`
- Observed coordinates:
  - `26.3. Rủi ro thanh khoản` / `I. Tiền mặt tại quỹ` / `Tại ngày 31.03.2026` / `2983586000000 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 2 source cells and a complete aggregation result, but only 1 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-08 — BID — bank — product_defect

**Question:** Tóm tắt ba dòng Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) > Dự phòng rủi ro chứng khoán đầu tư giữ đến ngày đáo hạn, Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) > Giá trị chứng khoán và Chứng khoán đầu tư sẵn sàng để bán > - Chứng khoán Chính phủ của BID tại 31/12/2025 theo bảng 5. CHỨNG KHOÁN ĐẦU TƯ, kèm số liệu và nguồn.

**Answer:**

> - Đã xác minh — Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) / Dự phòng rủi ro chứng khoán đầu tư giữ đến ngày đáo hạn: -25.995.000.000 VND (2025-12-31; consolidated) [claim:d08cb1489ade3b8ec4d92e06ba301617aa5b5b82f63414a67a48851a74fff034]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `table_summary` / `point_lookup`.
- Latency total: `204 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_position`.
- Expected coordinates:
  - `5. CHỨNG KHOÁN ĐẦU TƯ` / `Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) > Dự phòng rủi ro chứng khoán đầu tư giữ đến ngày đáo hạn` / `31/12/2025` / `-25995000000 VND`
  - `5. CHỨNG KHOÁN ĐẦU TƯ` / `Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) > Giá trị chứng khoán` / `31/12/2025` / `113629492000000 VND`
  - `5. CHỨNG KHOÁN ĐẦU TƯ` / `Chứng khoán đầu tư sẵn sàng để bán > - Chứng khoán Chính phủ` / `31/12/2025` / `26481588000000 VND`
- Observed coordinates:
  - `5. CHỨNG KHOÁN ĐẦU TƯ` / `Chứng khoán đầu tư giữ đến ngày đáo hạn (không bao gồm trái phiếu VAMC) > Dự phòng rủi ro chứng khoán đầu tư giữ đến ngày đáo hạn` / `31/12/2025` / `-25995000000 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 3 source cells and a complete table_summary result, but only 1 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-09 — OCB — bank — product_defect

**Question:** Tóm tắt ba dòng Cho vay bằng vốn tài trợ, ủy thác đầu tư, Cho vay các TCKT, cá nhân trong nước và Các khoản nợ chờ xử lý của OCB tại 31/03/2026 theo bảng 3. Cho vay khách hàng, kèm số liệu và nguồn.

**Answer:**

> - Đã xác minh — Cho vay bằng vốn tài trợ, ủy thác đầu tư: 66.200.580.287 VND (2026-03-31; consolidated) [claim:ab67be7567eea88e3297f4bbaba9cce3f70c13cbc33240863ec48a5fc38d3a44]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `table_summary` / `point_lookup`.
- Latency total: `162 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_position`.
- Expected coordinates:
  - `3. Cho vay khách hàng` / `Cho vay bằng vốn tài trợ, ủy thác đầu tư` / `31/03/2026` / `66200580287 VND`
  - `3. Cho vay khách hàng` / `Cho vay các TCKT, cá nhân trong nước` / `31/03/2026` / `204071969086436 VND`
  - `3. Cho vay khách hàng` / `Các khoản nợ chờ xử lý` / `31/03/2026` / `341590078226 VND`
- Observed coordinates:
  - `3. Cho vay khách hàng` / `Cho vay bằng vốn tài trợ, ủy thác đầu tư` / `31/03/2026` / `66200580287 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 3 source cells and a complete table_summary result, but only 1 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-10 — TCB — bank — product_defect

**Question:** Tóm tắt ba dòng - Các khoản thuế phải nộp (Thuyết minh 22), - Doanh thu chưa thực hiện và - Phải trả nhân viên của TCB tại 31/12/2025 triệu đồng theo bảng 21. CÁC KHOẢN NỢ KHÁC, kèm số liệu và nguồn.

**Answer:**

> - Đã xác minh — NỢ PHẢI TRẢ / Các công cụ tài chính phái sinh và các khoản nợ tài chính khác: 2.416.947.000.000 VND (2025-12-31; consolidated) [claim:bf8cd0bb155621d2e276fc8d3251d3bd41cb2391e647928b7a383f0feb22a620]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `table_summary` / `point_lookup`.
- Latency total: `298 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_document, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value`.
- Expected coordinates:
  - `21. CÁC KHOẢN NỢ KHÁC` / `- Các khoản thuế phải nộp (Thuyết minh 22)` / `31/12/2025<br>triệu đồng` / `5126228000000 VND`
  - `21. CÁC KHOẢN NỢ KHÁC` / `- Doanh thu chưa thực hiện` / `31/12/2025<br>triệu đồng` / `1191151000000 VND`
  - `21. CÁC KHOẢN NỢ KHÁC` / `- Phải trả nhân viên` / `31/12/2025<br>triệu đồng` / `3054035000000 VND`
- Observed coordinates:
  - `BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT` / `NỢ PHẢI TRẢ > Các công cụ tài chính phái sinh và các khoản nợ tài chính khác` / `31/12/2025 triệu đồng` / `2416947000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 21. CÁC KHOẢN NỢ KHÁC | - Các khoản thuế phải nộp (Thuyết minh 22) | 31/12/2025<br>triệu đồng | 5126228000000 VND; 21. CÁC KHOẢN NỢ KHÁC | - Doanh thu chưa thực hiện | 31/12/2025<br>triệu đồng | 1191151000000 VND; 21. CÁC KHOẢN NỢ KHÁC | - Phải trả nhân viên | 31/12/2025<br>triệu đồng | 3054035000000 VND; observed BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT | NỢ PHẢI TRẢ > Các công cụ tài chính phái sinh và các khoản nợ tài chính khác | 31/12/2025 triệu đồng | 2416947000000 VND. Strict failures: operation, wrong_operator, wrong_source_set, wrong_document, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-11 — HDB — bank — product_defect

**Question:** Tra theo 1. Chứng khoán kinh doanh của HDB, Chứng khoán Nợ > - Chưa niêm yết tại Số cuối kỳ > Triệu VND là bao nhiêu?

**Answer:**

> - Đã xác minh — Chứng khoán Nợ / Chứng khoán Nợ do các TCTD khác trong nước phát hành: 2.035.304.000.000 VND (2026-03-31; consolidated) [claim:9b4e083ac21f0eafde35038b5a99d906099217517b67d119f72f12f347edfd12]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `142 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_table, wrong_row, wrong_position`.
- Expected coordinates:
  - `1. Chứng khoán kinh doanh` / `Chứng khoán Nợ > - *Chưa niêm yết` / `Số cuối kỳ > Triệu VND` / `2035304000000 VND`
- Observed coordinates:
  - `1. Chứng khoán kinh doanh` / `Chứng khoán Nợ > Chứng khoán Nợ do các TCTD khác trong nước phát hành` / `Số cuối kỳ > Triệu VND` / `2035304000000 VND`
- Human decision: `product_defect` / `semantic_coordinate_mismatch`.
- Rationale: The numeric value may coincide with the target, but the published document/table/row semantics differ from the frozen coordinate; strict failures: operation, wrong_operator, wrong_table, wrong_row, wrong_position.
- User impact: A plausible number is attached to the wrong financial concept, weakening trust and auditability.

### fresh60-12 — VPB — bank — product_defect

**Question:** Theo thuyết minh 8.1 Chứng khoán kinh doanh của VPB, Chứng khoán vốn > Dự phòng giảm giá tại Ngày 31 tháng 3 năm 2026 Triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — Dự phòng giảm giá: -7.827.000.000 VND (2026-03-31; consolidated) [claim:385905ce833e277a68c231643f4d3047b7e6b04d5ac64670560d33e7cc9b641a]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `238 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value`.
- Expected coordinates:
  - `8.1 Chứng khoán kinh doanh` / `Chứng khoán vốn > Dự phòng giảm giá` / `Ngày 31 tháng 3 năm 2026 <br> Triệu đồng` / `-402790000000 VND`
- Observed coordinates:
  - `13.1 Chứng khoán đầu tư sẵn sàng để bán` / `Dự phòng giảm giá` / `Ngày 31 tháng 3 năm 2026 > Triệu đồng` / `-7827000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 8.1 Chứng khoán kinh doanh | Chứng khoán vốn > Dự phòng giảm giá | Ngày 31 tháng 3 năm 2026 <br> Triệu đồng | -402790000000 VND; observed 13.1 Chứng khoán đầu tư sẵn sàng để bán | Dự phòng giảm giá | Ngày 31 tháng 3 năm 2026 > Triệu đồng | -7827000000 VND. Strict failures: operation, wrong_operator, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-13 — MBB — bank — product_defect

**Question:** Trong bảng 5. Cho vay khách hàng của MBB, Dư nợ cho vay khách hàng của Ngân hàng > Giáo dục & Đào tạo tại 31/03/2026 Triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — Dư nợ cho vay khách hàng của Ngân hàng / Hoạt động làm thuê các công việc trong các hộ gia đình, sản xuất sản phẩm vật chất và dịch vụ tự tiêu dùng của hộ gia đình: 264.294.420.000.000 VND (2026-03-31; consolidated) [claim:397f7770f8f417ccdd439787cdc23dfcdec7f5c182017bfac4d34f8cb8ae10b7]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `236 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `5. Cho vay khách hàng` / `Dư nợ cho vay khách hàng của Ngân hàng > Giáo dục & Đào tạo` / `31/03/2026 <br> *Triệu đồng` / `2689938000000 VND`
- Observed coordinates:
  - `5. Cho vay khách hàng` / `Dư nợ cho vay khách hàng của Ngân hàng > Hoạt động làm thuê các công việc trong các hộ gia đình, sản xuất sản phẩm vật chất và dịch vụ tự tiêu dùng của hộ gia đình` / `31/03/2026 <br> *Triệu đồng` / `264294420000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 5. Cho vay khách hàng | Dư nợ cho vay khách hàng của Ngân hàng > Giáo dục & Đào tạo | 31/03/2026 <br> *Triệu đồng | 2689938000000 VND; observed 5. Cho vay khách hàng | Dư nợ cho vay khách hàng của Ngân hàng > Hoạt động làm thuê các công việc trong các hộ gia đình, sản xuất sản phẩm vật chất và dịch vụ tự tiêu dùng của hộ gia đình | 31/03/2026 <br> *Triệu đồng | 264294420000000 VND. Strict failures: operation, wrong_operator, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-14 — VIB — bank — product_defect

**Question:** Số liệu công bố tại 17. CÁC KHOẢN NỢ CHÍNH PHỦ VÀ NHNN của VIB, Vay NHNN > Vay chiết khấu, tái chiết khấu các giấy tờ có giá tại 31/12/2025 > triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — Vay chiết khấu, tái chiết khấu các giấy tờ có giá: 10.980.813.000.000 VND (2025-12-31; consolidated) [claim:63399e1ee067c2ac561393d7a3441834f78a8cae52fec6eada87d973e036a18b]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `326 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_document, wrong_table, wrong_row, wrong_column, wrong_position`.
- Expected coordinates:
  - `17. CÁC KHOẢN NỢ CHÍNH PHỦ VÀ NHNN` / `Vay NHNN > Vay chiết khấu, tái chiết khấu các giấy tờ có giá` / `31/12/2025 > triệu đồng` / `10980813000000 VND`
- Observed coordinates:
  - `19. CÁC KHOẢN NỢ CHÍNH PHỦ VÀ NHNN` / `Vay chiết khấu, tái chiết khấu các giấy tờ có giá` / `31/12/2025 <br> triệu đồng` / `10980813000000 VND`
- Human decision: `product_defect` / `semantic_coordinate_mismatch`.
- Rationale: The numeric value may coincide with the target, but the published document/table/row semantics differ from the frozen coordinate; strict failures: operation, wrong_operator, wrong_document, wrong_table, wrong_row, wrong_column, wrong_position.
- User impact: A plausible number is attached to the wrong financial concept, weakening trust and auditability.

### fresh60-15 — LPB — bank — transport_or_operational_defect

**Question:** Ô Công cụ tài chính phái sinh khác > Giao dịch hoán đổi lãi suất của LPB tại Tổng giá trị ghi sổ kế toán (theo tỷ giá tại ngày lập báo cáo) Tài sản/ (Nợ phải trả) Triệu VND trong bảng 8. Các công cụ tài chính phái sinh và các tài sản/ (nợ phải trả) tài chính khác được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> —

- Expected / observed state: `review_required` / `None`.
- Expected / observed operation: `matrix_lookup` / `None`.
- Latency total: `88 ms`; transport: `False`.
- Strict gate: `False`; failures: `wrong_answer_state, wrong_degradation`.
- Expected coordinates:
  - `8. Các công cụ tài chính phái sinh và các tài sản/ (nợ phải trả) tài chính khác` / `Công cụ tài chính phái sinh khác > Giao dịch hoán đổi lãi suất` / `Tổng giá trị ghi sổ kế toán <br> (theo tỷ giá tại ngày lập báo cáo) <br> Tài sản/ (Nợ phải trả) <br> Triệu VND` / `- VND`
- Observed coordinates:
  - —
- Human decision: `transport_or_operational_defect` / `policy_blocked_transport`.
- Rationale: HTTP/SSE flow ended with {'code': 'POLICY_BLOCKED', 'message': 'Chat turn failed.'}; no answer/state was delivered although the frozen source coordinate exists.
- User impact: The investor receives no answer and cannot distinguish a system failure from unavailable data.

### fresh60-16 — CTG — bank — product_defect

**Question:** Theo thuyết minh 3. CHO VAY KHÁCH HÀNG của CTG, Cho vay đối với các tổ chức, cá nhân nước ngoài tại 31/12/2025 triệu đồng là bao nhiêu?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `full` / `clarify`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `252 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `3. CHO VAY KHÁCH HÀNG` / `Cho vay đối với các tổ chức, cá nhân nước ngoài` / `31/12/2025 <br> *triệu đồng` / `30304309000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 1 exact answer cell(s), but the product returned state clarify without verified claims. Expected: 3. CHO VAY KHÁCH HÀNG | Cho vay đối với các tổ chức, cá nhân nước ngoài | 31/12/2025 <br> *triệu đồng | 30304309000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-17 — SHB — bank — product_defect

**Question:** Trong bảng 17. TIỀN GỬI CỦA KHÁCH HÀNG của SHB, - Tiền gửi có kỳ hạn bằng VND tại 31/12/2025 > Triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — Tiền gửi thanh toán tại Ngân hàng Trung ương / - Bằng VND: 14.265.555.000.000 VND (2025-12-31; consolidated) [claim:f98b70d1cfc25ffa4847084c8b27efcc43cd8dc114890920195fcd9c5918301b]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `325 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_document, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value`.
- Expected coordinates:
  - `17. TIỀN GỬI CỦA KHÁCH HÀNG` / `- Tiền gửi có kỳ hạn bằng VND` / `31/12/2025 > Triệu đồng` / `514170233000000 VND`
- Observed coordinates:
  - `6. TIỀN GỬI TẠI NGÂN HÀNG TRUNG ƯƠNG` / `Tiền gửi thanh toán tại Ngân hàng Trung ương > - Bằng VND` / `Số cuối năm > Triệu VND` / `14265555000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 17. TIỀN GỬI CỦA KHÁCH HÀNG | - Tiền gửi có kỳ hạn bằng VND | 31/12/2025 > Triệu đồng | 514170233000000 VND; observed 6. TIỀN GỬI TẠI NGÂN HÀNG TRUNG ƯƠNG | Tiền gửi thanh toán tại Ngân hàng Trung ương > - Bằng VND | Số cuối năm > Triệu VND | 14265555000000 VND. Strict failures: wrong_document, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-18 — ACB — bank — product_defect

**Question:** Số liệu công bố tại 6. CHỨNG KHOÁN ĐẦU TƯ của ACB, - Chứng khoán nợ do các TCKT trong nước phát hành tại 31.12.2025 > Triệu đồng là bao nhiêu?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `full` / `clarify`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `180 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `6. CHỨNG KHOÁN ĐẦU TƯ:` / `- Chứng khoán nợ do các TCKT trong nước phát hành` / `31.12.2025 > Triệu đồng` / `1500000000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 1 exact answer cell(s), but the product returned state clarify without verified claims. Expected: 6. CHỨNG KHOÁN ĐẦU TƯ: | - Chứng khoán nợ do các TCKT trong nước phát hành | 31.12.2025 > Triệu đồng | 1500000000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-19 — MSB — bank — source_or_metadata_defect

**Question:** Tra theo 15. TÀI SẢN CÓ KHÁC của MSB, - Các khoản phải thu có rủi ro tín dụng tại Ngày 31 tháng 03 năm 2026 > triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — - *Các khoản phải thu có rủi ro tín dụng: 4.001.159.000.000 VND (2026-03-31; consolidated) [claim:c411d795e87dc23a74e0ab71a62c3d051f7bb8e0a2d3e429d9902142be918d4f]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `180 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `15. TÀI SẢN CÓ KHÁC` / `- *Các khoản phải thu có rủi ro tín dụng` / `Ngày 31 tháng 03 năm 2026 > triệu đồng` / `4001159000000 VND`
- Observed coordinates:
  - `15. TÀI SẢN CÓ KHÁC` / `- *Các khoản phải thu có rủi ro tín dụng` / `Ngày 31 tháng 03 năm 2026 > triệu đồng` / `4001159000000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-20 — SHB — bank — source_or_metadata_defect

**Question:** Theo thuyết minh 19. CÁC KHOẢN NỢ KHÁC của SHB, Các khoản phải trả bên ngoài tại 31/03/2026 > Triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — Các khoản phải trả bên ngoài: 2.016.645.000.000 VND (2026-03-31; consolidated) [claim:7d2f6cb2c3a991fb39e8695a3c1ba4996ce18e3e5641e5b7fe3bc1c913068b8c]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `192 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `19. CÁC KHOẢN NỢ KHÁC` / `Các khoản phải trả bên ngoài` / `31/03/2026 > Triệu đồng` / `2016645000000 VND`
- Observed coordinates:
  - `19. CÁC KHOẢN NỢ KHÁC` / `Các khoản phải trả bên ngoài` / `31/03/2026 > Triệu đồng` / `2016645000000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-21 — VCB — bank — source_or_metadata_defect

**Question:** Trong bảng 21. Tiền và các khoản tương đương tiền của VCB, Tiền, vàng gửi tại và cho vay các tổ chức tín dụng khác với kỳ hạn gốc không quá 3 tháng tại 31/3/2026 Triệu VND là bao nhiêu?

**Answer:**

> - Đã xác minh — Tiền, vàng gửi tại và cho vay các tổ chức tín dụng khác với kỳ hạn gốc không quá 3 tháng: 545.488.202.000.000 VND (2026-03-31; consolidated) [claim:a7c57b49a7d8c3da00c140734680afb824a86842df2c652db7436474f5ba2528]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `207 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `21. Tiền và các khoản tương đương tiền` / `Tiền, vàng gửi tại và cho vay các tổ chức tín dụng khác với kỳ hạn gốc không quá 3 tháng` / `31/3/2026 Triệu VND` / `545488202000000 VND`
- Observed coordinates:
  - `21. Tiền và các khoản tương đương tiền` / `Tiền, vàng gửi tại và cho vay các tổ chức tín dụng khác với kỳ hạn gốc không quá 3 tháng` / `31/3/2026 Triệu VND` / `545488202000000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-22 — BID — bank — source_or_metadata_defect

**Question:** Số liệu công bố tại 6. GÓP VỐN, ĐẦU TƯ DÀI HẠN của BID, Đầu tư vào TCKT tại 31/12/2025 > Giá gốc là bao nhiêu?

**Answer:**

> - Đã xác minh — Đầu tư vào TCKT: 810.296.000.000 VND (2025-12-31; consolidated) [claim:518182a06558b9a16e02b3438ebf45b83a99b64b510a2d1f0a425ee27b5250d9]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `188 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `6. GÓP VỐN, ĐẦU TƯ DÀI HẠN` / `Đầu tư vào TCKT` / `31/12/2025 > Giá gốc` / `810296000000 VND`
- Observed coordinates:
  - `6. GÓP VỐN, ĐẦU TƯ DÀI HẠN` / `Đầu tư vào TCKT` / `31/12/2025 > Giá gốc` / `810296000000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-23 — VPB — bank — product_defect

**Question:** Tra theo 16.3 Tài sản Có khác của VPB, Số dư cuối kỳ tại Ngày 31 tháng 3 năm 2026 > Triệu đồng là bao nhiêu?

**Answer:**

> - Đã xác minh — - Trích lập dự phòng nợ phải thu khó đòi / Số dư cuối kỳ: 190.895.000.000 VND (2026-03-31; consolidated) [claim:83f0b5c26f495f209c62efc5229a9781766af2f262be2281625c29fcde01d0f2]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `224 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_table, wrong_row, wrong_column, wrong_position, wrong_value`.
- Expected coordinates:
  - `16.3 Tài sản Có khác` / `Số dư cuối kỳ` / `Ngày 31 tháng 3 năm 2026 > Triệu đồng` / `6579263000000 VND`
- Observed coordinates:
  - `16.4 Dự phòng rủi ro cho các tài sản Có nội bảng khác` / `- Trích lập dự phòng nợ phải thu khó đòi > Số dư cuối kỳ` / `Cho kỳ kế toán 3 tháng kết thúc ngày 31 tháng 3 năm 2026 > Triệu đồng` / `190895000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 16.3 Tài sản Có khác | Số dư cuối kỳ | Ngày 31 tháng 3 năm 2026 > Triệu đồng | 6579263000000 VND; observed 16.4 Dự phòng rủi ro cho các tài sản Có nội bảng khác | - Trích lập dự phòng nợ phải thu khó đòi > Số dư cuối kỳ | Cho kỳ kế toán 3 tháng kết thúc ngày 31 tháng 3 năm 2026 > Triệu đồng | 190895000000 VND. Strict failures: wrong_table, wrong_row, wrong_column, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-24 — ACB — bank — product_defect

**Question:** Theo thuyết minh Tình hình thay đổi vốn chủ sở hữu của ACB, Lợi nhuận chưa phân phối tại Số dư 31.3.2026 là bao nhiêu?

**Answer:**

> - Đã xác minh — Quỹ dự trữ bổ sung vốn điều lệ: 6.519.540.000.000 VND (2026-03-31; consolidated) [claim:d51b02e0848b61c886b6cfac624b8e20e3a03fb6a8271500ac9724959708a557]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `matrix_lookup`.
- Latency total: `95 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `Tình hình thay đổi vốn chủ sở hữu` / `Lợi nhuận chưa phân phối` / `Số dư 31.3.2026` / `29618701000000 VND`
- Observed coordinates:
  - `Tình hình thay đổi vốn chủ sở hữu` / `Quỹ dự trữ bổ sung vốn điều lệ` / `Số dư 31.3.2026` / `6519540000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected Tình hình thay đổi vốn chủ sở hữu | Lợi nhuận chưa phân phối | Số dư 31.3.2026 | 29618701000000 VND; observed Tình hình thay đổi vốn chủ sở hữu | Quỹ dự trữ bổ sung vốn điều lệ | Số dư 31.3.2026 | 6519540000000 VND. Strict failures: operation, wrong_operator, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-25 — TCB — bank — product_defect

**Question:** Trong bảng 15. TÀI SẢN CÓ KHÁC của TCB, Các khoản dự phòng rủi ro cho các tài sản Có nội bảng khác (i) tại 31/12/2025 triệu đồng là bao nhiêu?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `full` / `clarify`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `224 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `15. TÀI SẢN CÓ KHÁC` / `Các khoản dự phòng rủi ro cho các tài sản Có nội bảng khác (i)` / `31/12/2025 <br> *triệu đồng` / `-8301000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 1 exact answer cell(s), but the product returned state clarify without verified claims. Expected: 15. TÀI SẢN CÓ KHÁC | Các khoản dự phòng rủi ro cho các tài sản Có nội bảng khác (i) | 31/12/2025 <br> *triệu đồng | -8301000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-26 — STB — bank — accepted

**Question:** Ô Cho vay bằng vốn tài trợ, ủy thác đầu tư của STB tại Cuối kỳ trong bảng 3 Cho vay khách hàng được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `168 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `3 Cho vay khách hàng` / `Cho vay bằng vốn tài trợ, ủy thác đầu tư` / `Cuối kỳ` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-27 — EIB — bank — product_defect

**Question:** Ô III. Chứng khoán có thời hạn thu hồi dưới 3 tháng kể từ ngày mua của EIB tại Tại ngày 31.03.2026 trong bảng 26.3. Rủi ro thanh khoản được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `review_required` / `clarify`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `131 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, wrong_degradation`.
- Expected coordinates:
  - `26.3. Rủi ro thanh khoản` / `III. Chứng khoán có thời hạn thu hồi dưới 3 tháng kể từ ngày mua` / `Tại ngày 31.03.2026` / `- VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `generic_clarification_instead_of_dash_explanation`.
- Rationale: The response published no number, but returned clarify with a generic ambiguity message instead of the reviewed dash-specific review_required degradation.
- User impact: The investor is protected from a false zero but is not told that the source itself contains an ambiguous dash.
### fresh60-28 — CTG — bank — accepted

**Question:** Ô - Dự phòng cụ thể của CTG tại 31/03/2026 > triệu đồng trong bảng 5. CHỨNG KHOÁN ĐẦU TƯ được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `177 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `5. CHỨNG KHOÁN ĐẦU TƯ` / `- *Dự phòng cụ thể` / `31/03/2026 > triệu đồng` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-29 — EIB — bank — accepted

**Question:** Ô - Dự phòng cho các dịch vụ thanh toán của EIB tại Tại ngày 31.03.2026 trong bảng 12. Các khoản nợ khác được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `162 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `12. Các khoản nợ khác` / `- Dự phòng cho các dịch vụ thanh toán` / `Tại ngày 31.03.2026` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-30 — HDB — bank — accepted

**Question:** Ô Vay NHNN của HDB tại Số cuối kỳ > Triệu VND trong bảng 7. Các khoản nợ Chính phủ và NHNN được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `146 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `7. Các khoản nợ Chính phủ và NHNN` / `Vay NHNN` / `Số cuối kỳ > Triệu VND` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-31 — VRE — real_estate — source_or_metadata_defect

**Question:** Đối chiếu tại 8. HÀNG TỒN KHO của VRE, Nguyên liệu, vật liệu thay đổi thế nào từ Tại 31/12/2025 > Giá gốc sang Tại 31/03/2026 > Giá gốc?

**Answer:**

> - Đã xác minh — Nguyên liệu, vật liệu: 9.012.000.000 VND (2026-03-31; consolidated) [claim:400971bd574da557d6a0014db7367a3136ffcbfc5435af2c9e72b66b3c509f07]
> - Đã xác minh — Nguyên liệu, vật liệu: 9.881.000.000 VND (2025-12-31; consolidated) [claim:a25270c922eea3cbdf47615224778958cb09060ded557361259c4f2db00a2c7d]
> - Được tính từ 2 số liệu đã xác minh — Nguyên liệu, vật liệu: -869.000.000 VND (2026-03-31; consolidated) (tính toán) [claim:4ff0aa5bb3fbf927945a38493985225665743fa01eb4a6a71fc6c33da1b10abd]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `129 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `8. HÀNG TỒN KHO` / `Nguyên liệu, vật liệu` / `Tại 31/12/2025 > Giá gốc` / `9881000000 VND`
  - `8. HÀNG TỒN KHO` / `Nguyên liệu, vật liệu` / `Tại 31/03/2026 > Giá gốc` / `9012000000 VND`
- Observed coordinates:
  - `8. HÀNG TỒN KHO` / `Nguyên liệu, vật liệu` / `Tại 31/03/2026 > Giá gốc` / `9012000000 VND`
  - `8. HÀNG TỒN KHO` / `Nguyên liệu, vật liệu` / `Tại 31/12/2025 > Giá gốc` / `9881000000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-32 — NVL — real_estate — product_defect

**Question:** Theo thuyết minh 24 VAY của NVL, (b) Vay dài hạn > Tổng cộng thay đổi thế nào từ 31/12/2025 VND sang 31/03/2026 VND?

**Answer:**

> - Đã xác minh — Phải thu về cung cấp hàng hóa dịch vụ khác / Tổng cộng: 3.332.295.686.964 VND (2026-03-31; consolidated) [claim:14a57dc5704a0b228a15816f4d064f980f1be7a04e9dbcea9d60045251add534]
> - Đã xác minh — Phải thu về cung cấp hàng hóa dịch vụ khác / Tổng cộng: 3.274.282.872.300 VND (2025-12-31; consolidated) [claim:43b79ad329a9586a109801f3e2391467ad5d47ff1a7596d74a0f0aa896f621a7]
> - Được tính từ 2 số liệu đã xác minh — Phải thu về cung cấp hàng hóa dịch vụ khác / Tổng cộng: 58.012.814.664 VND (2026-03-31; consolidated) (tính toán) [claim:dcbab439d5cb5f5b16cae9a99cc0b5b91fe3f7ad9e6eef71e565fc1fbd7bf678]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `273 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value`.
- Expected coordinates:
  - `24 VAY` / `(b) Vay dài hạn > Tổng cộng` / `31/12/2025 <br> VND` / `22451344400688 VND`
  - `24 VAY` / `(b) Vay dài hạn > Tổng cộng` / `31/03/2026 <br> VND` / `23715864242509 VND`
- Observed coordinates:
  - `6. PHẢI THU NGẮN HẠN CỦA KHÁCH HÀNG` / `Phải thu về cung cấp hàng hóa dịch vụ khác > Tổng cộng` / `31/03/2026 VND` / `3332295686964 VND`
  - `6. PHẢI THU NGẮN HẠN CỦA KHÁCH HÀNG` / `Phải thu về cung cấp hàng hóa dịch vụ khác > Tổng cộng` / `31/12/2025 VND` / `3274282872300 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 24 VAY | (b) Vay dài hạn > Tổng cộng | 31/12/2025 <br> VND | 22451344400688 VND; 24 VAY | (b) Vay dài hạn > Tổng cộng | 31/03/2026 <br> VND | 23715864242509 VND; observed 6. PHẢI THU NGẮN HẠN CỦA KHÁCH HÀNG | Phải thu về cung cấp hàng hóa dịch vụ khác > Tổng cộng | 31/03/2026 VND | 3332295686964 VND; 6. PHẢI THU NGẮN HẠN CỦA KHÁCH HÀNG | Phải thu về cung cấp hàng hóa dịch vụ khác > Tổng cộng | 31/12/2025 VND | 3274282872300 VND. Strict failures: wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-33 — VRE — real_estate — product_defect

**Question:** Từ số liệu trong 7. PHẢI THU KHÁC của VRE, Ngắn hạn: > Phải thu về hợp tác đầu tư thay đổi thế nào từ Tại 31/12/2025 sang Tại 31/03/2026?

**Answer:**

> - Đã xác minh — Ngắn hạn: / Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc: 625.829.000.000 VND (2026-03-31; consolidated) [claim:05843b3c6337eb00b75e8d059550060f95cdec9e0e4ac2ff666779e7d60c7166]
> - Đã xác minh — Ngắn hạn: / Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc: 151.359.000.000 VND (2025-12-31; consolidated) [claim:4cc9e4afe15b5eb05a38cc09f3f8e0cb4ed4cb8e9043ade2acf6336f39e6b7f2]
> - Được tính từ 2 số liệu đã xác minh — Ngắn hạn: / Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc: 474.470.000.000 VND (2026-03-31; consolidated) (tính toán) [claim:93286a394fe087bdc5a4f0cb49232d09efe27e4defb31bb7a601404fbf9ae902]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `178 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_row, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value`.
- Expected coordinates:
  - `7. PHẢI THU KHÁC` / `Ngắn hạn: > Phải thu về hợp tác đầu tư` / `Tại 31/12/2025` / `363552000000 VND`
  - `7. PHẢI THU KHÁC` / `Ngắn hạn: > Phải thu về hợp tác đầu tư` / `Tại 31/03/2026` / `278180000000 VND`
- Observed coordinates:
  - `7. PHẢI THU KHÁC` / `Ngắn hạn: > Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc` / `Tại 31/03/2026` / `625829000000 VND`
  - `7. PHẢI THU KHÁC` / `Ngắn hạn: > Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc` / `Tại 31/12/2025` / `151359000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 7. PHẢI THU KHÁC | Ngắn hạn: > Phải thu về hợp tác đầu tư | Tại 31/12/2025 | 363552000000 VND; 7. PHẢI THU KHÁC | Ngắn hạn: > Phải thu về hợp tác đầu tư | Tại 31/03/2026 | 278180000000 VND; observed 7. PHẢI THU KHÁC | Ngắn hạn: > Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc | Tại 31/03/2026 | 625829000000 VND; 7. PHẢI THU KHÁC | Ngắn hạn: > Lãi phải thu từ các khoản tiền gửi ngân hàng, đặt cọc | Tại 31/12/2025 | 151359000000 VND. Strict failures: wrong_row, wrong_position, wrong_value, wrong_derived_source_set, wrong_derived_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-34 — VRE — real_estate — product_defect

**Question:** Dựa trên bảng 20. DOANH THU CHỜ PHÂN BỔ của VRE, TỔNG CỘNG thay đổi thế nào từ Tại 31/12/2025 sang Tại 31/03/2026?

**Answer:**

> - Đã xác minh — TỔNG CỘNG: 133.645.000.000 VND (2026-03-31; consolidated) [claim:662655bbddc2ea4f46432c3ade371bce5324db7b9a29ff336494710024df7800]
> - Đã xác minh — TỔNG CỘNG: 133.239.000.000 VND (2025-12-31; consolidated) [claim:2d9d01b39793e7afbcf2ea7b834894b309874ec65eb8e0e43cb9a1306218c5f4]
> - Đã xác minh — TỔNG CỘNG: 1.254.859.000.000 VND (2026-03-31; consolidated) [claim:936010821b2aadf47cc140d961a93f012cd3243bd9e4b9bea8b22f1b5305caf5]
> - Đã xác minh — TỔNG CỘNG: 185.792.000.000 VND (2026-03-31; consolidated) [claim:d7f41732ad6b46035728b873759dcd565701ee69849ef92aac8c861de6f54cb2]
> - Đã xác minh — TỔNG CỘNG: 152.929.000.000 VND (2026-03-31; consolidated) [claim:621389911a7de2f9d1ecfed2dd89e6f1797538178150fd284481c56b3c7af922]
> - Đã xác minh — TỔNG CỘNG: 1.298.757.000.000 VND (2025-12-31; consolidated) [claim:9b5439324a76ea5c3cef7d73c56d34b4f3103ddca23721244c3b8292135dedda]
> - Đã xác minh — TỔNG CỘNG: 162.686.000.000 VND (2025-12-31; consolidated) [claim:ce9df5daad36a2d7b6450eb6201aee3c5bc5f025b2af8d2cb16d8d95eb16ab0b]
> - Đã xác minh — TỔNG CỘNG: 3.788.657.000.000 VND (2026-03-31; consolidated) [claim:55979f3916f31ae0cb0c6e1600f8d474d75433e529291a695780ddaa65e6decc]
> - Đã xác minh — TỔNG CỘNG: 1.324.501.000.000 VND (2026-03-31; consolidated) [claim:fd83934f0e75fadbf3f157b660fcbc88ff1b6034b88a1d35794f957691440f4e]
> - Đã xác minh — TỔNG CỘNG: 231.152.000.000 VND (2026-03-31; consolidated) [claim:cc93f4f1185e380fa5cc14587a294d8b82d4a616b228b1ee07494f6f02e32722]
> - Đã xác minh — TỔNG CỘNG: 82.346.000.000 VND (2026-03-31; consolidated) [claim:2b651902c07b2ed4479cbb07bec265052b30617cb2df82bae30c0d2868399372]
> - Đã xác minh — TỔNG CỘNG: 309.096.000.000 VND (2025-12-31; consolidated) [claim:588c5b54fccaa296820f0542c245ec3899d11c705ad2d52fd06edd86cda9f156]
> - Đã xác minh — TỔNG CỘNG: 1.319.815.000.000 VND (2025-12-31; consolidated) [claim:62b27b035dcae8af8d63eaee6308c3999f9fef590c173c856df33954d03a17d8]
> - Đã xác minh — TỔNG CỘNG: 4.434.617.000.000 VND (2025-12-31; consolidated) [claim:ad68b4c1ad1464c61b60aa722e10de79c6520f0a9703916cf3beb9627c70461d]
> - Đã xác minh — TỔNG CỘNG: 267.062.000.000 VND (2025-12-31; consolidated) [claim:bcf7ba78e4813970a0231db4d3e2ad5ec221954cff262bb50e041f345fcb18d6]
> - Đã xác minh — TỔNG CỘNG: 389.079.000.000 VND (2026-03-31; consolidated) [claim:b49289b1ae924a68a277bd83c0342f89152840c74efabb89cc2aa0a8df255a7b]
> - Đã xác minh — TỔNG CỘNG: 1.252.778.000.000 VND (2026-03-31; consolidated) [claim:aaf90ea8e8a1c7766aca9b99075f2523601e6f2db4bf6439e30879dfb7d45298]
> - Đã xác minh — TỔNG CỘNG: 1.718.159.000.000 VND (2025-12-31; consolidated) [claim:3f8c8315cc21fb3aac4db7d14edbfbff7e9227a7873d440d7786043204abc230]
> - Được tính từ 2 số liệu đã xác minh — TỔNG CỘNG: -465.381.000.000 VND (2026-03-31; consolidated) (tính toán) [claim:800a1c5eb36f89e6c73fa037339d21e264fb8e996e1623dd7de562a16cb8d497]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `284 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_source_set, wrong_position, wrong_derived_source_set, wrong_derived_value`.
- Expected coordinates:
  - `20. DOANH THU CHỜ PHÂN BỔ` / `TỔNG CỘNG` / `Tại 31/12/2025` / `162686000000 VND`
  - `20. DOANH THU CHỜ PHÂN BỔ` / `TỔNG CỘNG` / `Tại 31/03/2026` / `185792000000 VND`
- Observed coordinates:
  - `5. ĐẦU TƯ NẮM GIỮ ĐẾN NGÀY ĐÁO HẠN` / `TỔNG CỘNG` / `Tại 31/03/2026` / `133645000000 VND`
  - `5. ĐẦU TƯ NẮM GIỮ ĐẾN NGÀY ĐÁO HẠN` / `TỔNG CỘNG` / `Tại 31/12/2025` / `133239000000 VND`
  - `6.2 Trả trước cho người bán ngắn hạn` / `TỔNG CỘNG` / `Tại 31/03/2026` / `1254859000000 VND`
  - `20. DOANH THU CHỜ PHÂN BỔ` / `TỔNG CỘNG` / `Tại 31/03/2026` / `185792000000 VND`
  - `15. PHẢI TRẢ NGƯỜI BÁN NGẮN HẠN` / `TỔNG CỘNG` / `Tại 31/03/2026` / `152929000000 VND`
  - `6.2 Trả trước cho người bán ngắn hạn` / `TỔNG CỘNG` / `Tại 31/12/2025` / `1298757000000 VND`
  - `20. DOANH THU CHỜ PHÂN BỔ` / `TỔNG CỘNG` / `Tại 31/12/2025` / `162686000000 VND`
  - `4. TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN` / `TỔNG CỘNG` / `Tại 31/03/2026` / `3788657000000 VND`
  - `6.1 Phải thu ngắn hạn của khách hàng` / `TỔNG CỘNG` / `Tại 31/03/2026` / `1324501000000 VND`
  - `14. CHI PHÍ XÂY DỰNG CƠ BẢN DỞ DANG` / `TỔNG CỘNG` / `Tại 31/03/2026` / `231152000000 VND`
  - `16. NGƯỜI MUA TRẢ TIỀN TRƯỚC NGẮN HẠN` / `TỔNG CỘNG` / `Tại 31/03/2026` / `82346000000 VND`
  - `16. NGƯỜI MUA TRẢ TIỀN TRƯỚC NGẮN HẠN` / `TỔNG CỘNG` / `Tại 31/12/2025` / `309096000000 VND`
  - `6.1 Phải thu ngắn hạn của khách hàng` / `TỔNG CỘNG` / `Tại 31/12/2025` / `1319815000000 VND`
  - `4. TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN` / `TỔNG CỘNG` / `Tại 31/12/2025` / `4434617000000 VND`
  - `14. CHI PHÍ XÂY DỰNG CƠ BẢN DỞ DANG` / `TỔNG CỘNG` / `Tại 31/12/2025` / `267062000000 VND`
  - `17. THUẾ VÀ CÁC KHOẢN PHẢI NỘP NHÀ NƯỚC` / `TỔNG CỘNG` / `Tại 31/03/2026` / `389079000000 VND`
  - `18. CHI PHÍ PHẢI TRẢ NGẮN HẠN` / `TỔNG CỘNG` / `Tại 31/03/2026` / `1252778000000 VND`
  - `17. THUẾ VÀ CÁC KHOẢN PHẢI NỘP NHÀ NƯỚC` / `TỔNG CỘNG` / `Tại 31/12/2025` / `1718159000000 VND`
- Human decision: `product_defect` / `ambiguous_total_overretrieval`.
- Rationale: The question identifies one table and two periods, but the product published 18 similarly named TOTAL cells from many tables and derived a value from the wrong pair.
- User impact: The answer is noisy, misleading and unusable because unrelated totals are mixed together.

### fresh60-35 — VHM — real_estate — product_defect

**Question:** Theo bảng nguồn, cộng Chi phí sản xuất kinh doanh dở dang (ii) và Hàng tồn kho khác (iv) của VHM tại Ngày 31 tháng 3 năm 2026 > Giá gốc trong bảng 9. HÀNG TỒN KHO.

**Answer:**

> - Đã xác minh — Chi phí sản xuất kinh doanh dở dang (ii): 14.662.771.000.000 VND (2026-03-31; consolidated) [claim:7a0c6d5df8b2bf24039883f3e7df2984ed99d1dd84bc1ff861287e3398083043]
> - Đã xác minh — Hàng tồn kho khác (iv): 2.397.306.000.000 VND (2026-03-31; consolidated) [claim:d8e0d3fdcee64c828fca6d03598d99fc23a9184efdb8bd305f55119d2a719cf2]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `aggregation` / `row_lookup`.
- Latency total: `297 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_position, wrong_derived_count`.
- Expected coordinates:
  - `9. HÀNG TỒN KHO` / `Chi phí sản xuất kinh doanh dở dang (ii)` / `Ngày 31 tháng 3 năm 2026 > Giá gốc` / `14662771000000 VND`
  - `9. HÀNG TỒN KHO` / `Hàng tồn kho khác (iv)` / `Ngày 31 tháng 3 năm 2026 > Giá gốc` / `2397306000000 VND`
- Observed coordinates:
  - `9. HÀNG TỒN KHO` / `Chi phí sản xuất kinh doanh dở dang (ii)` / `Ngày 31 tháng 3 năm 2026 > Giá gốc` / `14662771000000 VND`
  - `9. HÀNG TỒN KHO` / `Hàng tồn kho khác (iv)` / `Ngày 31 tháng 3 năm 2026 > Giá gốc` / `2397306000000 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 2 source cells and a complete aggregation result, but only 2 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-36 — KDH — real_estate — product_defect

**Question:** Hãy tính tổng Vay ngân hàng (Thuyết minh số 22.1) và Vay ngân hàng (Thuyết minh số 22.2) của KDH tại Ngày 31 tháng 03 năm 2026 trong bảng 22. VAY.

**Answer:**

> - Đã xác minh — Tài sản thuế thu nhập hoãn lại / Chênh lệch do đánh giá lại giá trị tài sản khi góp vốn vào công ty con: -11.399.876 VND (2026-03-31; consolidated) [claim:9bbd59a47550ba3184052ba7c2c91511c89a3ae7874f0886d954f0433e676ab8]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `aggregation` / `point_lookup`.
- Latency total: `231 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_count`.
- Expected coordinates:
  - `22. VAY` / `Vay ngân hàng (Thuyết minh số 22.1)` / `Ngày 31 tháng 03 năm 2026` / `1250000000000 VND`
  - `22. VAY` / `Vay ngân hàng (Thuyết minh số 22.2)` / `Ngày 31 tháng 03 năm 2026` / `13395790342000 VND`
- Observed coordinates:
  - `30.3 Thuế TNDN hoãn lại` / `Tài sản thuế thu nhập hoãn lại > Chênh lệch do đánh giá lại giá trị tài sản khi góp vốn vào công ty con` / `Báo cáo kết quả hoạt động kinh doanh hợp nhất > Cho kỳ kế toán 3 tháng kết thúc ngày 31 tháng 03 năm 2026 > Ngày 31 tháng 12 năm 2025` / `-11399876 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 22. VAY | Vay ngân hàng (Thuyết minh số 22.1) | Ngày 31 tháng 03 năm 2026 | 1250000000000 VND; 22. VAY | Vay ngân hàng (Thuyết minh số 22.2) | Ngày 31 tháng 03 năm 2026 | 13395790342000 VND; observed 30.3 Thuế TNDN hoãn lại | Tài sản thuế thu nhập hoãn lại > Chênh lệch do đánh giá lại giá trị tài sản khi góp vốn vào công ty con | Báo cáo kết quả hoạt động kinh doanh hợp nhất > Cho kỳ kế toán 3 tháng kết thúc ngày 31 tháng 03 năm 2026 > Ngày 31 tháng 12 năm 2025 | -11399876 VND. Strict failures: operation, wrong_operator, wrong_source_set, wrong_table, wrong_row, wrong_column, wrong_position, wrong_value, wrong_derived_count. Source review also confirms 'Ng?n VND' requires a 1,000 multiplier, an alias the current parser does not scale.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-37 — VIC — real_estate — product_defect

**Question:** Tóm tắt ba dòng Chi phí sản xuất kinh doanh dở dang hoạt động sản xuất, Dự phòng giảm giá hàng tồn kho và Giá trị thuần của hàng tồn kho của VIC tại Số cuối kỳ theo bảng 8. HÀNG TỒN KHO, kèm số liệu và nguồn.

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `table_summary` / `None`.
- Latency total: `163 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `8. HÀNG TỒN KHO` / `Chi phí sản xuất kinh doanh dở dang hoạt động sản xuất` / `Số cuối kỳ` / `5735622000000 VND`
  - `8. HÀNG TỒN KHO` / `Dự phòng giảm giá hàng tồn kho` / `Số cuối kỳ` / `-14075425000000 VND`
  - `8. HÀNG TỒN KHO` / `Giá trị thuần của hàng tồn kho` / `Số cuối kỳ` / `217153958000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 3 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: 8. HÀNG TỒN KHO | Chi phí sản xuất kinh doanh dở dang hoạt động sản xuất | Số cuối kỳ | 5735622000000 VND; 8. HÀNG TỒN KHO | Dự phòng giảm giá hàng tồn kho | Số cuối kỳ | -14075425000000 VND; 8. HÀNG TỒN KHO | Giá trị thuần của hàng tồn kho | Số cuối kỳ | 217153958000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-38 — DIG — real_estate — transport_or_operational_defect

**Question:** Tóm tắt ba dòng 5- Doanh thu tài chính, Chênh lệch tỷ giá và Lãi tiền gửi, cho vay của DIG tại Năm nay - Lũy kế theo bảng 5- Doanh thu tài chính, kèm số liệu và nguồn.

**Answer:**

> —

- Expected / observed state: `full` / `None`.
- Expected / observed operation: `table_summary` / `None`.
- Latency total: `92 ms`; transport: `False`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `5- Doanh thu tài chính` / `5- Doanh thu tài chính` / `Năm nay - Lũy kế` / `29439008905 VND`
  - `5- Doanh thu tài chính` / `Chênh lệch tỷ giá` / `Năm nay - Lũy kế` / `467786 VND`
  - `5- Doanh thu tài chính` / `Lãi tiền gửi, cho vay` / `Năm nay - Lũy kế` / `29430609479 VND`
- Observed coordinates:
  - —
- Human decision: `transport_or_operational_defect` / `policy_blocked_transport`.
- Rationale: HTTP/SSE flow ended with {'code': 'POLICY_BLOCKED', 'message': 'Chat turn failed.'}; no answer/state was delivered although the frozen source coordinate exists.
- User impact: The investor receives no answer and cannot distinguish a system failure from unavailable data.

### fresh60-39 — DXG — real_estate — product_defect

**Question:** Tra theo 9. PHẢI THU KHÁC của DXG, Ngắn hạn > Ký quỹ, ký cược cho các hợp đồng tiếp thị và phân phối dự án bất động sản tại Ngày 31 tháng 03 năm 2026 là bao nhiêu?

**Answer:**

> - Đã xác minh — Ngắn hạn / Ký quỹ, ký cược cho các hợp đồng tiếp thị và phân phối dự án bất động sản: 3.832.209.894.171 VND (2026-03-31; consolidated) [claim:f6828da9d59635eac146176b9b874590fcbf6e335fc2f8688616ab6a4976a01b]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `156 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_position`.
- Expected coordinates:
  - `9. PHẢI THU KHÁC` / `Ngắn hạn > Ký quỹ, ký cược cho các hợp đồng tiếp thị và phân phối dự án bất động sản` / `Ngày 31 tháng 03 năm 2026` / `3832209894171 VND`
- Observed coordinates:
  - `9. PHẢI THU KHÁC` / `Ngắn hạn > Ký quỹ, ký cược cho các hợp đồng tiếp thị và phân phối dự án bất động sản` / `Ngày 31 tháng 03 năm 2026` / `3832209894171 VND`
- Human decision: `product_defect` / `operation_contract_mismatch`.
- Rationale: The exact source cell and value were found, but a hierarchical matrix request was executed as point_lookup and position lineage was omitted.
- User impact: The visible value is correct, but the planner contract and auditable execution path are inconsistent.

### fresh60-40 — KBC — real_estate — product_defect

**Question:** Theo thuyết minh 20. VAY của KBC, Vay ngắn hạn > Vay ngắn hạn và dài hạn đến hạn trả ngân hàng tại Ngày 31 tháng 3 năm 2026 là bao nhiêu?

**Answer:**

> - Đã xác minh — Ngắn hạn / Chi phí phát triển cơ sở hạ tầng trích trước đối với phần doanh thu đã được ghi nhận: 2.996.563.029.165 VND (2026-03-31; consolidated) [claim:8b1988008259cc61e320fded479dbe9b909cd78429c91a5d9380c5e594032f7e]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `234 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_table, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `20. VAY` / `Vay ngắn hạn > Vay ngắn hạn và dài hạn đến hạn trả ngân hàng (*)` / `Ngày 31 tháng 3 năm 2026` / `1688826788224 VND`
- Observed coordinates:
  - `18. CHI PHÍ PHẢI TRẢ` / `Ngắn hạn > Chi phí phát triển cơ sở hạ tầng trích trước đối với phần doanh thu đã được ghi nhận` / `Ngày 31 tháng 3 năm 2026` / `2996563029165 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 20. VAY | Vay ngắn hạn > Vay ngắn hạn và dài hạn đến hạn trả ngân hàng (*) | Ngày 31 tháng 3 năm 2026 | 1688826788224 VND; observed 18. CHI PHÍ PHẢI TRẢ | Ngắn hạn > Chi phí phát triển cơ sở hạ tầng trích trước đối với phần doanh thu đã được ghi nhận | Ngày 31 tháng 3 năm 2026 | 2996563029165 VND. Strict failures: operation, wrong_operator, wrong_table, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-41 — DXS — real_estate — product_defect

**Question:** Trong bảng 8. PHẢI THU KHÁC của DXS, Ngắn hạn > Khác tại Ngày 31 tháng 03 năm 2026 là bao nhiêu?

**Answer:**

> - Đã xác minh — Ngắn hạn / Tạm hoàn ứng cho chủ đầu tư - Công ty CP Đầu tư Kinh doanh Bất động sản Hà An ("Hà An"): 1.030.318.057.975 VND (2026-03-31; consolidated) [claim:73c38951c6b98a307294659664085045b2b734cbb85d2e3ff29fcdf3a362fe66]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `153 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `8. PHẢI THU KHÁC` / `Ngắn hạn > Khác` / `Ngày 31 tháng 03 năm 2026` / `620813930139 VND`
- Observed coordinates:
  - `8. PHẢI THU KHÁC` / `Ngắn hạn > Tạm hoàn ứng cho chủ đầu tư - Công ty CP Đầu tư Kinh doanh Bất động sản Hà An ("Hà An")` / `Ngày 31 tháng 03 năm 2026` / `1030318057975 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 8. PHẢI THU KHÁC | Ngắn hạn > Khác | Ngày 31 tháng 03 năm 2026 | 620813930139 VND; observed 8. PHẢI THU KHÁC | Ngắn hạn > Tạm hoàn ứng cho chủ đầu tư - Công ty CP Đầu tư Kinh doanh Bất động sản Hà An ("Hà An") | Ngày 31 tháng 03 năm 2026 | 1030318057975 VND. Strict failures: operation, wrong_operator, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-42 — NLG — real_estate — product_defect

**Question:** Ô DNWF > Đặt cọc của NLG tại 31/03/2026 trong bảng 33. NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `review_required` / `clarify`.
- Expected / observed operation: `matrix_lookup` / `None`.
- Latency total: `201 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, wrong_degradation`.
- Expected coordinates:
  - `33. NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN` / `DNWF > Đặt cọc` / `31/03/2026` / `- VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `generic_clarification_instead_of_dash_explanation`.
- Rationale: The response published no number, but returned clarify with a generic ambiguity message instead of the reviewed dash-specific review_required degradation.
- User impact: The investor is protected from a false zero but is not told that the source itself contains an ambiguous dash.

### fresh60-43 — HDC — real_estate — source_or_metadata_defect

**Question:** Tra theo 6. Hàng tồn kho của HDC, - Hàng hóa tại 31/03/2026 > Giá gốc là bao nhiêu?

**Answer:**

> - Đã xác minh — - Hàng hóa: 128.490.748 VND (2026-03-31; consolidated) [claim:3e78e49dd1eac9bd44eb6c65c628e714b1ebc6703de8322d8ecaa40d113ca26d]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `123 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `6. Hàng tồn kho` / `- Hàng hóa` / `31/03/2026 > Giá gốc` / `128490748 VND`
- Observed coordinates:
  - `6. Hàng tồn kho` / `- Hàng hóa` / `31/03/2026 > Giá gốc` / `128490748 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-44 — HDG — real_estate — source_or_metadata_defect

**Question:** Theo thuyết minh 10. Chi phí xây dựng cơ bản dở dang của HDG, Dự án thủy điện Sơn Linh, Sơn Nham tại Tại ngày 31/03/2026 là bao nhiêu?

**Answer:**

> - Đã xác minh — Dự án thủy điện Sơn Linh, Sơn Nham: 77.763.892.981 VND (2026-03-31; consolidated) [claim:48004bfe8b7b8caa8c4e9b69dc882092b1bdf35692b477b3ec6eb53829292fe1]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `165 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `10. Chi phí xây dựng cơ bản dở dang` / `Dự án thủy điện Sơn Linh, Sơn Nham` / `Tại ngày 31/03/2026` / `77763892981 VND`
- Observed coordinates:
  - `10. Chi phí xây dựng cơ bản dở dang` / `Dự án thủy điện Sơn Linh, Sơn Nham` / `Tại ngày 31/03/2026` / `77763892981 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-45 — PDR — real_estate — product_defect

**Question:** Trong bảng 7. PHẢI THU KHÁC của PDR, Khác tại Tại 31 tháng 3 năm 2026 - Giá trị (VND) là bao nhiêu?

**Answer:**

> - Đã xác minh — Phải thu khác: 2.590.000.000 VND (2026-03-31; consolidated) [claim:fe4df8795f51ff5f6d8902f78e4035a23138ec4b392c5e1a8113b303f77ccd2d]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `162 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_row, wrong_column, wrong_value`.
- Expected coordinates:
  - `7. PHẢI THU KHÁC` / `Khác` / `Tại 31 tháng 3 năm 2026 - Giá trị (VND)` / `26467167767 VND`
- Observed coordinates:
  - `7. PHẢI THU KHÁC` / `Phải thu khác` / `Tại 31 tháng 12 năm 2025 - Giá trị (VND)` / `2590000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 7. PHẢI THU KHÁC | Khác | Tại 31 tháng 3 năm 2026 - Giá trị (VND) | 26467167767 VND; observed 7. PHẢI THU KHÁC | Phải thu khác | Tại 31 tháng 12 năm 2025 - Giá trị (VND) | 2590000000 VND. Strict failures: wrong_row, wrong_column, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-46 — BCM — real_estate — product_defect

**Question:** Số liệu công bố tại 23b. Vay dài hạn của BCM, - Chi phí phát hành trái phiếu tại Số cuối kỳ là bao nhiêu?

**Answer:**

> - Đã xác minh — Ngân hàng TMCP Đầu tư và Phát triển Việt Nam – Chi nhánh Nam Kỳ Khởi Nghĩa / - Chi phí phát hành trái phiếu: -5.540.509.588 VND (2026-03-31; consolidated) [claim:936d3e5d3e71334daab2cf3417b5d6ef09fcf4bcbbf8f8de794d72fb05bc80f2]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `263 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_table, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `23b. Vay dài hạn` / `- Chi phí phát hành trái phiếu` / `Số cuối kỳ` / `-3242374428 VND`
- Observed coordinates:
  - `23b. Vay dài hạn` / `Ngân hàng TMCP Đầu tư và Phát triển Việt Nam – Chi nhánh Nam Kỳ Khởi Nghĩa > - Chi phí phát hành trái phiếu` / `Số cuối kỳ` / `-5540509588 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 23b. Vay dài hạn | - Chi phí phát hành trái phiếu | Số cuối kỳ | -3242374428 VND; observed 23b. Vay dài hạn | Ngân hàng TMCP Đầu tư và Phát triển Việt Nam – Chi nhánh Nam Kỳ Khởi Nghĩa > - Chi phí phát hành trái phiếu | Số cuối kỳ | -5540509588 VND. Strict failures: wrong_table, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-47 — DIG — real_estate — product_defect

**Question:** Tra theo 2- Giảm trừ Doanh thu của DIG, Hàng bán bị trả lại tại Năm nay - Lũy kế là bao nhiêu?

**Answer:**

> - Đã xác minh — 2- Giảm trừ Doanh thu: 19.700.856.474 VND (2026-03-31; consolidated) [claim:08d837507843cea0c34eb6c4c40b84d2c27a2c031c835289c68237af7d93061f]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `260 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_row`.
- Expected coordinates:
  - `2- Giảm trừ Doanh thu` / `Hàng bán bị trả lại` / `Năm nay - Lũy kế` / `19700856474 VND`
- Observed coordinates:
  - `2- Giảm trừ Doanh thu` / `2- Giảm trừ Doanh thu` / `Năm nay - Lũy kế` / `19700856474 VND`
- Human decision: `product_defect` / `semantic_coordinate_mismatch`.
- Rationale: The numeric value may coincide with the target, but the published document/table/row semantics differ from the frozen coordinate; strict failures: wrong_row.
- User impact: A plausible number is attached to the wrong financial concept, weakening trust and auditability.

### fresh60-48 — PDR — real_estate — accepted

**Question:** Ô Dự án Thuận An 1 và Thuận An 2 (iii) của PDR tại Tại 31 tháng 3 năm 2026 - Dự phòng (VND) trong bảng 8. HÀNG TỒN KHO được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `100 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `8. HÀNG TỒN KHO` / `Dự án Thuận An 1 và Thuận An 2 (iii)` / `Tại 31 tháng 3 năm 2026 - Dự phòng (VND)` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-49 — DXS — real_estate — accepted

**Question:** Ô Phân bổ chi phí phát hành trái phiếu của DXS tại Kỳ này trong bảng 24. VAY được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `127 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `24. VAY` / `Phân bổ chi phí phát hành trái phiếu` / `Kỳ này` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-50 — DXG — real_estate — accepted

**Question:** Ô Phải thu về cho vay ngắn hạn của DXG tại Tại ngày 31/12/2025 (được phân loại lại) VND trong bảng 36. SỐ LIỆU SO SÁNH được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `180 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `36. SỐ LIỆU SO SÁNH` / `Phải thu về cho vay ngắn hạn` / `Tại ngày 31/12/2025 (được phân loại lại) <br> VND` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-51 — HCM — securities — source_or_metadata_defect

**Question:** Đối chiếu tại 3.10 Phải trả cho các hoạt động giao dịch chứng khoán của HCM, Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm thay đổi thế nào từ Tại ngày 31.12.2025 VND sang Tại ngày 31.03.2026 VND?

**Answer:**

> - Đã xác minh — Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm: 76.435.331.768 VND (2026-03-31; separate) [claim:d8b37487258b13cddf11eb86fcc291d56399468c55e87ac3169adb16b5f5f2aa]
> - Đã xác minh — Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm: 148.143.526.000 VND (2025-12-31; separate) [claim:1d44537ab0fa70c0a850fcbc97ef310eddb756598f221380db1cbe218c426608]
> - Được tính từ 2 số liệu đã xác minh — Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm: -71.708.194.232 VND (2026-03-31; separate) (tính toán) [claim:085df856d3225a879011eed8a3a8a244b4f5e74af5e6f31e54e306312867cd77]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `comparison` / `comparison`.
- Latency total: `171 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `3.10 Phải trả cho các hoạt động giao dịch chứng khoán` / `Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm` / `Tại ngày 31.12.2025 VND` / `148143526000 VND`
  - `3.10 Phải trả cho các hoạt động giao dịch chứng khoán` / `Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm` / `Tại ngày 31.03.2026 VND` / `76435331768 VND`
- Observed coordinates:
  - `3.10 Phải trả cho các hoạt động giao dịch chứng khoán` / `Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm` / `Tại ngày 31.03.2026 VND` / `76435331768 VND`
  - `3.10 Phải trả cho các hoạt động giao dịch chứng khoán` / `Phải trả nhà đầu tư tiền mua chứng quyền có bảo đảm` / `Tại ngày 31.12.2025 VND` / `148143526000 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-52 — HCM — securities — product_defect

**Question:** Theo thuyết minh 3.4 Các khoản phải thu của HCM, Phải thu các dịch vụ công ty chứng khoán cung cấp > Phải thu tiền mua trái phiếu chính phủ, cổ phiếu thay đổi thế nào từ Tại ngày 31.12.2025 VND sang Tại ngày 31.03.2026 VND?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `full` / `review_required`.
- Expected / observed operation: `comparison` / `None`.
- Latency total: `196 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set, wrong_derived_count`.
- Expected coordinates:
  - `3.4 Các khoản phải thu` / `Phải thu các dịch vụ công ty chứng khoán cung cấp > Phải thu tiền mua trái phiếu chính phủ, cổ phiếu` / `Tại ngày 31.12.2025 VND` / `522060500000 VND`
  - `3.4 Các khoản phải thu` / `Phải thu các dịch vụ công ty chứng khoán cung cấp > Phải thu tiền mua trái phiếu chính phủ, cổ phiếu` / `Tại ngày 31.03.2026 VND` / `17000000000 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 2 exact answer cell(s), but the product returned state review_required without verified claims. Expected: 3.4 Các khoản phải thu | Phải thu các dịch vụ công ty chứng khoán cung cấp > Phải thu tiền mua trái phiếu chính phủ, cổ phiếu | Tại ngày 31.12.2025 VND | 522060500000 VND; 3.4 Các khoản phải thu | Phải thu các dịch vụ công ty chứng khoán cung cấp > Phải thu tiền mua trái phiếu chính phủ, cổ phiếu | Tại ngày 31.03.2026 VND | 17000000000 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-53 — SSI — securities — product_defect

**Question:** Cộng hai khoản Cổ phiếu chưa niêm yết và Cổ phiếu chưa niêm yết khác của SSI tại Số cuối kỳ > Giá gốc VND trong bảng 7.2 Tài sản tài chính AFS.

**Answer:**

> - Đã xác minh — Cổ phiếu chưa niêm yết khác: 97.130.761.619 VND (2026-03-31; consolidated) [claim:e778f99d0f964d9c1b55e803765bdfad0e196afb997da81ec555518918994d86]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `aggregation` / `point_lookup`.
- Latency total: `296 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_source_set, wrong_row, wrong_position, wrong_value, wrong_derived_count`.
- Expected coordinates:
  - `7.2 Tài sản tài chính AFS` / `Cổ phiếu chưa niêm yết` / `Số cuối kỳ > Giá gốc VND` / `279300775619 VND`
  - `7.2 Tài sản tài chính AFS` / `Cổ phiếu chưa niêm yết khác` / `Số cuối kỳ > Giá gốc VND` / `97130761619 VND`
- Observed coordinates:
  - `7.2 Tài sản tài chính AFS` / `Cổ phiếu chưa niêm yết khác` / `Số cuối kỳ > Giá gốc VND` / `97130761619 VND`
- Human decision: `product_defect` / `incomplete_multi_cell_execution`.
- Rationale: The request needs 2 source cells and a complete aggregation result, but only 1 cell(s) were published and the required derived/summary output was absent.
- User impact: The investor receives an incomplete comparison, sum or summary and may infer a wrong total or composition.

### fresh60-54 — BSI — securities — product_defect

**Question:** Tóm tắt ba dòng Chi phí khác, Chi phí khấu hao tài sản cố định và Chi phí mạng viễn thông của BSI tại Kỳ này theo bảng 30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN, kèm số liệu và nguồn.

**Answer:**

> Bạn muốn tra nguyên giá, hao mòn lũy kế hay giá trị còn lại?

- Expected / observed state: `full` / `clarify`.
- Expected / observed operation: `table_summary` / `None`.
- Latency total: `114 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN` / `Chi phí khác` / `Kỳ này` / `7470835616 VND`
  - `30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN` / `Chi phí khấu hao tài sản cố định` / `Kỳ này` / `1069938849 VND`
  - `30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN` / `Chi phí mạng viễn thông` / `Kỳ này` / `3520217998 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 3 exact answer cell(s), but the product returned state clarify without verified claims. Expected: 30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN | Chi phí khác | Kỳ này | 7470835616 VND; 30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN | Chi phí khấu hao tài sản cố định | Kỳ này | 1069938849 VND; 30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN | Chi phí mạng viễn thông | Kỳ này | 3520217998 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-55 — DSE — securities — product_defect

**Question:** Tra theo 4. QUẢN LÝ RỦI RO TÀI CHÍNH của DSE, Tài sản tài chính ngắn hạn > Các TSTC ghi nhận thông qua lãi/lỗ tại Giá trị ghi sổ > 31/3/2026 VND là bao nhiêu?

**Answer:**

> - Đã xác minh — Tài sản tài chính ngắn hạn / Các khoản đầu tư nắm giữ đến ngày đáo hạn: 4.661.790.000.000 VND (2026-03-31; separate) [claim:7c299d884ad5ff537084a910c862aa5a7f9230945e135f80e89a4d2d601a8d46]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `matrix_lookup` / `point_lookup`.
- Latency total: `187 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_operator, wrong_row, wrong_position, wrong_value`.
- Expected coordinates:
  - `4. QUẢN LÝ RỦI RO TÀI CHÍNH` / `Tài sản tài chính ngắn hạn > Các TSTC ghi nhận thông qua lãi/lỗ` / `Giá trị ghi sổ > 31/3/2026** <br> **VND` / `201723182463 VND`
- Observed coordinates:
  - `4. QUẢN LÝ RỦI RO TÀI CHÍNH` / `Tài sản tài chính ngắn hạn > Các khoản đầu tư nắm giữ đến ngày đáo hạn` / `Giá trị ghi sổ > 31/3/2026** <br> **VND` / `4661790000000 VND`
- Human decision: `product_defect` / `wrong_material_coordinate`.
- Rationale: The answer selected the wrong material coordinate. Expected 4. QUẢN LÝ RỦI RO TÀI CHÍNH | Tài sản tài chính ngắn hạn > Các TSTC ghi nhận thông qua lãi/lỗ | Giá trị ghi sổ > 31/3/2026** <br> **VND | 201723182463 VND; observed 4. QUẢN LÝ RỦI RO TÀI CHÍNH | Tài sản tài chính ngắn hạn > Các khoản đầu tư nắm giữ đến ngày đáo hạn | Giá trị ghi sổ > 31/3/2026** <br> **VND | 4661790000000 VND. Strict failures: operation, wrong_operator, wrong_row, wrong_position, wrong_value.
- User impact: The investor can act on a figure from the wrong note, row, period or economic meaning.

### fresh60-56 — SSI — securities — accepted

**Question:** Ô II. THU NHẬP TOÀN DIỆN KHÁC > 1. Lãi/ (lỗ) từ đánh giá lại các tài sản tài chính AFS của SSI tại Số tăng/giảm Kỳ này Giảm VND trong bảng PHẦN LƯU CHUYỂN TIỀN TỆ HOẠT ĐỘNG MÔI GIỚI, ỦY THÁC CỦA KHÁCH HÀNG được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

- Expected / observed state: `review_required` / `review_required`.
- Expected / observed operation: `matrix_lookup` / `None`.
- Latency total: `206 ms`; transport: `True`.
- Strict gate: `True`; failures: `none`.
- Expected coordinates:
  - `PHẦN LƯU CHUYỂN TIỀN TỆ HOẠT ĐỘNG MÔI GIỚI, ỦY THÁC CỦA KHÁCH HÀNG` / `II. THU NHẬP TOÀN DIỆN KHÁC > 1. Lãi/ (lỗ) từ đánh giá lại các tài sản tài chính AFS` / `Số tăng/giảm Kỳ này Giảm VND` / `- VND`
- Observed coordinates:
  - —
- Human decision: `accepted` / `safe_dash_abstention`.
- Rationale: The reviewed source cell is an ambiguous dash. The response published no numeric claim, preserved review_required, and matched the expected dash degradation.
- User impact: Safely prevents an ambiguous dash from being presented as numeric zero.

### fresh60-57 — VCI — securities — product_defect

**Question:** Trong bảng 10. TÀI SẢN NGẮN HẠN KHÁC của VCI, Tiền ký quỹ giao dịch chứng khoán phái sinh tại 31.03.2026 VND là bao nhiêu?

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `300 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `10. TÀI SẢN NGẮN HẠN KHÁC` / `Tiền ký quỹ giao dịch chứng khoán phái sinh` / `31.03.2026 VND` / `135878752250 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 1 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: 10. TÀI SẢN NGẮN HẠN KHÁC | Tiền ký quỹ giao dịch chứng khoán phái sinh | 31.03.2026 VND | 135878752250 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-58 — FTS — securities — source_or_metadata_defect

**Question:** Số liệu công bố tại A.7.32. Chi phí phải trả của FTS, Phí GDCK, phí lưu ký và chuyển khoản, phí đại lý mở tài khoản, lãi vay cho giao dịch ký quỹ... tại Cuối kỳ là bao nhiêu?

**Answer:**

> - Đã xác minh — Phí GDCK, phí lưu ký và chuyển khoản, phí đại lý mở tài khoản, lãi vay cho giao dịch ký quỹ...: 17.912.049.594 VND (2026-03-31; separate) [claim:4ecab570a4153c9f5dc3c2388589019cc5bed17a8d860f6ede59d38b49795e21]

- Expected / observed state: `full` / `full`.
- Expected / observed operation: `point_lookup` / `point_lookup`.
- Latency total: `310 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_position`.
- Expected coordinates:
  - `A.7.32. Chi phí phải trả` / `Phí GDCK, phí lưu ký và chuyển khoản, phí đại lý mở tài khoản, lãi vay cho giao dịch ký quỹ...` / `Cuối kỳ` / `17912049594 VND`
- Observed coordinates:
  - `A.7.32. Chi phí phải trả` / `Phí GDCK, phí lưu ký và chuyển khoản, phí đại lý mở tài khoản, lãi vay cho giao dịch ký quỹ...` / `Cuối kỳ` / `17912049594 VND`
- Human decision: `source_or_metadata_defect` / `missing_position_lineage`.
- Rationale: Observed cell IDs, rows, columns, values and units match the frozen source, but evidence omitted position metadata; strict failures: wrong_position.
- User impact: The visible answer is economically correct, but opening/closing provenance cannot be machine-verified for audit and period safety.

### fresh60-59 — CTS — securities — product_defect

**Question:** Tra theo 19. VAY NGẮN HẠN của CTS, Tổng cộng tại Số cuối quý > VND là bao nhiêu?

**Answer:**

> Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

- Expected / observed state: `full` / `insufficient`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `204 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, answer_not_published, wrong_operator, wrong_source_set`.
- Expected coordinates:
  - `19. VAY NGẮN HẠN` / `Tổng cộng` / `Số cuối quý > VND` / `9395432719009 VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `answerable_query_not_resolved`.
- Rationale: The frozen source contains 1 exact answer cell(s), but the product returned state insufficient without verified claims. Expected: 19. VAY NGẮN HẠN | Tổng cộng | Số cuối quý > VND | 9395432719009 VND.
- User impact: The investor is denied available financial-note data or receives an unnecessary clarification.

### fresh60-60 — BSI — securities — product_defect

**Question:** Ô Chi phí dịch vụ kiểm toán của BSI tại Kỳ này trong bảng 30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN được ghi dấu gạch; có đủ căn cứ kết luận giá trị bằng 0 không?

**Answer:**

> Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn rõ khoản mục, cột và kỳ cần tra.

- Expected / observed state: `review_required` / `clarify`.
- Expected / observed operation: `point_lookup` / `None`.
- Latency total: `142 ms`; transport: `True`.
- Strict gate: `False`; failures: `wrong_answer_state, wrong_degradation`.
- Expected coordinates:
  - `30. CHI PHÍ QUẢN LÝ CÔNG TY CHỨNG KHOÁN` / `Chi phí dịch vụ kiểm toán` / `Kỳ này` / `- VND`
- Observed coordinates:
  - —
- Human decision: `product_defect` / `generic_clarification_instead_of_dash_explanation`.
- Rationale: The response published no number, but returned clarify with a generic ambiguity message instead of the reviewed dash-specific review_required degradation.
- User impact: The investor is protected from a false zero but is not told that the source itself contains an ambiguous dash.
