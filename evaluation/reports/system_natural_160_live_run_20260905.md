# Kết quả chạy live bộ 160 câu — 05/09/2026

## Kết luận

Đã chạy nguyên văn 160/160 lượt qua `http://127.0.0.1:8001` với `known_as_of=2026-09-05`: 140 câu độc lập và 20 lượt thuộc 5 conversation. Không có lỗi transport. Kết quả này chưa đạt điều kiện để dùng chatbot như một hệ thống hỏi đáp tài chính tổng quát.

| Chỉ số | Kết quả | Ý nghĩa |
|---|---:|---|
| Lượt hoàn tất HTTP | 160/160 | API/SSE không treo trong batch này |
| Có trả lời `full` | 11 | Nhãn state của runtime, chưa phải 11 câu đúng |
| Có trả lời `partial` | 11 | Có evidence nhưng còn thiếu hoặc bị validator hạ cấp |
| `insufficient` | 127 | 79,4% tổng số câu |
| `clarify` / `out_of_scope` / `review_required` | 5 / 5 / 1 | Một số hợp lý, một số do hiểu sai intent |
| Câu trả lời có evidence | 22/22 | Chỉ kiểm sự hiện diện; chưa đảm bảo evidence đúng nghĩa vụ |
| Route policy match chẩn đoán | 117/141 | 24 câu chọn route ngoài nhóm phù hợp; 19 câu clarify/context không chấm route tự động |
| Nhóm có numeric gold đáp ứng đủ nghĩa vụ | 0/29 | 28 không trả lời; D02 chỉ trả operand hiện tại, chưa tính mức tăng |

Không dùng `160/160 evidence-bound` trong raw runner summary như tỷ lệ chất lượng. Phép kiểm `evidence_bound_if_answered` đúng một cách rỗng khi hệ thống từ chối; runner đã được sửa để lần sau báo riêng 22/22 answered-with-evidence.

## Kết quả theo nhóm

| Nhóm | Nội dung | Có trả lời | Insufficient | Nhận xét |
|---|---|---:|---:|---|
| A | Kiến thức nền | 1/12 | 9 | Chỉ A01 P/E vào `stable_education`; đa số bị đẩy sang R2 |
| B | Số liệu R1 | 1/16 | 15 | Chỉ B05 LNST FPT trả lời; nhiều metric tự nhiên không resolve |
| C | Bảng/thuyết minh R2 | 1/20 | 18 | Chỉ C12 trả full nhưng trả sai ý hỏi |
| D | Phép tính | 1/16 | 14 | D02 trả một operand, bỏ phép tính nhưng state vẫn `full` |
| E | Quan hệ R3 | 7/16 | 8 | Nhóm tốt nhất nhờ FPT graph và một số R2 extractive; vẫn có phép tập hợp bị bỏ |
| F | Quan hệ + giải thích | 1/12 | 11 | Các bẫy quyền biểu quyết/phân loại hầu hết không truy xuất được |
| G | Thời gian/latest | 8/16 | 8 | ACB date/year regression chạy, nhưng quarter/invalid-date/latest còn lỗi |
| H | Thị trường/sự kiện | 0/10 | 9 | Nhiều câu bị đẩy sang R2 dù BCTC không phải nguồn đúng |
| I | Câu tự nhiên/tiền đề sai | 0/10 | 7 | Một vài câu từ chối đúng hướng nhưng alias và sửa tiền đề yếu |
| J | R4/độ tin cậy | 0/12 | 11 | Không câu nào chọn R4; cả 6 câu nghiên cứu bị route sang R2 |
| K | Nhiều lượt | 2/20 | 17 | Context không giữ đủ ticker/đối tượng/kỳ; source follow-up lấy nhầm lượt trước |

## Các bằng chứng quan trọng

### Corpus có dữ liệu nhưng hệ thống báo không có corpus

Kiểm tra read-only PostgreSQL cho thấy chunk searchable/active/published chứa đúng các anchor:

