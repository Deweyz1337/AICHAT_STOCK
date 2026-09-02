# Kết quả kiểm thử R1/R2 trên 204 câu hỏi tài chính

Ngày chạy: 2026-08-31
Môi trường: local development (`http://127.0.0.1:8001`), không dùng VPS/production
Nguồn dữ liệu: PostgreSQL local, R1 projection từ các ô số đã publish của R2

## Phạm vi

- Bộ gốc của người dùng: 104 câu (100 câu đánh số và 4 biến thể).
- Bộ mở rộng: 100 câu mới tại `evaluation/question_catalogs/finance_questions_additional_100_vi.txt`.
- Các câu mới trải rộng trên bảng cân đối kế toán, kết quả kinh doanh, lưu chuyển tiền tệ, chỉ số dẫn xuất, quản trị, định giá, rủi ro và hội thoại truy nguồn.
- Với câu 96–100, runner tạo một lượt hỏi có dữ liệu trước đó trong cùng conversation, rồi mới kiểm thử câu follow-up. Việc này tránh kết luận sai do seed ngẫu nhiên không có dữ liệu.

## Kết quả tự động

| Chỉ tiêu | Bộ gốc | 100 câu mới | Tổng |
|---|---:|---:|---:|
| Hoàn tất transport | 104/104 | 100/100 | 204/204 |
| Không có lỗi 500/timeout | 104/104 | 100/100 | 204/204 |
| Ràng buộc evidence nếu có claim | 104/104 | 100/100 | 204/204 |
| Clarification chung chung do thiếu ticker/metric | 0 | 0 | 0 |
| `full` | 17 | 15 | 32 |
| `conditional` | 0 | 1 | 1 |
| `partial` | 1 | 7 | 8 |
| `insufficient` | 61 | 56 | 117 |
| `clarify` | 12 | 9 | 21 |
| `review_required` | 5 | 4 | 9 |
| `out_of_scope` | 8 | 8 | 16 |

### Phân bố route

| Route | Bộ gốc | 100 câu mới | Tổng |
|---|---:|---:|---:|
| R1 | 17 | 11 | 28 |
| R2 | 73 | 69 | 142 |
| R1 + R2 | 14 | 20 | 34 |

176/204 câu (86,3%) đã gọi R2 trực tiếp hoặc kết hợp. Điều này cho thấy fallback hoạt động, nhưng R2 đang gánh phần lớn lưu lượng và chưa có đủ kiểm soát nghĩa để bảo đảm đoạn/cell được lấy ra thực sự trả lời đúng obligation.

## Kiểm tra nghiệp vụ trên các kết quả được tự gắn nhãn `full`/`conditional`

Nhãn `full` hiện chỉ chứng minh pipeline tìm được evidence và tạo claim; nó chưa chứng minh claim trả lời đúng câu hỏi. Tôi đã đọc thủ công toàn bộ 33 kết quả `full`/`conditional`. Chỉ khoảng 8/33 kết quả có thể xem là đáp ứng trực tiếp obligation ở mức kiểm tra bề mặt. Con số này chưa phải kiểm toán lại số liệu với PDF gốc.

Các lỗi nghiêm trọng tiêu biểu:

