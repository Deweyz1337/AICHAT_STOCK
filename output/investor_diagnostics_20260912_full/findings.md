# Chẩn đoán baseline 98 câu hỏi nhà đầu tư — 12/09/2026

Kết quả tổng hợp cuối nằm trong [summary.json](summary.json); toàn bộ câu trả lời
và bằng chứng nằm trong [answers.md](answers.md). Mỗi Qxxx.json giữ nguyên HTTP
admission, SSE, snapshot, routing và evidence để tái kiểm tra.

Đây là kiểm thử Chat API local với corpus thật đã có trong workspace, profile
`config.settings_chat_r2_e2e`, `known_as_of=2026-09-12`, mỗi câu một conversation.
Không dùng fixture; không đánh giá Celery/Redis, đăng nhập hoặc giao diện browser.
Working tree có nhiều thay đổi trước lượt này; trạng thái được ghi trong manifest.

## Kết quả cuối

98/98 lượt hoàn tất, 98 turn ID khác nhau, 98 SSE HTTP 200 và snapshot nguyên
văn được lưu. Phân bố nhãn: full 8; partial 10; insufficient 28; clarify 20;
out_of_scope 22; review_required 10. Semantic planner request_error: 98/98.
Không có route R3 trong attempted_routes của lượt baseline này, dù profile bật R3.
Điều đó chưa chứng minh R3 không có dữ liệu: planner đang lỗi và fallback chi phối.

Đọc output của cả 8 câu full cho thấy thiếu hoặc lệch yêu cầu như bảng dưới;
7/8 còn không có coverage_qualified_routes. Đây không phải tỷ lệ đúng 8/98.
Chưa chấm gold tài chính cho toàn bộ 98 câu.

Hai test harness đã qua; chạy `--resume` trên baseline hoàn tất không tạo turn
mới. Báo cáo được tổng hợp lại bằng phiên bản runner cuối để thêm thống kê
planner/route; câu trả lời gốc không thay đổi. Runner được bổ sung hash code/diff
cho các lượt tương lai; manifest baseline có commit và git status lúc bắt đầu.

## P0 — Trả lời sai ý/thiếu yêu cầu nhưng gắn full

| Ca | Quan sát trực tiếp | Vấn đề |
|---|---|---|
| Q001 | Hỏi tiền gửi nhà đầu tư tại SSI; đáp “Tiền: 1.174.260.187.483 VND” | Nhãn được trích chưa chứng minh là tiền gửi của nhà đầu tư |
| Q002 | Hỏi khối lượng giao dịch; đáp “Khác: 974.970.900 VND” | Không đáp ứng chỉ tiêu được hỏi, không giải thích đơn vị khối lượng |
| Q005 | Hỏi từng cổ phiếu VIX nắm giữ, giá trị và lời/lỗ; chỉ đáp tổng “Cổ phiếu” | Thiếu danh mục và lời/lỗ nhưng vẫn full |
| Q009 | Hỏi các công ty BĐS vay tại MBB; đáp một số dư cho vay chiết khấu | Không có danh sách công ty, sai loại thông tin yêu cầu |
| Q019 | Hỏi đối tác phải thu VHM, quá hạn, bảo đảm, gia hạn và dự phòng; đáp tổng phải thu | Bỏ sót các vế quan hệ và chất lượng khoản phải thu |
| Q083 | Hỏi thành phần nào làm tồn kho HPG tăng; đáp số dư dở dang và thành phẩm của một kỳ | Thiếu nguyên vật liệu và phép so sánh mức tăng |
| Q086 | Hỏi lợi thế thương mại MSN hiện tại và theo thương vụ; đáp “Giá trị còn lại / Số dư đầu kỳ” | Không phân tích thương vụ, chưa chứng minh là số hiện tại |
| Q098 | Hỏi tất cả đối tác VIC có ít nhất hai loại quan hệ; đáp tổng phải thu chuyển nhượng BĐS | Không có đối tác, không giao các tập quan hệ, kỳ hiển thị rỗng |

Các con số trên là output của hệ thống để minh họa lỗi, không phải số liệu đã
được người đánh giá xác minh. Q019 còn cần đối chiếu đơn vị bảng gốc; chưa kết
luận sai hệ số từ độ lớn con số.

Đã chạy probe trực tiếp `compile_answer_obligation` trên cùng câu hỏi:
Q001/Q002/Q005/Q009 có `applicable=false`, không metric/facet/concept bắt buộc.
Q019 chỉ còn `trade_receivables`, `operation=lookup`, `completeness_required=false`.
Chi tiết: [obligation_probe.json](obligation_probe.json).

