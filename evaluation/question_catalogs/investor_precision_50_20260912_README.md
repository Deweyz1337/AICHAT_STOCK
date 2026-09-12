# Precision 50 — đợt kiểm thử thứ hai

Nguồn nguyên văn: `investor_precision_50_20260912_source.txt`.
Catalog thực thi: `investor_precision_50_20260912_vi.jsonl`.
50 ca → 53 lượt. Không gửi tiêu đề nhóm, hướng dẫn chạy, dữ liệu gây nhiễu
giải thích ở ngoài câu hỏi hoặc ngữ cảnh đáp án mong đợi vào chat.

- Q01–Q40: độc lập. Q22 có `known_as_of=2026-03-31`; còn lại 2026-09-12.
- Q41–Q45: cùng conversation, giữ nguyên câu hỏi rút gọn.
- Q46_1 → Q46_2: cùng conversation, đúng hai cách diễn đạt.
- Q47: độc lập.
- Q48_1 → Q48_2 → Q48_3: cùng conversation.
- Q49 → Q50: cùng conversation. Giữ số gây nhiễu trong Q49.

Lượt này chạy profile E2E local như đợt đầu, trên port 8002 với wrapper ghi
log đầu vào/đầu ra adapter. Không đổi logic nghiệp vụ hay sửa provider trước
khi đo. Độ trễ có thêm chi phí ghi trace nên không so sánh trực tiếp với lượt đầu.

```powershell
# Terminal backend; chỉ lắng nghe localhost:
.\.venv\Scripts\python.exe scripts/serve_investor_diagnostics.py --trace-dir output/investor_precision_50_20260912/traces --port 8002

# Terminal kiểm thử:
.\.venv\Scripts\python.exe scripts/run_investor_diagnostics.py evaluation/question_catalogs/investor_precision_50_20260912_vi.jsonl --output-dir output/investor_precision_50_20260912 --base-url http://127.0.0.1:8002

# Thêm --resume để tiếp tục. Dùng thư mục mới khi chạy một lượt mới.
.\.venv\Scripts\python.exe scripts/analyze_investor_precision.py output/investor_precision_50_20260912
```

Trong thư mục output: `Qxx.json` chứa HTTP/SSE/snapshot, `traces/<turn_id>.jsonl`
chứa call/return/exception với tham số và dữ liệu tại các adapter được liệt kê
trong `traces/profile.json`. `trace_index.json` ánh xạ câu hỏi tới trace;
`tool_parameters.md` giúp đọc tham số; `protocol_validation.json` kiểm tra
số lượt, thứ tự chuỗi, conversation và mốc Q22.

Trace lưu bảng/ô gốc theo representation của adapter; chưa phải đối chiếu PDF
độc lập. Nếu một adapter không được gọi, không có output của adapter đó; không
tự tạo dữ liệu để điền. Chưa chấm gold tài chính. Tham số đúng, số nguồn đúng và
câu trả lời đúng là ba điều phải kiểm tra riêng.

Giữ cookie local để resume; không chia sẻ `session.cookies.local`. So sánh với
đợt 98 câu theo dạng lỗi và bằng chứng, không coi chênh lệch tỷ lệ full giữa
hai catalog khác nhau là mức cải thiện hệ thống.