| Case | Câu hỏi | Kết quả được chọn | Lỗi |
|---|---|---|---|
| Gốc #19 | Vốn góp có thay đổi trong năm không? | Một số dư cuối kỳ | Thiếu so sánh đầu kỳ/cuối kỳ |
| Gốc #27 | Chi phí tài chính | Chi phí tài chính khác | Lấy thành phần thay cho tổng |
| Gốc #29 | Chi phí bán hàng | Chi phí nhân viên | Sai chỉ tiêu |
| Gốc #45 | Tiền thu từ thanh lý TSCĐ | Hao mòn lũy kế của tài sản thanh lý | Sai khái niệm và sai dấu nghĩa vụ |
| Gốc #63 | Mảng đóng góp doanh thu lớn nhất | Tổng doanh thu hoạt động | Không lấy dữ liệu theo phân khúc và không xếp hạng |
| Gốc V3 | Tổng vay ngắn và dài hạn | Chỉ vay ngắn hạn | Thiếu toán hạng nhưng vẫn `full` |
| Mới #15 | Nợ phải trả gồm ngắn và dài hạn | Chỉ nợ ngắn hạn | Thiếu toán hạng |
| Mới #24 | Doanh thu trong nước và xuất khẩu | Doanh thu khác | Sai chiều phân loại |
| Mới #31 | Lợi nhuận hoạt động kinh doanh | Cam kết thuê “từ 1 năm trở xuống” | Sai bảng/chủ đề |
| Mới #45 | Tiền mua TSCĐ và tiền thanh lý | Số dư tài sản cố định | Sai loại số liệu; stock thay cho cash flow |
| Mới #54 | Nợ vay/vốn chủ sở hữu | “Các cổ đông khác” | Không lấy đủ toán hạng và không tính tỷ lệ |
| Mới #58 | Số ngày tồn kho | Hàng mua đi đường | Không lấy tồn kho bình quân, giá vốn và không tính |
| Mới #78 | P/E và P/B cuối 2025 | Hao mòn lũy kế | Sai hoàn toàn chỉ tiêu |
| Mới #81 | Cổ phiếu bình quân dùng tính EPS | Mệnh giá 10.000 VND | Sai cột và sai đơn vị |
| Mới #95 | Ý kiến kiểm toán và KAM | Chỉ ý kiến kiểm toán | Thiếu phần KAM nhưng vẫn `full` |

Một số câu trả lời tốt ở mức obligation gồm EPS MWG, tiền vay nhận được của VNM, Chủ tịch HĐQT MWG, Tổng giám đốc ANV và một số chỉ tiêu đơn lẻ khớp trực tiếp. Giá trị số vẫn cần bộ expected-answer/ground-truth để xác nhận độc lập.

## Kiểm thử follow-up và memory ngắn hạn

10 câu follow-up được chạy sau một câu hỏi seed có evidence của FPT trong cùng conversation:

- 6/10 lượt giữ hoặc trả lại được evidence của câu trước.
- Hỏi trang/tài liệu và hỏi phạm vi hợp nhất có thể trả lời được.
- Hỏi đầu kỳ/cuối kỳ, trạng thái kiểm toán hoặc yêu cầu thu hồi claim thường trả `insufficient` dù evidence trước đó tồn tại.
- Hai câu hỏi về ưu tiên nhiều nguồn bị hiểu thành “liệt kê evidence trước”, không giải thích quy tắc chọn nguồn.
- Một câu yêu cầu “không được ước đoán” cũng bị hiểu nhầm là yêu cầu liệt kê evidence.

Kết luận: conversation context đã truyền được evidence ID, nhưng bộ phân loại follow-up đang gom quá rộng các intent `provenance`, `source arbitration`, `audit status`, `claim correction` vào cùng một handler.

## Đánh giá kiến trúc hiện tại

Phần ổn:

- Routing R1/R2 chạy ổn định, không còn phụ thuộc từ khóa `BCTC` để mới gọi R2.
- Fail-closed hoạt động ở phần lớn câu không đủ dữ liệu; hệ thống không tự bịa con số trong 117 trường hợp `insufficient`.
- Mọi claim có câu trả lời đều giữ lineage tới evidence.
- R1 và R2 đã dùng chung nguồn local đã publish, giảm nguy cơ hai route trả hai phiên bản dữ liệu độc lập.

Phần chưa ổn:

- Router nhận ra miền dữ liệu nhưng chưa biên dịch đầy đủ thao tác cần làm: tổng, hiệu, so sánh, xếp hạng, tỷ trọng, thay đổi, đầu/cuối kỳ và nhiều toán hạng.
- R1 metric resolver chấp nhận metric gần đúng quá sớm và có thể đánh dấu `full` khi chỉ có một phần dữ liệu.
- R2 retrieval ưu tiên lexical/semantic similarity nhưng thiếu kiểm tra subject, table family, row/column role và đơn vị sau retrieval.
- Answer-state validator chỉ kiểm tra “có evidence”, chưa kiểm tra cardinality, completeness và entailment giữa câu hỏi với claim.
- Metadata về kỳ, phạm vi, kiểm toán/soát xét và loại tài liệu chưa đủ chuẩn hóa để trả lời follow-up chắc chắn.

## Thứ tự sửa đề xuất

