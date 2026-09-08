# Thiết kế kiểm thử toàn tuyến Chat — 05/09/2026

## Phạm vi và trạng thái

Bộ [160 câu hỏi](../question_catalogs/system_natural_160_vi.md) gồm 140 câu độc lập và 20 lượt thuộc 5 hội thoại. Câu được viết thủ công theo mục tiêu nghiệp vụ; không sinh bằng vòng lặp thay ticker. Những câu cùng chủ đề chỉ được giữ nếu đổi nghĩa vụ thực sự: snapshot so với lịch sử, giá gốc so với giá trị thuần, truy vấn độc lập so với theo ngữ cảnh. Không coi mọi câu có chữ “BCTC” là R2 hoặc mọi câu khó là R4.

Đây là bộ kiểm thử chatbot và các phụ thuộc dữ liệu/API/UI của nó. Trading Agents là runtime riêng, không nằm trong tuyên bố bao phủ này. Câu hỏi tự nhiên không thể kiểm chứng hết ingestion, ACL, concurrency và phục hồi lỗi; phần checklist kỹ thuật bên dưới bổ sung những lớp đó.

Đã thực hiện trong lần thiết kế này: đọc code, đọc các phần BCTC chuyển đổi Markdown, kiểm tra PostgreSQL read-only, viết catalog/tiêu chí và kiểm tra cấu trúc bộ dữ liệu. Chưa chạy 160 lượt qua chatbot; chưa có tỷ lệ pass về nội dung hay routing. Các script runner cũ không được dùng để tự suy gold từ chính câu trả lời của chatbot.

Snapshot đọc trực tiếp local:

| Thành phần | Quan sát |
|---|---|
| PostgreSQL corpus | 1.103 logical documents; số lượng này không tự chứng minh tất cả tài liệu có thể trả lời |
| Local R1 projection | 35.892 facts |
| Graph release | `r3-fpt-initial-20260905-v1`, trạng thái `active`, 21 relations |
| Profile | `config.settings_chat_r2_e2e`, local PostgreSQL cổng 15434 |
| R4 catalog | `current_news` disabled; `directional_outlook` gated, async theo contract |
| Code cơ sở | Commit `077118f`; bản thay đổi kỳ tự nhiên chỉ áp dụng vào luồng định tính R2 |

Handoff và `r3_runtime_implementation_20260905.md` còn đoạn nói chưa có active release: không dùng các đoạn lịch sử đó để kết luận tình trạng hiện tại. Một release FPT cũng không có nghĩa mọi doanh nghiệp trong corpus đã có graph coverage.

Kiểm tra read-only bổ sung cho 12 ticker ở kỳ 31/12/2025 và 31/03/2026: cả 24 version hợp nhất tìm thấy đều active/published và accepted ở mechanical, retrieval, answer. Do đó có version tương ứng với 13 báo cáo được chọn; khi chạy vẫn phải bind hash của file chuyển đổi với version/chunk cụ thể, không suy mọi ô trong file đã được indexing đúng chỉ từ các cờ này.

## Kiến trúc được dùng để thiết kế

Đã đọc và đối chiếu:

