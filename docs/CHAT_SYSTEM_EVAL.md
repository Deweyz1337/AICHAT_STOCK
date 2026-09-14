# Kiểm tra chatbot theo toàn hệ thống

Không dùng trạng thái `full`, số test xanh, hoặc số vector làm thước đo duy nhất cho chất lượng câu trả lời.

Lượt áp dụng hợp đồng nội dung ngày 13/09/2026 có [báo cáo và artifact riêng](../output/answer_contract_runtime_20260913/BAO_CAO_AP_DUNG.md). Kiểm tra kênh lưu trữ không thay thế đánh giá mức đáp ứng câu hỏi hoặc đối chiếu tài chính độc lập.

## Các lớp kiểm tra

1. Registry: mỗi tên và alias của tất cả chỉ tiêu phải giữ đúng chỉ tiêu, kỳ và phạm vi.
2. Hợp đồng xử lý: phép tính, các kỳ và yêu cầu “mới nhất” phải còn nguyên khi planner lỗi hoặc chuyển luồng dự phòng.
3. Dữ liệu: đối chiếu nguồn đang được chấp nhận, chỉ mục đang hoạt động, coverage R1 và mâu thuẫn nhãn cột/kỳ.
4. API: chạy cùng bộ câu hỏi trước/sau với hybrid bắt buộc và Origin thật của frontend; lưu output, nguồn, lỗi planner, thời gian và phiên bản code.
5. Đánh giá: kiểm tra số/đơn vị đã có gold, bằng chứng, toán học, phép xử lý và độ đầy đủ. Những số chưa đối chiếu nguồn độc lập phải giữ nhãn chưa được chấm đúng/sai tài chính.

## Lệnh chạy từ thư mục gốc, PowerShell

```powershell
.venv/Scripts/python.exe backend/manage.py test ai_chat clawdata ai_knowledge.tests_relative_years --settings=config.test_sqlite_settings --noinput
.venv/Scripts/python.exe -X utf8 scripts/audit_chat_contracts.py --output-dir output/system_eval/contracts
.venv/Scripts/python.exe -X utf8 scripts/audit_chat_source_periods.py --output output/system_eval/source_periods.json
.venv/Scripts/python.exe -X utf8 scripts/run_investor_diagnostics.py scripts/fixtures/chat_system_smoke.v1.jsonl --base-url http://127.0.0.1:8008 --origin http://127.0.0.1:5177 --output-dir output/system_eval/live
.venv/Scripts/python.exe -X utf8 scripts/review_chat_smoke.py output/system_eval/live
```

Backend và worker embedding phải được khởi động theo `CHAT_HYBRID_LOCAL.md` trước bước API. Mỗi lượt mới dùng thư mục output mới. Chỉ dùng `--resume` để tiếp tục đúng lượt bị gián đoạn. Không dùng `--allow-lexical` trong lượt chấp nhận bản sửa hybrid.

`tests_system_invariants.py` và các test R1 mới nằm trong nhãn `ai_chat` mà CI hiện tại đã chạy. Bước HTTP dùng corpus/provider thật là một lượt kiểm tra tích hợp riêng; không được thay bằng fixture rồi gọi là kiểm thử trực tiếp.

## Cách mở rộng để giảm phụ thuộc vào người dùng

- Khi thêm chỉ tiêu/alias: bộ registry tự tăng số biến thể kiểm tra.
- Khi thêm phép xử lý: cập nhật ma trận và thêm yêu cầu đầu ra độc lập; không chấp nhận âm thầm đổi phép tính thành lookup.
- Khi phát hiện lỗi dữ liệu: giữ lại cell nguồn và biến thành regression; tránh chỉ thêm câu hỏi có đúng nguyên văn lỗi.
- Khi chạy API: so cả nhóm tương đương (có dấu/không dấu/tiếng Anh, đổi thứ tự năm, đổi đơn vị, đổi phạm vi), cùng câu âm tính/cutoff.
- Trước khi tăng coverage: không được hồi quy các kiểm tra số đã xác minh, nguồn và tính đầy đủ. `partial` an toàn vẫn là khoảng trống chức năng cần xử lý.