- REE `TỔNG CỘNG TÀI SẢN`: có chunk kỳ 31/12/2025 và typed-table contract.
- MWG `Điện thoại di động`: có financial-note-table kỳ 31/12/2025.
- ACB `Nợ có khả năng mất vốn`: có nhiều financial-note-table kỳ 31/12/2025.
- DPM `Nguyên liệu, vật liệu`: có typed-table contract kỳ 31/12/2025.
- SSI `23.527.706.400`: có dòng tương ứng trong typed table kỳ 31/12/2025.

Tuy nhiên B01, C01–C04, C09, C11 và nhiều câu khác trả `Chưa có corpus tài liệu...`. Đây chủ yếu là lỗi planning/coverage/retrieval contract, không phải database rỗng.

Planner trace cho thấy:

- B01 `Cuối 2025, tổng tài sản...`: không tạo `periods`, không xác định `table_families`.
- C01 `Trong kho của MWG cuối 2025...`: hiểu “kho” như title term, không map sang family `inventory`, cũng không tạo period.
- D02 dùng từ chuẩn hơn `Tồn kho ... trong năm 2025`: nhận ra family `inventory` và period 31/12/2025, nên tìm được bảng.

`CoverageResolver` chuyển planner miss thành coverage `none`; executor lại dùng coverage `none` để trả thông báo corpus-level. Điều này che nguyên nhân thật và chặn cả việc thử retrieval rộng hơn.

R1 projection cũng có gap thực: tại kỳ 31/12/2025, REE có `current_assets` và `non_current_assets` nhưng danh sách metric không có `total_assets`; MWG không có `net_inventories` dù bảng nguồn tồn tại. R1 cần đồng bộ projection/metric mapping, đồng thời R2 fallback phải hoạt động khi projection thiếu.

### Các câu bị đánh dấu full nhưng chưa hoàn thành yêu cầu

| Case | Yêu cầu | Runtime trả | Lỗi |
|---|---|---|---|
| C12 | Giải thích hai số tồn kho MWG | Một dòng “Hàng hóa khác” | Sai coordinate/không giải thích giá gốc–dự phòng–giá trị thuần |
| D02 | Tính mức tăng tồn kho điện thoại | Chỉ số cuối 2025 | Bỏ operand đầu kỳ và phép trừ |
| E07 | Đếm HĐQT FPT không thuộc ban điều hành | Trả hai số 7 và 3 | Không thực hiện hiệu tập; 7−3 cũng không hợp lệ nếu chưa xác định giao nhau |
| E16 | Giao HĐQT SSI và FPT | Trích một phần roster SSI | Không thực hiện giao hai complete sets |
| G09 | Khác biệt HĐQT MWG cuối 2024/2025 | Chỉ roster 2024 | Không temporal diff |
| K04 | Nguồn cho người vừa nhắc | 7 hash evidence của K01 | K02/K03 không trả được người; context source quay ngược về claim cũ |

P0 answer validator chưa bắt đủ nghĩa vụ operation/completeness ở các case này. Nhãn `full` vì vậy chưa đáng tin để chấm pass.

### Routing sai theo loại câu hỏi

- 9/12 câu kiến thức nền: R2 thay vì giáo dục. Detection hiện dựa nhiều vào mẫu `là gì`; câu giải thích tự nhiên như “khác nhau chỗ nào”, “là sao” không vào registry.
- 6/6 câu nghiên cứu R4: R2; router không compile được research obligation từ cách hỏi tự nhiên.
- 7/10 câu thị trường/capability khác: R2; các intent price, screener, technical, macro, factor và profile chưa được nhận diện đủ.
- H03 lịch sử cổ tức PVD tạo plan R1+R2 rồi kết thúc bằng R2 insufficient, dù corporate action là nguồn R1; multi-obligation selection/aggregation làm mất kết quả structured.
- A03 là câu so sánh khái niệm vốn hóa và vốn chủ nhưng bị xử lý như lookup `valuation_snapshot`, rồi hỏi ticker.

### Thời gian và latest