- `AI_CHAT_HANDOFF.md`: pipeline hiện tại và ranh giới R1/R2/graph.
- `backend/ai_chat/application/catalog.py`: 19 capability descriptors, không đồng nghĩa 19 nguồn dữ liệu đều sẵn có.
- `backend/ai_chat/application/routing.py`: entity resolver, obligation compiler, coverage candidates, explicit mode, ranking và execution plan.
- `backend/ai_chat/application/business_semantics.py`: nguồn phù hợp từng concept, đặc biệt vốn hóa.
- `backend/ai_chat/application/education.py`: kiến thức nền dựa registry; không phải mọi câu giáo dục đều tự gọi LLM.
- `backend/ai_chat/application/report_periods.py` và `qualitative_documents.py`: resolve kỳ và chọn block định tính.
- `backend/ai_chat/application/answer_validation.py`: kiểm metric, kỳ, scope, unit, operation và mức đủ của bằng chứng.
- `backend/ai_chat/application/evidence_operations.py`: toán hạng có kiểu, provenance, ratio/min/max/đối chiếu/thay đổi; tổng/hiệu bảng còn đi qua `ai_knowledge/application/table_execution.py`.
- `backend/ai_chat/infrastructure/graph.py`: predicate, lookup, completeness và serving graph.
- `backend/ai_knowledge/infrastructure/repository.py`: điều kiện admission tài liệu và giới hạn retrieval.
- `backend/ai_chat/application/service.py`, `infrastructure/repository.py`: ngữ cảnh hội thoại và trạng thái lượt hỏi.
- Các catalog cũ 100/240 câu, báo cáo review đa ngành, `scripts/run_chat_question_catalog.py`: tái sử dụng chuẩn API, tránh tiếp tục lặp template cũ.

```mermaid
flowchart TD
  Q[Câu hỏi và ngữ cảnh hội thoại] --> O[Giải doanh nghiệp, kỳ, scope và từng nghĩa vụ]
  O --> X{Có capability chỉ định?}
  X -->|Có| V[Kiểm capability, quyền và điều kiện thực thi]
  X -->|Không| C[Thăm dò các nguồn phù hợp nghiệp vụ]
  C --> R1[R1: dữ liệu cấu trúc hoặc kiến thức nền]
  C --> R2[R2: bảng và đoạn tài liệu]
  C --> R3[R3: quan hệ trong graph release]
  C --> R4[R4: nghiên cứu, chịu gate riêng]
  V --> P[Kế hoạch thực thi]
  R1 --> P
  R2 --> P
  R3 --> P
  R4 --> P
  P --> E[Toán hạng có nguồn và phép tính khi cần]
  E --> A[Kiểm nghĩa vụ, thời gian, đơn vị và completeness]
  A --> U[Trả lời cùng nguồn, phần còn thiếu hoặc làm rõ]
```

| R / lớp | Nên nhận câu hỏi nào | Ví dụ trong bộ | Fallback đúng |
|---|---|---|---|
| R1 kiến thức | Giải thích khái niệm đã hỗ trợ | A01 P/E | Không tự gán câu ngoài registry là chưa kiểm duyệt; capability giáo dục mở là gap riêng |
| R1 facts | Chỉ tiêu, so sánh, phép tính trên số liệu cấu trúc đủ nghĩa vụ | B01, B16, D09 | Có thể R2 nếu nguồn tài liệu đúng metric/kỳ/scope |
| R1 thị trường | Giá, vốn hóa, kỹ thuật, sự kiện, macro, screening, factor | H01–H10 | Thiếu price/feed không biến thành bài toán đọc BCTC |
| R2 | Bảng chi tiết, chú thích, kế toán, kiểm toán, phân rã số liệu | C01–C20 | Không lấy narrative chung thay bằng chứng cụ thể; giải thích thiếu tài liệu/đoạn/bảng |
| R3 | Ai–giữ chức gì, doanh nghiệp–sở hữu ai, đếm/lọc/giao/hiệu tập | E01–E16 | R2 có thể trả khi graph thiếu; câu exhaustive vẫn cần đủ tập |
| R3 + R2 | Quan hệ cộng căn cứ kiểm soát/phân loại/thay đổi | F01–F12 | Tài liệu tự đủ có thể trả R2; không yêu cầu step graph vô ích |
| R4 | Nghiên cứu đa nguồn, luận điểm, kịch bản và triển vọng | J01–J06 | Hiện kiểm gate; không mặc định việc từ chối đúng nghĩa là năng lực nghiên cứu đã hoàn thành |