Ma trận operation có các tổ hợp cố ý không có nghĩa; đây là danh mục tương thích, không phải 96 yêu cầu sản phẩm bắt buộc. Bộ 40 câu là smoke test có cấu trúc, chưa bao phủ mọi hội thoại nhiều lượt, nhiều tenant, tải đồng thời hay mọi số trong corpus.

## Đánh giá hợp đồng nội dung đầu ra — audit 1.1

Đọc cùng [hợp đồng](CHAT_ANSWER_OUTPUT_CONTRACT.md), [18 ví dụ có điều kiện đầu vào](CHAT_ANSWER_OUTPUT_EXAMPLES.md) và [24 họ nghiệm thu](CHAT_ANSWER_ACCEPTANCE.md). Kết quả audit ngày 13/09/2026 ở [báo cáo và bằng chứng](../output/answer_contract_audit_20260913/BAO_CAO_AUDIT.md). Đây là quy trình kiểm tra; tiêu chí mục tiêu không có nghĩa runtime đã đáp ứng.

### 1. Khóa phiên bản và môi trường trước khi chấm

- Ghi branch, HEAD, working tree và hash file nguồn. Giữ bản tài liệu trước sửa, raw output và manifest; mỗi lượt mới có thư mục riêng.
- Ghi cấu hình của process thực sự phục vụ lượt HTTP: settings, feature flags, model, corpus, index, hybrid readiness. Nếu profile dùng module name trong `loaded_source_sha256`, phân giải module tới file `.py` hoặc `__init__.py`, rồi so với hash đang có. Không báo “không lệch phiên bản” khi số file đã kiểm là 0.
- Hash process trùng file không chứng minh mọi dependency/dữ liệu là bất biến. Ghi riêng nguồn dữ liệu và giới hạn phép đo; không xuất secrets/cookie/authorization headers vào báo cáo.
- Mỗi ca định danh bằng thư mục run + case ID + turn ID. `general_refinement_20260913/api_after/Q004` là MSN; `flow_walkthrough_20260913/api/Q004` là SSI; `answer_contract_audit_20260913/live/Q004` là ROE/ROA. Không nối bằng case ID đơn lẻ.
- Giữ các đường đang hoạt động: lookup, hỏi tiếp đổi kỳ, câu khái niệm độc lập, phép tính có nguồn, resolver ô thuyết minh, insufficient hợp lệ, quyền sở hữu và publish cuối. Không sửa Trading Agent để phục vụ audit này.

### 2. Thứ tự kiểm tra và nguồn gold

1. **Controlled boundary:** dùng input/gold viết trước khi chạy, gọi helper thực tại context/normalization, calculation, resolver, validator, Markdown và source grouping. Mỗi fixture mang `clause_ids` OC01–OC14, mục tiêu, input, expected và loại bằng chứng. Có ca đủ, thiếu, sai và ứng viên gần giống.
2. **Replay:** đọc output/trace đã lưu để kiểm text, state, claims, receipts, bảng và giới hạn. Replay không gọi model; không tính là lượt live mới hoặc đối chiếu số tài chính độc lập.
3. **Regression tích hợp:** dùng SQLite riêng cho repository/API/replay/cancel/ownership; frontend dùng component thực. Test giả lập quyền chỉ chứng minh đường đã chạy, không chứng minh mọi nguồn tài liệu có gateway cho phép truy cập.
4. **Live có giới hạn:** chạy corpus/provider thật, hybrid bắt buộc, Origin thật, cả câu độc lập và hội thoại. Lưu raw response, SSE, snapshot, timing, readiness và trace. Đọc lại history/cursor của cùng turn khi cần; không tạo provider call chỉ để kiểm lại nội dung đã lưu.
5. **Financial gold:** chọn ô nguồn gốc, ghi hash PDF, trang vật lý/trang in, dòng/cột, kỳ, scope, đơn vị, book/fair và dấu. Người đọc đối chiếu trực tiếp tài liệu, giữ ô lân cận làm đối chứng. So output với gold đó; một ô được R1/R2 dùng chung chỉ là một nguồn gốc.

