# Đối chiếu lượt chạy ứng viên với câu hỏi gốc

Đây là bằng chứng phát hiện lỗi trong quá trình sửa, **không phải nghiệm thu bản cuối**. Toàn bộ coding/test do Luna max thực hiện; bảng này là phần đọc và đánh giá thủ công của tác vụ chính.

## Tách các điều kiện thực nghiệm

| Tập | Điều kiện thực tế | Kết quả và cách sử dụng |
|---|---|---|
| `live` | Backend chạy trong môi trường hạn chế kết nối; các câu có `known_as_of=2026-09-14` | 9 completed/1 failed; 9 lỗi kết nối planner. Giữ làm bằng chứng luồng dự phòng, không dùng nghiệm thu đường model bình thường |
| `network_probe` | Backend được chạy với quyền kết nối mạng; một câu Q301 có cutoff 2026-09-14 | Qwen HTTP 200, vẫn không nhận được nguồn đủ điều kiện. Đây là ca điều kiện thời điểm công bố, khác đầu vào lịch sử Q207 |
| UI, turn `1e0b25aa-9363-40ef-87b5-fb41c353d722` | Câu Q207 nguyên văn; hội thoại mới, không thêm cutoff | Đã nhìn thấy 151,28%, công thức thay số và phần nguồn: một tài liệu, hai vị trí trang 48. Còn lặp phần diễn giải hai số đầu vào |
| `live_no_cutoff_candidate` | 10 câu, mỗi câu một hội thoại; `known_as_of:null`; Qwen3.8-flash, hybrid 140.306 chunk | 9 completed/1 failed; 2 full, 3 partial, 4 insufficient. Trạng thái này không phải điểm đúng/sai tài chính |

Profile và trace mạng: `traces_verified/`. Câu hỏi và request thực tế nằm trong từng `Q*.json`. Trường ngày mặc định của runner không được dùng thay cho `request.known_as_of` của từng ca.

## Đọc từng câu

| Ca | Quan sát trực tiếp | Chẩn đoán/giới hạn |
|---|---|---|
| Q321 | Tính đúng 151,28%, có hai số nguồn nhưng thiếu công thức; partial | Planner tạo thêm bước tính không có chỉ tiêu và bước phân xử nguồn, làm thành phần công thức rơi vào mục tiêu không thực thi được. Đây là lỗi giữ yêu cầu, dù số liệu và phép tính đã có |
| Q322 | Full; có công thức `(248696847347 - 98970808366) / 98970808366 × 100`, hai số và nguồn | Đạt kiểm tra giao nội dung cho biến thể này; không chứng minh mọi biến thể đều đạt |
| Q323 | Insufficient; nhiều câu báo xung đột/lỗi phân bổ lặp | Câu chỉ ghi “doanh thu”; bộ quy tắc chọn `operating_revenue`, planner chọn `net_revenue`. Không tự coi 151,28% là đáp án chuẩn cho chỉ tiêu chưa thống nhất. Việc lặp thông báo và không diễn đạt rõ điều cần làm rõ là lỗi hữu ích/diễn đạt độc lập |
| Q324 | Có tỷ lệ và nguồn, không in công thức như người dùng yêu cầu; vẫn partial | Bước tài liệu phụ của planner tạo phần thiếu giả. Kiểm tra phủ định công thức phải giữ nguyên; không thêm công thức để làm ca này giống Q321 |
| Q325 | Failed; `publication_guard_failed` sau khi kế hoạch model bị từ chối và chạy dự phòng | Luồng dự phòng chỉ còn claim kiến thức; bản tối giản ghép cả giới hạn vào nội dung claim ROE. Guard cuối chặn đúng bản trình bày hỏng. Cần sửa composer, không bỏ guard |
| Q326 | Chỉ hiện hai số doanh thu; thiếu tăng trưởng/công thức/chênh lệch lợi nhuận gộp, lại nói thiếu giải trình công ty | Lỗi phân bổ phép xử lý theo từng mục tiêu và gán sai nguyên nhân khi ghép thông báo. Người dùng không hỏi công ty giải trình. Không chấm số lợi nhuận theo fixture tổng hợp giả lập |
| Q327 | Một số DGW, có nhãn tham khảo; nói thiếu hai kỳ và thiếu giải trình, còn thêm câu thiếu bằng chứng doanh nghiệp/phạm vi | Gộp số và vai trò tham khảo đã thể hiện. Hai giới hạn chính **đều đã được nói**. Kết quả matcher tự động từng báo thiếu kỳ/giải trình phải được xem xét lại; câu cảnh báo chung bổ sung vẫn cần được kiểm tra là hệ quả trùng |
| Q328 | Full; số DGW được trả như kết quả tra cứu | Hợp lý với câu hỏi giá trị. Điều kiện “nếu chưa đủ kỳ thì tham khảo” không buộc mọi output của câu này thành reference-only |
| Q331 | Insufficient, chỉ báo một phần yêu cầu chưa có kết quả | Chưa có căn cứ độc lập để chấm số tài chính; lời giải thích chưa cụ thể. Không suy ra database không chứa tài liệu SSI chỉ từ output này |
| Q332 | Hai lần cùng dòng “Tài liệu có thông tin về công ty con của MSN”; hai cảnh báo chưa chứng minh danh sách đầy đủ | Còn vấn đề gộp trích đoạn/giới hạn xuyên nhánh quan hệ–tài liệu. Không đồng nhất việc đã gộp fact số với việc đã giải quyết gộp mọi dữ liệu định tính |

## Những điểm làm rõ về đánh giá

- Các fixture có số giả lập cho kiểm tra hai phép tính chỉ được dùng làm kiểm tra có kiểm soát. Chúng không phải số lợi nhuận thật của HDC.
- Q327 đã diễn đạt thiếu kỳ và thiếu giải trình; không được buộc sản phẩm đổi cách nói chỉ để khớp từ khóa của bộ chấm. Cần giữ cả kết quả tự động ban đầu và phần nhận xét thủ công khi hiệu chỉnh bộ chấm.
- Câu chạy thất bại phải được đếm riêng. Loại nó khỏi mẫu số kiểm tra nội dung không được biến thành “tất cả câu đã đạt”.
- Các ca dùng để tìm và sửa lỗi trong bảng này là tập chẩn đoán. Ba câu chuẩn bị riêng sau khi đóng băng sẽ chỉ được gọi là kiểm tra chưa dùng khi sửa nếu kết quả của chúng không được dùng để tiếp tục tinh chỉnh.

## Thay đổi được cho phép sau lượt ứng viên

Giữ công thức/số đầu vào/nguồn ở mục tiêu tính toán tương ứng; xử lý bước phụ do planner tạo trong phạm vi mệnh đề gốc chứng minh được; giữ riêng kiến thức thật và yêu cầu đánh giá nguồn thật. Sửa nhánh bản tối giản trộn kiến thức–số liệu, gộp đúng nguyên nhân và tránh lặp diễn giải số đầu vào. Không sửa alias chỉ tiêu theo mã doanh nghiệp để ép Q323 đạt, không sửa ngày công bố nguồn, không sửa PDF/MD hay xây lại chỉ mục.