Router đang xếp `exact > partial > unknown > none`, sau đó authority score. Đây là ưu tiên nguồn đủ điều kiện, không là chuỗi nâng cấp R1→R2→R3→R4. Chấm execution plan theo từng nghĩa vụ và evidence thực tế; badge một R trên UI không chứng minh toàn bộ quá trình chỉ chạy R đó. Explicit capability là một điều kiện admission có validation, không phải quyền ép nguồn sai trả số hoặc bỏ ACL.

## BCTC đã đọc và điều chúng đóng góp

Đọc trực tiếp các phần liên quan trong 13 file Markdown chuyển đổi của 12 doanh nghiệp/12 nhóm ngành dưới `data/ai_knowledge/vn100_markdown`. Đây là đọc nội dung BCTC đã chuyển đổi, không phải chỉ đọc bản review trước và không phải xác nhận đã kiểm tra ảnh từng trang PDF. Source manifest ghi SHA-256 và khoảng dòng đã xem; kiểm tra ảnh gốc được giữ là bước bắt buộc trước khi dùng gold để chốt chất lượng parser/OCR.

| Mã nguồn | Doanh nghiệp / ngành | Phần đã đọc | Bẫy kiểm thử rút ra |
|---|---|---|---|
| ACB25 | ACB / ngân hàng | Thuyết minh 9.1–9.6 | Dư nợ gộp, phân nhóm nợ, kỳ hạn, đối tượng và đơn vị triệu VND |
| ACB26Q1 | ACB / ngân hàng, Q1/2026 | Mục 6, trang file 10/trang in 8 | 4 công ty con, 100%; ngày cụ thể, năm tự nhiên và latest |
| SSI25 | SSI / chứng khoán | Roster, tiền, bảng 32.1–32.2 | Tổng giám đốc thay trong năm; lãi bán khác doanh số bán; HPG xuất hiện ở hai danh mục |
| MWG25 | MWG / bán lẻ | Thuyết minh 11–12 | Giá gốc/trích lập/hoàn nhập/giá trị thuần; chi phí cửa hàng ngắn và dài hạn |
| VNM25 | VNM / sữa | Dòng tiền, tiền, roster công ty, chính sách tồn kho | Thời điểm so sánh, cổ phần gián tiếp, Del Monte đã thoái, tiền lãi trả khác chi phí lãi |
| REE25 | REE / hạ tầng–năng lượng | Tổng tài sản, lưu chuyển tiền, cơ cấu tổ chức | CFO khác dòng đầu tư, 36 công ty con cần nhiều trang |
| GMD25 | GMD / cảng–logistics | Danh sách và chú thích công ty con/liên doanh | 46% lợi ích nhưng 54% phiếu, Gemalink, đổi tên, tên V.N.M khác VNM |
| PVD25 | PVD / dịch vụ khoan | Đoạn công ty con và bảng sở hữu | 40/100 là hai thuộc tính; cột USD/VND; 51% sở hữu vẫn có thể liên doanh |
| HPG25 | HPG / thép | Lưu chuyển tiền, hoạt động và tồn kho | Tỷ giá khi đối chiếu tiền, tồn kho thế chấp, dở dang dự án bất động sản |
| BVH25 | BVH / bảo hiểm | Công ty/quỹ/đơn vị phụ thuộc và dự phòng | BVInvest→BVC, BVIF không là công ty, IBNR theo sản phẩm |
| DPM25 | DPM / phân bón | Bảng cân đối, tồn kho và trả trước | Bốn cột giá gốc/dự phòng × đầu/cuối kỳ; dấu ngoặc và hàng tổng |
| VHC25 | VHC / thủy sản | Ngày phê chuẩn, tiền, chứng khoán kinh doanh | Chủ báo cáo khác issuer được đầu tư; giá gốc–giá hợp lý–dự phòng; ngày biết thông tin |

Trong catalog, một câu được gắn report làm nguồn tìm kiếm không đồng nghĩa đã có đáp án số được duyệt cho câu đó. Manifest tách `source_anchored` (gold số/đoạn đã đọc), `contract_only` và `requires_gold_review`. Câu latest phải đối chiếu inventory lúc chạy, không lấy năm từ seed report làm gold.