### P0 — Chặn false `full`

1. Biên dịch query thành obligation có cấu trúc: entity, metric, period, scope, operation, required operands, grouping và requested metadata.
2. Thêm claim validator sau R1/R2: đủ toán hạng, đúng kỳ, đúng scope, đúng đơn vị, đúng stock/flow, đúng tổng/thành phần.
3. Nếu không đạt thì hạ `full` thành `partial`, `clarify` hoặc `insufficient`; không được lấy cell gần giống để lấp chỗ trống.
4. Với phép tính, chỉ tính khi từng toán hạng có evidence độc lập và cùng scope/kỳ.

### P1 — Nâng chất lượng retrieval

1. Index thêm metadata bảng/dòng/cột, statement type, note number và semantic metric ID.
2. Hybrid retrieval theo hai tầng: lọc metadata trước, BM25/vector/reranker sau.
3. Thêm negative constraints: `total != component`, `cash flow != balance`, `share count != par value`, `market metric != accounting value`.
4. Với câu định tính/quản trị, dùng section-aware retrieval và kiểm tra đủ danh sách/chức danh.

### P2 — Chuẩn hóa hội thoại và đánh giá

1. Tách intent follow-up thành provenance lookup, period/scope lookup, audit-status lookup, source arbitration và claim retraction.
2. Lưu obligation + evidence ledger + answer state trong conversation context, không chỉ ticker/evidence ID.
3. Xây expected-answer set cho một nhóm doanh nghiệp đa dạng và chấm theo metric/period/scope/operation, không chấm chỉ bằng HTTP/evidence.
4. Duy trì bộ 204 câu này làm regression suite; bổ sung expected route và forbidden evidence cho các case false-positive ở trên.

## Artifact

- Raw bộ gốc: `output/ai_chat_eval/finance_catalog_20260831T153151.json`
- Báo cáo tự động bộ gốc: `output/ai_chat_eval/finance_catalog_20260831T153151.md`
- Raw 100 câu mới: `output/ai_chat_eval/finance_catalog_20260831T153240.json`
- Báo cáo tự động 100 câu mới: `output/ai_chat_eval/finance_catalog_20260831T153240.md`
- Catalog 100 câu mới: `evaluation/question_catalogs/finance_questions_additional_100_vi.txt`

## Kết quả sau khi cài P0 (2026-09-01)

P0 được cài tại service boundary chung cho R1 và R2. Validator biên dịch câu
hỏi thành metric, operation, kỳ, scope, đơn vị và các thành phần bắt buộc; nó
chỉ có quyền giữ nguyên hoặc hạ answer state, không được nâng trạng thái.

| Chỉ tiêu | Trước P0 | Sau P0 |
|---|---:|---:|
| Tổng số câu | 204 | 204 |
| Hoàn tất transport | 204 | 204 |
| `full` + `conditional` | 33 | 6 |
| `partial` | 8 | 16 |
| `insufficient` | 117 | 135 |

Sáu kết quả còn `full` đều là lookup trực tiếp có subject phù hợp ở mức review
nghiệp vụ bề mặt: phải thu khách hàng MWG, tổng nợ SAB, phải trả người bán HPG,
tiền vay nhận được VNM, Chủ tịch HĐQT MWG và Tổng giám đốc ANV. Giá trị số chưa
được đối chiếu độc lập lại với PDF gốc trong lượt test này.

Các false `full` đã biết đều bị chặn:

- thành phần thay cho tổng, sai bảng hoặc sai metric -> `insufficient`;
- kỳ tương lai so với kỳ được hỏi -> `insufficient`;
- thiếu toán hạng, thiếu phép so sánh/xếp hạng hoặc thiếu một phần câu hỏi ->
  `partial`;
- số lượng cổ phiếu mang đơn vị VND -> `insufficient`;
- ý kiến kiểm toán thiếu KAM và roster thiếu chức danh bắt buộc -> `partial`.

Artifact sau P0:

- `output/ai_chat_eval/finance_catalog_20260901T223831.json`
- `output/ai_chat_eval/finance_catalog_20260901T223831.md`
- `output/ai_chat_eval/finance_catalog_20260901T223913.json`
- `output/ai_chat_eval/finance_catalog_20260901T223913.md`
