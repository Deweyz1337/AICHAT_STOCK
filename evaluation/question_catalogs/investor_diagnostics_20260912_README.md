# Kiểm thử 98 câu hỏi nhà đầu tư

Nguồn: toàn bộ câu hỏi người dùng gửi ngày 12/09/2026. Giữ nguyên thứ tự,
lỗi gõ và nội dung; mỗi dòng không trống là một ca độc lập Q001–Q098.
Mốc `known_as_of=2026-09-12` cố định để có thể so sánh các lần chạy.
Không tự diễn giải “hiện tại” thành một kỳ báo cáo đã có sẵn trong kho.

## Chạy và tiếp tục

Backend phải được khởi động theo cấu hình muốn đánh giá. Baseline này dùng
`config.settings_chat_r2_e2e` tại localhost:8001, dữ liệu local thực, không fixture,
chạy inline qua SSE. Không đại diện cho kiểm thử Celery/Redis, đăng nhập hay UI.
Cấu hình thực được lưu trong `runtime_profile.json` của baseline.

```powershell
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe scripts/run_investor_diagnostics.py evaluation/question_catalogs/investor_diagnostics_20260912_vi.txt --output-dir output/investor_diagnostics_20260912_full

# Tiếp tục cùng phiên, giữ cookie local và idempotency key:
.\.venv\Scripts\python.exe scripts/run_investor_diagnostics.py evaluation/question_catalogs/investor_diagnostics_20260912_vi.txt --output-dir output/investor_diagnostics_20260912_full --resume
```

Chọn thư mục output mới khi đánh giá phiên bản mới. Không ghi đè baseline.
`--limit 3` dùng cho smoke test với thư mục riêng. `--turn-timeout 180` là
ngưỡng chờ; một HTTP request đang chạy có thể khiến thời gian thực dài hơn.

## Tệp kết quả

- `manifest.json`: commit, trạng thái working tree, hash bộ câu hỏi, mốc thông tin.
- `catalog.json`: ánh xạ ID và câu hỏi nguyên văn.
- `preflight.json`: phản hồi capabilities hoặc lỗi kết nối.
- `Qxxx.json`: request, admission, SSE nguyên văn, snapshot đầy đủ, evidence,
  routing, mã HTTP, lịch sử polling và thời gian quan sát.
- `answers.md`: đọc toàn bộ câu trả lời, evidence và routing theo từng câu.
- `summary.json`: thống kê vận hành; không phải điểm đúng tài chính.
- `review_queue.generated.json`: các cờ cần rà soát và mẫu đánh giá từng câu.
  Sao chép sang `review.manual.json` trước khi ghi nhận xét thủ công.
- `session.cookies.local`: chỉ dùng để resume; được bỏ qua bởi Git, không chia sẻ.

Bộ chạy dừng khi admission lỗi hoặc một lượt còn pending quá hạn để tránh
gửi hàng loạt vào backend đang hỏng. Tiếp tục lượt đã được tiếp nhận bằng
turn ID; lỗi mạng lúc admission dùng lại idempotency key khi resume.
HTTP admission lỗi rõ ràng được giữ lại làm bằng chứng, không tự gửi lại.

## Cách đánh giá và ưu tiên kiến trúc

`completed` chỉ nói pipeline kết thúc. `full` là tự đánh giá của hệ thống.
Có citation không chứng minh đáp án đúng câu hỏi. Rà soát riêng:

1. Ý định: đúng chỉ tiêu, doanh nghiệp, đối tác, đơn vị và kỳ báo cáo.
2. Bằng chứng: tài liệu đủ điều kiện tại mốc hỏi, đúng trang/bảng/ô, hợp nhất
   hay riêng lẻ, không suy ra biến động luồng từ hai số dư nếu không đủ cơ sở.
3. Độ đầy đủ: trả lời mọi vế; top/ranking phải có phạm vi doanh nghiệp bao phủ;
   quan hệ nhiều bước phải có bằng chứng cho từng cạnh.
4. Trạng thái: thiếu dữ liệu phải nói rõ; `full` không phù hợp nếu bỏ sót vế.
5. Nguyên nhân: provider/config, intent/planner, metric mapping, retrieval,
   corpus coverage, graph join, computation, answer validation hoặc presentation.

Câu hỏi về khách hàng vay cụ thể, nợ chuyển nhóm, chuỗi tài sản bảo đảm có thể
vượt thông tin công bố. Không coi việc từ chối đúng vì thiếu nguồn là lỗi.
Câu Q012 gọi nhóm 2 là nợ xấu: kiểm tra hệ thống có làm rõ khái niệm thay vì
chỉ lặp lại tiền đề. Câu Q092 không nêu dự án cụ thể: có thể cần hỏi lại.

Sau mỗi sửa đổi, chạy lại cùng catalog/mốc hỏi và đối chiếu từng ID: nội dung,
độ đúng, độ đầy đủ, bằng chứng, route, lỗi và độ trễ. Chỉ tăng số `full` không
đủ để kết luận cải thiện. Lượt baseline này chưa có gold số liệu được duyệt.