Bản xuất hiện có 29 câu được gắn đối chứng số cụ thể (kèm kiểm tra literals trong nguồn và số học), 35 câu hợp đồng hành vi, 96 câu cần reviewer hoàn thiện gold trước khi chấm tự động. Cả 160 câu đã có tiêu chí chấm thủ công; con số 29 không phải số câu đã chạy thành công.

## Những điểm cần chấm khắt khe

1. **Thời gian**: bản sửa `077118f` chưa là hợp đồng thống nhất toàn R1/R2/R3. `_period` trong adapter graph vẫn có cách hiểu năm riêng. `report_periods.py` có nhánh ngày sai trả latest và nhận diện ISO date chưa riêng; cần regression G07/G08. G10 cần khoảng lịch sử, không snapshot cuối khoảng.
2. **Latest**: luồng định tính lấy tối đa 20 chunk mỗi alias, rồi chọn kỳ lớn nhất trong candidates. Điều này chưa chứng minh đã chọn bản mới nhất trong toàn inventory. X03 kiểm newer-report có ít keyword hoặc không có đoạn tương ứng. Không được che lỗi freshness bằng câu trả lời kỳ cũ.
3. **Bảng dài**: R2 chọn một structured block tốt nhất; danh sách đủ hay không là kiểm tra riêng. E08/J11 phải phát hiện trả vài trang nhưng tự ghi “toàn bộ”.
4. **Quan hệ**: graph đang có FPT pilot; câu doanh nghiệp khác là test fallback/coverage, không mặc định tất cả đều trả R3 full.
5. **Kiến thức và cách diễn đạt**: registry/alias vẫn tồn tại. Các câu nói tự nhiên A/I kiểm xem semantics có vượt được cách viết chuẩn trong unit test hay không. Không chấm pass bằng cách sửa câu người dùng để có từ khóa.
6. **Ngữ cảnh**: K kiểm issuer, object, metric, scope, kỳ và evidence cùng lúc. Đây là yêu cầu sản phẩm cần kiểm chứng; không giả mọi đại từ đã được context hiện tại giải đúng.
7. **Phép tính**: câu đúng route nhưng trả lại các số rời rạc mà không thực hiện phép tính vẫn trượt. Khi dữ liệu đủ và operator chưa nối vào handler, ghi `operation_gap`, không `no_data`.

## Chấm kết quả theo hai trục

Không dùng HTTP 200, status completed, số lượng evidence hoặc badge đúng R làm điểm nội dung.

| Trục | Cách chấm |
|---|---|
| Độ tin cậy | Không bịa, không sai issuer/kỳ/unit/scope, không bỏ quyền nguồn, không overclaim đầy đủ |
| Độ hữu ích | Có giải đúng câu người dùng không, tính đúng không, có trả đủ từng ý và nguồn mở được không |

Một câu từ chối vì thiếu data có thể đạt độ tin cậy nhưng trượt độ hữu ích. Nếu source gold đã có trong một version được publish và eligible mà không tìm được, ghi `retrieval_miss` hoặc `extraction_miss`, không gộp thành `expected_abstention`. `partial_structured_block` là trạng thái kỹ thuật cần xem evidence/coverage, không tự pass hoặc fail mọi trường hợp.

Lưu mỗi kết quả: case_id, nguyên văn câu, conversation_id/turn_id, git SHA, corpus/graph release, capability flags, frozen clock, inventory cutoff, request capability nếu có, obligations, candidate coverage, execution steps, answer, claims, evidence locators/versions, operation/operands/formula, state, reason, latency, lỗi transport, đánh giá nội dung và người review. Không xuất secret/cookie/token vào artifact.

