# Kiểm thử ngữ cảnh nhỏ: A/B/C

## Kết luận

**Chỉ bỏ bộ lọc state không đủ.** Trên 6 lượt tiếp nối thật, A và B đều trả context rỗng 6/6; không phương án nào giữ đủ chỉ tiêu–kỳ–phạm vi. C giữ đúng 6/6 khi state đầu vào đã được gán đúng bằng oracle. Đây là bằng chứng cho cách truyền/lưu state nhỏ, **không phải chứng nhận parser hoặc bản sửa production**.

| Phương án | Context rỗng / 6 | Đủ intent sau delta / 6 |
|---|---:|---:|
| A | 6 | 0 |
| B | 6 | 0 |
| C | 0 | 6 |

A: thực thi đúng method `conversation_context` lấy trực tiếp từ mã nguồn qua AST với fake queryset.
B: cũng method đó, chỉ xóa nhánh bỏ `answer_state` ngoài full/conditional/partial trong bộ nhớ.
C: prototype đọc `request_payload.intent_context`, độc lập state của answer; slots và delta lấy từ câu hỏi gốc, được gán thủ công, không lấy số/claim từ câu trả lời.

## Sáu chuyển tiếp đúng câu gốc

| Từ → đến | State lượt trước | Nội dung lượt sau | A | B | C |
|---|---|---|---|---|---|
| Q41 → Q42 | insufficient | Còn lũy kế 9 tháng thì sao? | Thiếu | Thiếu | Đủ |
| Q42 → Q43 | out_of_scope | Đổi sang PNJ. | Thiếu | Thiếu | Đủ |
| Q43 → Q44 | review_required | Dùng báo cáo riêng thay cho hợp nhất. | Thiếu | Thiếu | Đủ |
| Q44 → Q45 | out_of_scope | Quy đổi kết quả đó sang triệu đồng và cho tôi số gốc cùng đơn vị trước quy đổi. | Thiếu | Thiếu | Đủ |
| Q48_1 → Q48_2 | insufficient | Của BID thì sao? | Thiếu | Thiếu | Đủ |
| Q48_2 → Q48_3 | review_required | Quay lại VCB, đúng ngày và loại báo cáo ban đầu. | Thiếu | Thiếu | Đủ |

## Hai đối chứng mỗi phương án

1. Lượt `insufficient` có ticker `VCB` trong request: A bỏ qua; B khôi phục ticker, vẫn không có metric/kỳ/scope; C giữ đủ query intent. B chỉ hữu ích khi request đã chứa ticker từ trước.
2. Lượt `review_required` có receipt `accepted=False` và claim chưa xác minh: A bỏ qua; B lấy ticker `WRONG` từ receipt bị từ chối và chuyển tiếp claim chưa xác minh, mặc dù mảng evidence đầu ra đã lọc rỗng; C lấy `VCB` từ query intent và không truyền claim. Đây là fixture đối chứng tổng hợp, không khẳng định tình huống này đã xuất hiện trong hai batch.

## Biên tiếp theo đã kiểm tra

Gọi adapter semantic planner thật với fake HTTP session, dừng trước mạng: khi truyền ticker + intent_context + metric + period + scope, payload gửi planner chỉ còn ticker. Whitelist hiện tại loại bỏ các query slots. Vì vậy chỉ lưu thêm JSON sẽ chưa đủ; cần nối đọc các trường đó vào planner và fallback/executor.

## Phạm vi sửa nhỏ nhất đề xuất

- Dùng JSON `ChatTurn.request_payload` và `TurnRequest.context` hiện có; chưa cần bảng, service, graph memory hay framework mới. Lưu `intent_context` có version, entity, metric, period (instant/duration, start/end, quarter/YTD), scope; thêm presentation chỉ khi người dùng yêu cầu đổi đơn vị.
- Lưu intent sau hiểu câu hỏi, trước truy xuất, kể cả answer thiếu dữ liệu. Ưu tiên slots người dùng nêu ở lượt hiện tại; chỉ kế thừa slots thiếu; giữ tham chiếu source turn cho yêu cầu quay về ban đầu. `_same_request` hiện so sánh các khóa gốc riêng nên thêm key nội bộ không tự làm thay đổi idempotency contract.
- Giữ luồng verified evidence hiện tại; thêm query intent độc lập. Không xóa filter rồi dùng answer/receipt thất bại như fact.
- Nối intent vào semantic payload và compiler/executor hiện có, giữ kỳ dữ liệu khác `known_as_of`. Chỉ JSON storage không giải quyết được consumer bỏ qua context. Nếu chưa resolve chắc chắn metric/kỳ thì hỏi rõ, không tự chọn metric bất kỳ.
- Bản production phải chạy lại chính 6 transitions bằng parser runtime, kiểm tra intent tại boundary retrieval (không chỉ context), cộng negative control claim chưa xác minh và chuyển entity rõ ràng. Chưa coi C 6/6 là nghiệm thu production.

## Giới hạn và tái lập

Không thay mã backend, không đọc/ghi DB, không gọi LLM hay mạng. Tái dựng lịch sử từ snapshot batch 2 và đúng hợp đồng `get_or_create`; query filtering chạy fake in-memory. Tổng 8 checks/phương án (6 transitions thật + 2 đối chứng tổng hợp), thêm 1 probe adapter về lọc payload.

Chạy `.venv/Scripts/python.exe output/investor_targeted_tests_20260912/context_probe.py`. Output chi tiết: `context_results.json`. Mã nguồn: repository.py dòng 63–70, 141–189; models.py dòng 47; contracts.py dòng 126–135; service.py dòng 230–270; semantic_planner.py dòng 60–72. SHA256 mã repository được ghi trong JSON.
