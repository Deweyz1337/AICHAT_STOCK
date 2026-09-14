# Kiểm thử chatbot với hybrid trên corpus local

Profile chuẩn cho kiểm thử qua HTTP và trình duyệt là `config.settings_chat_r2_e2e`.
Profile này mặc định bật hybrid, typed-table V2, projection R1 thật và tắt fixture.
R1 tiếp tục đọc số có cấu trúc; các bước truy xuất R2 dùng từ khóa + vector. Không ép
những câu chỉ cần R1 phải chạy vector. Unit test vẫn dùng dữ liệu/adapter giả lập
để kiểm thử độc lập; chúng không thay thế kiểm thử tích hợp với corpus thật.

## Khởi động sau khi mở máy

1. Mở Docker Desktop. Container `ai-knowledge-pg18-1103` phải healthy ở cổng 15434.
2. Từ thư mục gốc repository, chạy:

```powershell
.\scripts\run_chat_hybrid_local.ps1
```

Script khởi động worker cổng 8011 nếu cần, chờ model nạp xong rồi chạy chatbot
cổng 8008. Backend kiểm tra encoder và chỉ mục ACTIVE trước khi phục vụ test.
Nếu dịch vụ chưa sẵn sàng, xem log; không bỏ qua lỗi bằng cách dùng profile cũ.

3. Trong terminal thứ hai, mở giao diện:

```powershell
$env:VITE_CHAT_PROXY = '1'
$env:VITE_CHAT_TARGET = 'http://127.0.0.1:8008'
Set-Location frontend
npm run dev -- --host 127.0.0.1 --port 5177 --strictPort
```

Mở [chatbot local](http://127.0.0.1:5177/ai). Biến `VITE_CHAT_TARGET` giúp cấu hình
proxy trong mã nguồn, không cần dùng file cấu hình tạm từ thư mục output.

## Điều kiện trước mỗi lượt HTTP

[Readiness backend](http://127.0.0.1:8008/ready/) phải có `ready: true`,
`retrieval.mode: hybrid`, `retrieval.ok: true`, và `retrieval.index_id` đúng thế hệ
đang kiểm thử. Kiểm tra `/health/` hoặc `/capabilities` đơn thuần chưa đủ.

Ba runner `run_investor_diagnostics.py`, `run_chat_question_catalog.py` và
`run_r2_chat_e2e_20.py` mặc định kiểm tra và lưu `retrieval_readiness.json` trước
khi gửi câu hỏi. Chỉ dùng `--allow-lexical` cho một lượt đối chứng được chủ động
thiết kế, và phải ghi rõ đó là baseline lexical.

```powershell
.venv/Scripts/python.exe -X utf8 scripts/run_investor_diagnostics.py `
  output/hybrid_live_20260912/questions.jsonl `
  --base-url http://127.0.0.1:8008 `
  --origin http://127.0.0.1:5177 `
  --output-dir output/chat_hybrid_next_run
```

Dùng thư mục output mới cho mỗi lượt; `--resume` chỉ dùng để tiếp tục lượt cũ.
Luôn truyền origin của giao diện khi kiểm thử cho trình duyệt: HTTP trực tiếp
không có Origin có thể thành công dù POST từ Vite bị CSRF từ chối.
Trace `ChatHybridSearchRepository.search_text` lưu index ID, số kết quả và kênh
đã tìm ra từng đoạn. Các câu bị chặn vì yêu cầu chưa xác định hoặc chỉ dùng R1
có thể không gọi hybrid; không coi đó là bằng chứng hybrid hỏng.

## Runtime và giới hạn

Worker dùng Python riêng `.local-run/embedding-runtime/Scripts/python.exe`,
`sentence-transformers 5.2.2`, `transformers 4.44.2`, Torch CPU đã kiểm chứng
`2.6.0+cpu`; không cài các thư viện này vào runtime Trading Agent.
Model BAAI/bge-m3 revision `5617a9f61b028005a4858fdac845db406aefb181` đã được cache
tại `.local-run/embedding-model-cache`. Worker chạy offline, giữ một model trong
bộ nhớ và cache tối đa 128 truy vấn. ASGI không nạp Torch hoặc model.

Đây là cấu hình local, một worker CPU xử lý tuần tự, chưa phải đánh giá tải
đồng thời hoặc triển khai production. Nếu model cache/runtime thiếu trên máy
khác, cần chuẩn bị chúng trước khi khởi động; script không tự tải model mới.

Mỗi truy vấn lấy chỉ mục ACTIVE theo tenant/corpus, xác minh model revision,
dimension, normalization, prefix và độ dài chuỗi khớp manifest. Hai kênh dùng
cùng điều kiện công ty, kỳ, hợp nhất, nguồn được duyệt và ngày công bố. Các
bảng truy xuất theo cấu trúc vẫn được giữ để không bỏ mất toán hạng so sánh.

Khi sửa nội dung hoặc thay phiên bản tài liệu, phải cập nhật chỉ mục theo thế
hệ và kiểm tra trước khi active. Readiness kiểm tra dependency và thông tin
manifest; nó không thay thế kiểm toán hash toàn corpus hay chứng minh câu trả
lời đúng. Các lần đánh giá retrieval offline và các test SQLite/fixture có
mục đích khác, không được báo cáo như một lượt kiểm thử chatbot hybrid thật.