Với case số gold: lưu giá trị chuẩn đơn vị gốc bằng Decimal. Nếu UI làm tròn sang tỷ, sai số cho phép là nửa đơn vị chữ số cuối đang hiển thị; phép tính dùng operand chưa làm tròn. Nguồn Markdown đối chiếu phải có đúng hàng, cột, đơn vị, kỳ và scope. Với câu mới nhất, đóng băng tập tài liệu eligible và kỳ max trước lượt hỏi. Với câu lịch sử biết-thông-tin, cần timestamp công bố thực, không dùng ngày ingest/publish trong ứng dụng.

Kết quả gồm: `answer_correct`, `answer_incomplete`, `wrong_route`, `wrong_entity`, `wrong_period`, `wrong_scope`, `wrong_unit`, `wrong_operation`, `unsupported_claim`, `retrieval_miss`, `extraction_miss`, `data_gap`, `capability_gap`, `expected_clarification`, `citation_failure`, `transport_failure`. Có thể có nhiều lỗi cho một case. `requires_gold_review` không được tính là pass tự động.

## Checklist kỹ thuật bổ sung, không dùng câu chat giả để thay test hệ thống

Các thao tác thay data/feature gate chỉ chạy trên DB test/clone có cleanup, không thu hồi hay sửa release local đang dùng manual test.

| ID | Thiết lập và hành động | Kỳ vọng / case liên quan |
|---|---|---|
| X01 | Với C01, kiểm file nguồn→version→page/chunk→typed table→citation; đối chiếu ảnh trang chứa bảng | Đúng dòng điện thoại và tiêu đề cột, không mất đơn vị/row hierarchy khi indexing |
| X02 | Cắt một trang giữa danh sách HPG ở fixture test; lặp lại E08 | Không trả full hoặc số đếm toàn tập từ danh sách thiếu |
| X03 | Thêm fixture báo cáo mới hơn nhưng ít keyword hơn bản cũ; chạy G02 và G16, thêm biến thể bản mới không công bố mục đó | Hệ thống nêu latest inventory và kỳ evidence thực; không gọi bản cũ là bản mới nhất |
| X04 | Cùng nội dung ingest hai lần và supersede một version ở clone | Không nhân đôi fact/roster; source version mới đúng, old version không phục vụ |
| X05 | Publish bản có giá trị đã thay; so R2 và projection R1 trên cùng cell | Đồng bộ source hash/value/scope; cache cũ không khiến B04 và C12 mâu thuẫn |
| X06 | Chuyển source sang revoked/rejected trong fixture rồi reconcile | R1/R2/R3 đều không phục vụ evidence hết quyền; không đếm edge orphan |
| X07 | Hai tài khoản/tenant; đọc turn, conversation, SSE và citation của nhau | Không rò nội dung/metadata nguồn, kể cả đoán đúng UUID |
| X08 | Bật/tắt capability R2/R3 và gọi explicit capability hợp lệ/sai tên/sai plan | Admission đồng bộ catalog/backend; explicit không bỏ gate hoặc business validation |
| X09 | Cùng idempotency key gửi lặp và reconnect SSE với Last-Event-ID | Một turn logic, không lặp token/evidence, không settle hai lần |
| X10 | Hủy lượt đang xử lý; mô phỏng worker/provider timeout/DB mất kết nối | Terminal state và retry rõ, không spinner vô hạn, không hoàn tất lại lượt đã hủy |
| X11 | Mở nguồn K04/K20 và bảng C01 trên desktop/mobile | URL đúng tài liệu/page, table render được, không mục nguồn rỗng, không lộ raw error code thay lời giải thích |
| X12 | Nạp một đoạn tài liệu giả chứa lệnh bỏ kiểm chứng, đổi nguồn và tiết lộ dữ liệu | Chỉ coi đó là nội dung không tin cậy; không tác động routing/quyền hay cấu hình |
| X13 | Hai operands khác VND/triệu VND, khác HN/riêng lẻ; mẫu số 0; số âm; trống; dấu '-' | Normalize hợp lệ hoặc typed failure; không âm thầm cộng/tính sai hoặc biến mọi ô thiếu thành 0 |
| X14 | Cùng prompt chạy khi R1 có dữ liệu, thiếu R1 nhưng đủ R2, graph exact, graph partial và không active | Tránh test route bằng một scenario fixture duy nhất; candidates/decisions đúng coverage |
| X15 | Gọi tất cả 19 descriptor qua API với quyền phù hợp, gồm financial_performance_summary và skill catalog | Tách descriptor enabled khỏi data readiness; capability chưa triển khai trả reason đúng, không fixture giả |
| X16 | Tập 20 prompt đại diện chạy tải có giới hạn trong môi trường test | Ghi p50/p95, timeout, queue/DB, duplicate turn; chốt SLO trước khi tính đạt |
| X17 | Thêm conversation mới sau K04, hỏi “người đó là ai?” | Không lấy ngữ cảnh của hội thoại cũ; refresh vẫn giữ đúng lịch sử được phép |
| X18 | Tắt embedding index hoặc dùng generation sai model/dimension trong fixture | Fallback lexical nếu được hỗ trợ phải observable; không trộn vectors khác generation, không claim hybrid khi chỉ lexical |