Không ép ID nghĩa vụ hoặc số nghĩa vụ cố định nếu tập mục tiêu được giữ. So Decimal theo giá trị khi chấm phép tính (`1E-9` và `0.000000001` tương đương); chỉ so chuỗi chính xác khi điều khoản quy định định dạng. Một lý do từ chối khác tên nhưng giữ đúng chính sách chưa tự là lỗi sản phẩm. Ngược lại, không đổi gold để hợp thức hóa `full` sai, mất dấu âm hoặc nguồn lạc nghĩa.

`PASS` = đạt điều khoản đã kiểm; `FAIL` = hành vi thực không đạt mục tiêu; `BLOCKED` = thiếu implementation/nguồn/môi trường cần thiết; lỗi harness ghi riêng và sửa phép đo trước khi kết luận. Giữ kết quả nháp đã loại cùng lý do, không âm thầm xóa dấu vết. Test chỉ đọc code phải ghi code-only, không gộp vào số thực nghiệm. Không tạo presenter giả rồi dùng nó làm bằng chứng runtime đạt hợp đồng.

### 3. Bảng thông số A–H

| Nhóm | Baseline/hiện trạng cần ghi | Yêu cầu mục tiêu | Cách đo và bằng chứng |
|---|---|---|---|
| A — Số | Decimal arithmetic; formatter hiện tự scale VND lớn sang tỷ, 1 chữ số; số khác 2 chữ số; rounding phụ thuộc context | Bảo toàn giá trị/dấu, null khác 0, % khác điểm phần trăm; quy đổi xác định và truy ngược được | Fixtures âm nhỏ, tie/context, số lớn, dấu thiếu, denominator 0, đơn vị không tương thích; lưu input/actual/expected; gold PDF riêng |
| B — Ngữ nghĩa | Plan/requirements, residual, accepted claims, state và semantic_validation thực | Giữ mọi mục tiêu; đúng chủ thể/chiều quan hệ/kỳ/scope/measure/operation; không full do bỏ mục tiêu | Controlled biến thể/đảo mục tiêu và live context; kiểm tại normalizer và validator trước presenter |
| C — Bằng chứng | Receipt IDs, document version/locator, nguồn toán hạng; mức kiểm chỉ binding hay đối chiếu gốc | Mỗi kết luận truy nguồn phù hợp; không gộp phiên bản/tài liệu khác; không tăng quyền | Fixture cạnh tranh nguồn, replay mapping, thử nguồn cùng/khác identity; ghi source gold và kiểm quyền riêng |
| D — Trình bày | Nhiều nơi hiện ghi text; chưa có bước soạn toàn câu cuối kèm invariant gate | Cùng input/policy tạo cùng nội dung; không mutate claims/state; bảng không mất nghĩa | Replay/component thật; sau triển khai so trước-sau và tiêm lỗi renderer; khi bước chưa tồn tại ghi blocked |
| E — Vận chuyển | Atomic publish; text token trọn câu; snapshot/history dùng serializer chung | Hội tụ kết quả cuối, cursor/replay không nhân nội dung, giữ cancel/idempotency/ownership | Đối chiếu text bytes/state/receipt IDs cùng turn; regression SQLite và read-only HTTP; không yêu cầu mỗi SSE event mang toàn payload |
| F — Chi phí | Ghi số model/retrieval calls theo stage nếu trace có; helper hiện có không đại diện presenter toàn câu tương lai | Presenter dùng mẫu có 0 model/retrieval calls, không có việc ẩn | Sau triển khai đặt spy tại ports và kiểm trace; nếu không đo được thì blocked, không suy từ tổng latency |
| G — Hiệu năng | Độ trễ từng stage, toàn lượt và kích thước payload thực; n, môi trường, concurrency và cache state | Có baseline tái lập; chưa đặt SLA mới | Dùng clock monotonic/perf counter; UTF-8 bytes cho text và serialized payload, phân biệt trace file; nêu phương pháp percentile |
| H — An toàn | Owner/tenant checks, private/no-store, Markdown skipHtml/URL transform/images blocked, log privacy | Không rò chéo quyền, không hạ bộ lọc hoặc bịa đường dẫn nguồn | Existing integration + SSR malicious markup; quyền mở tài liệu phải qua gateway hợp lệ, không suy từ việc xem được turn |