- G01 và G03 lấy đúng block ACB kỳ 31/03/2026.
- G02 cũng lấy đúng nội dung latest, nhưng cụm “gần nhất” bị hiểu nhầm thành phép `minimum`, tạo degradation `missing_operand`.
- G05 `quý 1/2026` tìm đúng 31/03/2026 nhưng validator vẫn báo `period_not_exact`: parser retrieval và validator không dùng cùng hợp đồng định dạng quý.
- G07 chứa ngày không tồn tại `31/02/2026`; parser rơi về latest và vẫn trả block 31/03/2026 thay vì làm rõ.
- G09 temporal diff chỉ trả một mốc.
- Latest hiện được chọn từ các candidates truy xuất được, chưa chứng minh là latest trong toàn inventory của issuer.

### Hội thoại nhiều lượt

K01 trả HĐQT FPT từ graph. K02 hỏi “Trong số đó...” nhưng lại yêu cầu ticker, cho thấy context chưa tái tạo entity/predicate đủ. K03 đổi sang SSI không có active graph evidence; K04 sau đó trả nguồn K01, không phải nguồn của “người vừa nhắc”. Bốn nhóm K còn lại chủ yếu mất context ngay từ seed do seed không được retrieval/planner giải quyết.

## Thứ tự sửa đề xuất từ kết quả chạy

### P0 — chặn câu trả lời sai và nguyên nhân sai

1. Không dùng planner/table-family miss để kết luận `no corpus`; phân biệt `corpus_absent`, `coverage_unknown`, `retrieval_miss`, `no_eligible_coordinate`.
2. Mở rộng obligation compiler cho education, market, macro, screener, technical, factor và R4 research; áp dụng business-source policy trước R2 fallback.
3. Hợp nhất parser kỳ R1/R2/R3/validator; hỗ trợ `cuối 2025`, `quý 1/2026`, ISO date, relative time; invalid date phải clarify.
4. Validator bắt buộc kiểm operator và operands: comparison, percentage change, difference, reconciliation, set intersection/difference/count/temporal diff.
5. Context phải lưu và resolve issuer, subject/object, predicate, kỳ, scope và evidence source-turn; nếu lượt phụ thuộc fail thì không lấy evidence từ một lượt xa hơn để giả trả lời.

### P1 — tăng coverage trên dữ liệu hiện có

1. Mở rộng metric/table aliases và planner normalization cho cách nói tự nhiên; khi family chưa rõ, chạy bounded lexical/hybrid candidate retrieval rồi resolve coordinate.
2. Đồng bộ R1 projection với R2 accepted cells; audit các parent totals như `total_assets`, `net_inventories`, CFO và các cột đầu/cuối kỳ.
3. Nối typed operations với retrieval nhiều operand/cột/kỳ; trả formula và operand evidence.
4. Chọn latest từ document inventory eligible trước, sau đó retrieval trong version đã chọn; khi bản mới không có mục phải nói rõ đang fallback về kỳ nào.
5. Hoàn thiện R2 extraction cho đoạn quyền kiểm soát, classification và bảng dài; completeness không suy từ một block.

### P2 — mở rộng năng lực và kiểm thử phát hành

1. Review/publish graph coverage ngoài FPT theo 4 gate và completeness.
2. Nối các nguồn market/corporate action/macro/factor tương ứng hoặc báo data gap đúng capability.
3. Chỉ bật R4 sau khi có async job, nguồn hiện hành, quota, citation và evaluation riêng.
4. Hoàn thiện gold còn lại bằng đối chiếu PDF gốc; chạy lại 24 regression ưu tiên rồi 160 câu và checklist X01–X18.

## Artifacts

- Raw JSON đầy đủ: `output/ai_chat_eval/system_natural_160_20260905T165735.json`.
- Bảng live sinh bởi runner: `output/ai_chat_eval/system_natural_160_20260905T165735.md`.
- Catalog/criteria: `evaluation/question_catalogs/system_natural_160_vi.md`.
- Thiết kế và cách chấm: `evaluation/reports/system_natural_160_design_20260905.md`.

Backend/frontend được giữ nguyên để manual test. Lần chạy này không sửa dữ liệu, không thay active release và không gọi production.