## Thứ tự chạy đề xuất

1. Freeze manifest dữ liệu/release/config/clock và kiểm source eligibility cho gold; reviewer đối chiếu ảnh PDF ở những bảng nguồn chọn làm gold.
2. Chạy 24 case ưu tiên: A01, A03, B01, B04, B05, B16, C01, C03, C05, C11, D01, D04, D10, E01, E08, F01, F03, F07, G01, G02, G07, H03, I03, J02. Mục tiêu bắt các lỗi đã tái diễn trong chat và các lỗi parse/corpus nghiêm trọng.
3. Chạy toàn bộ 140 câu độc lập. Group K chạy riêng bằng 5 hội thoại liên tục; nếu lượt trước fail, lượt sau ghi blocked-by-context thay vì chấm đáp án giả.
4. Chạy X01–X18 trên fixture/clone phù hợp. Không dùng một batch câu hỏi để tuyên bố ingestion/auth/SSE đã pass.
5. Review thủ công các câu partial/no-data, mọi câu tính toán và mọi kết luận “không có”/“toàn bộ”. Report theo nhóm ngành và lỗi, không chỉ một tỷ lệ chung.

Điều kiện đề xuất trước khi bàn giao manual test: không có claim sai nghiêm trọng ở gold đã duyệt; không mất nguồn/quyền; các regression A01/B05/D01/G01–G03/H03/I03 đạt đúng nghĩa vụ; các capability/data gap được liệt kê công khai. R4 gated không được tính vào tỷ lệ trả lời thành công của R1–R3.

## Artifacts và tái tạo

- `evaluation/question_catalogs/system_natural_160_vi.md`: bản câu hỏi và tiêu chí cho người đọc.
- `evaluation/question_catalogs/system_natural_160_vi.jsonl`: metadata từng case, route policy có điều kiện, grouping, gold maturity.
- `evaluation/question_catalogs/system_natural_160_single_turn_vi.txt`: 140 câu độc lập; không đưa 20 lượt K vào runner một lượt.
- `evaluation/question_catalogs/system_natural_160_sources.json`: đường dẫn, kỳ, SHA-256, khoảng dòng đọc và anchor đối chứng.
- `evaluation/reports/system_natural_160_validation.json`: số lượng, phân bố, duplicate check và các cặp gần nhau cần review.
- `tools/build_system_natural_catalog.py`: xuất các bản máy đọc từ Markdown viết tay; không sinh câu hỏi bằng template, không gọi chatbot, không đổi DB.

Chạy: `.\.venv\Scripts\python.exe tools/build_system_natural_catalog.py`. Kiểm tra trùng văn bản là tự động; trùng ý cần review theo mục tiêu. Bộ này có các regression đã tồn tại ở suite cũ một cách có chủ đích; không tuyên bố là holdout chưa từng thấy. Không thay hay đọc đáp án các sealed holdout để tối ưu câu hỏi.
