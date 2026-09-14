# Review trong quá trình triển khai

Tài liệu ghi nhận các điều kiện cần kiểm tra trong bản sửa, không phải kết luận bản cuối còn lỗi. Các phát hiện dưới đây được chuyển cho agent Luna max phụ trách code và agent nghiệm thu độc lập ngày 14/09/2026.

## Bản đầu tiên của kiểm tra sau soạn

| Vấn đề thấy khi đọc code | Vì sao chưa đủ | Điều kiện cần xác nhận ở bản cuối |
|---|---|---|
| Tìm hai toán hạng trong toàn bộ answer và một dấu toán học bất kỳ | Hai đoạn số liệu và dấu gạch trong ngày cũng có thể vượt qua dù công thức bị xóa | Xóa công thức nhưng giữ hai số phải bị phát hiện; biểu thức phải đúng phép xử lý và gắn đúng mục tiêu |
| Bỏ mọi ký tự không phải số rồi tìm trong một chuỗi số dài | Có thể ghép nhầm các số, bỏ dấu âm/đơn vị; cũng có thể từ chối cách làm tròn hợp lệ | Kiểm tra token số, đơn vị và độ chính xác phù hợp, độc lập với helper render |
| Nonnumeric chỉ cần có một đoạn text bất kỳ; education chỉ cần một từ liên quan công thức | Nội dung của mục tiêu khác có thể hoàn thành nhầm mục tiêu bị bỏ | Xóa một mục tiêu nhưng giữ phần khác phải bị phát hiện |
| Suy mục tiêu tính toán từ từ khóa toàn câu | Các mục tiêu lấy số đầu vào hoặc chỉ tiêu khác có thể bị gắn yêu cầu công thức không thuộc chúng | Gắn thành phần với mệnh đề và phép tính tương ứng; giữ trường hợp phủ định và phạm vi riêng |
| Gắn thành phần có ID mục tiêu trước bước gộp nghĩa vụ giống nhau | ID làm khóa dataclass khác đi, có thể vô hiệu hóa quy tắc gộp đang có | Gộp mục tiêu tương đương trước khi gắn thành phần; không gộp hai mục tiêu độc lập |
| Đổi trạng thái sau bản render cuối mà không đồng bộ lời giải thích | API state, nội dung và guard có thể không còn cùng một quyết định | Thẩm quyền công bố chốt trạng thái, composer giữ vai trò trình bày; xử lý có giới hạn và kiểm tra bản thực sự được lưu |

## Nguyên tắc nghiệm thu

Kiểm tra độc lập không có nghĩa mọi số phải được in nguyên chuỗi thô từ database. Ví dụ một tỷ lệ 151,283031…% có thể được trình bày 151,28% khi quy tắc độ chính xác cho phép. Ngược lại, việc có số đúng ở đâu đó trong câu trả lời không chứng minh công thức hoặc mục tiêu cần có đã được trình bày.

Các kiểm tra source/history/SSE hiện có được giữ, nhưng được báo riêng với kiểm tra đủ thành phần, vai trò tham khảo, gộp fact và phần thiếu. Ca dùng để sửa sau khi phát hiện không tiếp tục được gọi là ca chưa dùng khi tinh chỉnh.