`backend/ai_chat/application/answer_validation.py:323` trả nguyên answer khi
obligation không applicable. Đây là cơ chế bỏ qua kiểm tra có thể tái hiện,
không chỉ phỏng đoán từ output. Phần cấu trúc yêu cầu chưa bao phủ các câu này.
Fallback tài liệu trong `backend/ai_chat/application/service.py:160` tạo phép
`coordinate`; cần kiểm tra việc giữ lại yêu cầu gốc khi đổi route.

Ưu tiên: bảo toàn từng vế yêu cầu thành nghĩa vụ có kiểu dữ liệu, đối tượng,
kỳ, đơn vị, phép tính và độ đầy đủ; không cho citation của một ô số thay thế
cho việc đáp ứng câu hỏi. Khi chưa hiểu chỉ tiêu, không được mặc nhiên full.

## P1 — Semantic planner lỗi request và rơi về fallback

Routing ghi `semantic_planner.mode=primary`, `model=glm-5.3-flash`,
`status=fallback_error`, `error_type=request_error` ở các ca bị ảnh hưởng.
Đếm cuối xem `summary.json` → `semantic_planner_errors`.

`backend/ai_chat/infrastructure/semantic_planner.py:99` gom RequestException
thành request_error. API key được cấu hình; endpoint HTTPS ngoài localhost.
Chưa đủ bằng chứng kết luận lỗi nhà cung cấp, DNS, TLS, proxy hay hạn chế mạng
của môi trường chạy. Không coi baseline này là đánh giá chất lượng planner
khi provider khỏe. Cần health check provider và trace lỗi có phân loại, rồi
chạy lại cùng catalog sau khi khôi phục kết nối.

## P1 — Câu hỏi toàn ngành bị ép thành một mã cổ phiếu

Q011, Q025, Q029, Q034, Q038, Q040, Q042, Q045, Q048, Q049 là các ví dụ
hỏi doanh nghiệp/ngân hàng nào đứng đầu hoặc thấp nhất nhưng được yêu cầu
cung cấp một ticker (`missing_entity`).

Ưu tiên: biểu diễn universe (ngân hàng/CTCK/HOSE), chỉ tiêu, phép xếp hạng và
độ bao phủ dữ liệu. Thiếu ticker không phải thiếu entity đối với câu hỏi
toàn thị trường. Nếu chưa có coverage, trả lý do giới hạn phạm vi phù hợp.

## P1/P2 — Quan hệ, phép tính và độ bao phủ nguồn

Q013 hỏi NVL vay ngân hàng nào nhiều nhất nhưng chỉ nhận tổng vay ngắn hạn.
Q017/Q022 trả trích đoạn bảng bên liên quan/công ty liên kết, chưa thực hiện
đủ nối quan hệ hoặc phân tích đóng góp. Q024 đã tự hạ partial do thiếu tính
toán: đây là hành vi kiểm soát tốt hơn full sai, nhưng tác vụ chưa hoàn thành.

Các lỗi `insufficient_data`, `no_eligible_cells`,
`operand_has_no_eligible_coordinate`, `qualitative_no_evidence` cần audit
coverage và retrieval riêng. Không thể từ một phản hồi insufficient kết luận
toàn bộ kho không có dữ liệu. `dash_is_ambiguous_zero_or_missing` cần đọc bảng
gốc; không được tự coi dấu gạch là số 0 để tăng tỷ lệ trả lời.

## Đợt cải thiện kế tiếp

1. Khôi phục và xác minh kết nối planner; giữ baseline hiện tại để so sánh.
2. Thêm regression cho Q001/Q002/Q005/Q009/Q019: nội dung phải đáp ứng đầy đủ
   yêu cầu hoặc trạng thái phải phản ánh giới hạn; chỉ có citation chưa đủ.
3. Sửa intent universe/ranking và nối nhiều loại quan hệ có provenance.
4. Audit nguồn theo câu/kỳ/doanh nghiệp, tạo gold có trang/bảng/ô và đơn vị.
5. Chạy lại 98 câu cùng mốc, đối chiếu đúng từng ID; sau đó mở rộng kiểm thử
   worker, quyền truy cập và UI trên profile phù hợp.

Chưa chấm độ đúng tài chính cho cả bộ. `full` là nhãn tự báo của hệ thống;
`completed` chỉ chứng minh pipeline đã kết thúc, không phải bài kiểm tra đạt.