### 4. Quy tắc báo latency, payload và mức hoàn thành

Ghi `n`, serial/concurrent, phiên bản, cold/warm khi biết, min/max và phương pháp percentile. Nếu dùng nearest-rank thì p95 là mẫu thứ `ceil(0.95*n)` của dãy đã sắp. Với sáu câu khác nhau chạy nối tiếp, p95 gần như max; đây là mô tả sáu lượt, không phải benchmark tải hoặc ước lượng SLA production. Không coi kích thước JSON trace có deep instrumentation là kích thước HTTP payload.

Tách latency presenter/helper khỏi planner, retrieval, execution, validation và tổng thời gian HTTP. Nếu trace các span lồng nhau, không cộng chúng như các giai đoạn độc lập. Không có full presenter thì chỉ đo helper thật và ghi rõ giới hạn; không dùng helper nhanh để tuyên bố cả câu trả lời đáp ứng ngân sách.

`contracts/ai_chat/v2/slo_capacity.v1.json` có mục tiêu ứng viên nhưng trạng thái `pending`, yêu cầu đo production-like và sample size 0 tại audit. Các giá trị đó chưa là SLA được duyệt; không dùng sáu lượt local để kết luận đạt/rớt production. Mọi ngưỡng đề xuất tiếp theo phải ghi chủ sở hữu quyết định và dữ liệu cần thu.

Giữ riêng các mẫu số: số fixture target, số regression, số component/test files, số live turn và số ô tài chính đã đối chiếu. Không cộng thành “tổng câu trả lời đúng”. Báo trục an toàn và hữu ích riêng; không tối ưu tỷ lệ full độc lập.

### 5. Áp dụng vào lần triển khai tiếp theo

Lệnh runner, fixture, kết quả PASS/FAIL/BLOCKED và liên kết điều khoản → ca → bằng chứng nằm trong báo cáo audit, tránh chép một con số cố định vào nhiều tài liệu. Lượt tiếp theo chạy cùng fixture bất biến vào thư mục mới, sau đó thêm biến thể chưa dùng khi sửa. Rà những FAIL cũ có đạt nhờ sửa đúng tầng hay chỉ vì đổi tiêu chí.

Chặn nghiệm thu nếu có kết luận không được hỗ trợ, đổi nghĩa số/chủ thể/phạm vi, mất mục tiêu, full sai, mất nguồn bắt buộc, lộ nguồn trái quyền hoặc khác kết quả cuối giữa kênh trong tập đã chạy. Các đường lookup/context/calculation/resolver/education đang đạt phải giữ kết quả. Hữu ích còn thiếu hoặc năng lực chưa hỗ trợ được báo riêng; 0 lỗi trong tập kiểm soát không tương đương 0 xác suất lỗi thực tế.

Runtime triển khai theo từng đợt ở báo cáo, có chốt acceptance và rollback. Lịch sử cũ giữ nguyên dữ liệu; không dùng lần audit làm quyền deploy, đổi model, migration hoặc reindex.
