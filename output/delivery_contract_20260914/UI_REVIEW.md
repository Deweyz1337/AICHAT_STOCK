# Kiểm tra trực tiếp giao diện trên bản cuối

Ngày 14/09/2026, khoảng 16:43 giờ Việt Nam. Trang: `http://127.0.0.1:5177/ai`.

Đã tạo hội thoại mới bằng nút **Chat mới** và gửi nguyên văn:

> Hãy tính tỷ lệ tăng trưởng doanh thu thuần hợp nhất của HDC quý 1 năm 2026 so với quý 1 năm 2025 từ hai số liệu doanh thu, và nêu công thức cùng nguồn.

Turn: `1eb56775-8820-4497-af09-32d605df86d0`. Trace: [bản ghi](traces_release/1eb56775-8820-4497-af09-32d605df86d0.jsonl). Bản publish có trạng thái `full`.

Quan sát trực tiếp bằng DOM của trình duyệt:

- Kết quả: **151,28%**.
- Công thức hiển thị: `(248696847347 - 98970808366) / 98970808366 × 100`.
- Hai đoạn số đầu vào: **248,7 tỷ VND** kỳ 2026-03-31 và **99 tỷ VND** kỳ 2025-03-31, đều ghi hợp nhất.
- Không còn đoạn “Số liệu đầu vào…” lặp lại ngay trong đoạn kết quả trước hai đoạn số liệu riêng.
- Mở phần nguồn cho thấy **1 tài liệu, 2 vị trí trích dẫn**, cùng trang 48, đúng hai kỳ nêu trên; cả hai được ghi “Nguồn cho kết luận”.

Đây là một lượt mới trên backend đã nạp bản code cuối. Hội thoại trước không được viết lại. Việc UI hiển thị đúng lượt này không phủ nhận các biến thể bị partial giả trong tập chẩn đoán và tập kiểm tra riêng.

Kiểm tra này xác nhận nội dung/nguồn hiển thị và đối chiếu trace publish. Không có hoạt động đọc lại toàn bộ PDF để nghiệm thu tài chính độc lập trong đợt này.
