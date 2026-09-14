# Đánh giá đề xuất và phạm vi triển khai

Ngày: 14/09/2026. Đầu vào: bản đánh giá người dùng gửi trong attachment `f3757458-3cea-4d44-a002-abded8515941` và [chẩn đoán lỗi lặp lại](../recurrence_diagnosis_20260914/NGUYEN_NHAN_LOI_LAP_LAI.md).

## Quan điểm

Đồng ý với ba cụm sửa: giữ thành phần người dùng yêu cầu nhận, bảo toàn chúng qua bộ soạn và kiểm tra bản được công bố; chuẩn hóa số liệu cùng nguồn giữa R1/R2 và vai trò tham khảo; tổng hợp thiếu sót theo mục tiêu/phụ thuộc.

Không có điểm nào trong đề xuất bắt buộc đổi framework, thêm agent vào sản phẩm, thêm model viết lại hoặc xây lại database. Các agent coding dùng trong quá trình phát triển không phải thành phần mới của chatbot.

Hai điểm cần giới hạn chính xác khi áp dụng:

- Thành phần đầu ra là một tập hữu hạn gắn với năng lực tài chính đã có. Không biến đợt này thành bộ hiểu mọi yêu cầu định dạng hoặc trình bày bằng ngôn ngữ tự nhiên.
- Hai lượt có cùng câu chữ chưa chắc có cùng ngữ cảnh. Đối chiếu context thực tế và giữ bằng chứng/kỳ/phạm vi tương đương khi đánh giá ảnh hưởng của biến thể planner. Không yêu cầu mọi lịch sử hội thoại khác nhau phải sinh cùng câu trả lời.

## Ma trận nguyên nhân và phạm vi

| Hiện tượng | Nguyên nhân | Bằng chứng trực tiếp | Mức chắc chắn và phạm vi | Xác nhận cần có |
|---|---|---|---|---|
| HDC Q207 mất công thức | Composer numeric dựng lại text và không dùng formula | Trace có formula trước compose, không có sau compose; cùng thiếu sót trong snapshot code trước | Đã xác nhận cho đường render số tính toán đã khảo sát | Bản cuối phải có công thức hoặc biểu diễn tương đương, gắn đúng phép tính |
| Q207 full/partial khác nhau | Yêu cầu công thức không được giữ ổn định; có lượt thành education concept chưa hỗ trợ | Hai kế hoạch đã lưu, hai ledger nghĩa vụ | Đã xác nhận khác biệt kế hoạch; cần đối chiếu context trước khi quy toàn bộ chênh lệch cho model | Hai kế hoạch với cùng yêu cầu/bằng chứng tương đương giữ cùng thành phần bắt buộc |
| DGW Q203 lặp số | Cùng ô nguồn có hai biểu diễn R1/R2, khóa gộp phụ thuộc trường thể hiện và text | Cùng cell ID trong receipt; `direct/FY` và `observed/date` | Đã xác nhận cho cặp biểu diễn này; không suy rằng mọi số trùng đều cùng fact | Một lần hiển thị, giữ nguồn và các nghĩa vụ độc lập |
| Số tham khảo nhìn như kết quả mục tiêu | Nhánh numeric không diễn đạt `reference_only` | Ledger/block là reference; text chỉ nói “là…” | Đã xác nhận cho nhánh numeric | Kiểm tra vai trò trong câu văn, không chỉ metadata |
| Nhiều câu báo thiếu cùng ý | Nối từng reason code; chưa có nhóm nguyên nhân theo phụ thuộc | Q203: thiếu toán hạng, thiếu kỳ, phép tính chưa xong cùng xuất hiện | Đã xác nhận; thiếu kỳ so sánh và thiếu giải trình vẫn là hai vấn đề độc lập | Mỗi thiếu sót độc lập được nói một lần, không bị che |
| Guard/test vẫn đạt khi thiếu công thức | Chủ yếu kiểm tra bảo toàn và cùng logic render; chưa bắt đủ thành phần yêu cầu | 67 tests và audit history/SSE vẫn pass trên dữ liệu lỗi đã lưu | Đã xác nhận giới hạn của các kiểm tra đó; không kết luận mọi test đều thiếu giá trị | Chuẩn từ câu hỏi gốc và đối chứng âm phải bắt được bỏ formula/goal/role/gap |
| Những yêu cầu khác có thể bị bỏ | Chưa có biểu diễn xuyên suốt cho mọi loại yêu cầu đầu ra | Kiểm kê hợp đồng hiện tại | Giả thuyết theo nhóm; không coi tất cả đã được chứng minh lỗi | Nêu rõ nhóm đã kiểm kê, nhóm được triển khai, nhóm ngoài phạm vi |

Đối chiếu bổ sung hai trace Q207 ngày 14/09: cả hai có `conversation_context` rỗng, cùng resolved text, ticker HDC, locale vi và không có `known_as_of`. Provider/model cùng là OpenAI-compatible/Qwen3.8-flash trong dữ liệu quan sát được; trace không chứng minh mọi tham số ẩn ở phía provider. Hai bộ toán hạng và receipt nguồn tương đương. Kế hoạch thô của model khác nhau ở ba nghĩa vụ số liệu so với ba nghĩa vụ số liệu cộng một nghĩa vụ education về công thức. Sau chuẩn hóa, lượt runner gộp phần tài chính thành một mục tiêu `semantic-1`/`percentage_change` liên kết hai toán hạng và kết quả; không phải ba mục tiêu độc lập ở quyết định cuối. Không quy sự khác biệt này cho hai lịch sử hội thoại khác nhau.

“Kiểm tra runtime lại 3/3” ở chẩn đoán trước là đọc lại ba turn đã lưu, snapshot, history và SSE replay cùng kiểm tra profile mã. Không gửi thêm câu hỏi cho model và không tái thực thi planning/truy xuất/tính toán trong lần đọc lại đó. Các lượt hỏi mới của đợt triển khai này sẽ được ghi riêng.

## Kiểm kê trước sửa

| Thành phần người dùng cần nhận | Cơ chế hiện có | Vấn đề/phạm vi đợt này |
|---|---|---|
| Kết quả và chỉ tiêu | Claim được kiểm chứng, nghĩa vụ direct/support | Giữ cơ chế hiện có, bổ sung kiểm tra giao đủ thành phần được yêu cầu |
| Đơn vị | `requested_unit`, đơn vị claim, formatter | Đã có; kiểm tra giữ nguyên, không viết lại engine chuyển đơn vị |
| Kỳ và hợp nhất/riêng lẻ | Ràng buộc và receipt | Đã có; giữ như điều kiện tương thích/gộp số, không sửa corpus |
| Công thức/cách tính/thay số | Formula và operands đã lưu trong claim derived | Bổ sung biểu diễn yêu cầu theo mục tiêu, render và kiểm tra sau render |
| Hai toán hạng | Claim nguồn và operands của phép tính | Gắn với đúng mục tiêu; không dùng số của phép tính khác để đáp ứng |
| Nguồn | Evidence, receipt, presentation mapping và UI nguồn | Kiểm tra liên kết nguồn vẫn đến được bản cuối; không bắt buộc nhét URL vào mọi câu khi UI đã render nguồn |
| Vai trò tham khảo | `reference_only`, block reference | Bổ sung cách diễn đạt numeric và nghiệm thu trên text |
| Thiếu sót còn lại | Authority ledger và reason codes | Nhóm theo mục tiêu/phụ thuộc; giữ nguyên chẩn đoán gốc để truy vết |
| Yêu cầu trình bày bảng tùy ý, chỉ trả một phần tùy ý | Có renderer Markdown/bảng nguồn, chưa có hợp đồng tổng quát cho mọi chỉ dẫn | Không lấy việc có renderer làm bằng chứng đã hỗ trợ đầy đủ; ghi giới hạn, không mở thành dự án mới |

## Ranh giới triển khai

Một cấu trúc thành phần đầu ra nhỏ sẽ được gắn với mục tiêu tài chính và mệnh đề phát sinh yêu cầu. Bộ soạn chỉ trình bày kết quả đã được chấp nhận. Kiểm tra sau soạn đánh giá phần phải xuất hiện theo mục tiêu và đưa kết quả về thẩm quyền công bố hiện có. Composer không tự quyết định nâng/hạ trạng thái.

Phải phân biệt thiếu dữ liệu với thiếu thành phần trình bày. Khi số liệu và formula đã có mà text chưa hiện, không được báo sai thành “không có nguồn”. Nguồn đúng ở một mục tiêu không tự hoàn thành mục tiêu khác. Gộp hiển thị không gộp nghĩa vụ.

Giữ nguyên Qwen3.8-flash, hybrid, index và dữ liệu BCTC. Phần PDF/MD người dùng đã để lại xử lý sau; đợt này không sửa dữ liệu, không reindex. Giữ nguyên Trading Agent và nội dung các turn cũ đã lưu.

## Nghiệm thu

- Chuẩn nghĩa vụ/thành phần được viết từ câu hỏi gốc, không lấy output normalizer làm gold.
- Các kế hoạch Q207 đã ghi nhận, cách hỏi tương đương, nhiều mục tiêu và kiến thức thật đi kèm số liệu.
- Cùng fact xuyên R1/R2; số giống nhau nhưng khác kỳ, scope, basis, version; mục tiêu lookup đã đủ trong khi comparison còn thiếu.
- Công thức bị xóa, gắn sai mục tiêu, mục tiêu bị bỏ, tham khảo bị viết thành kết luận, gộp sai fact và xóa thiếu sót độc lập phải bị phát hiện.
- Tách số ca/denominator cho giao đủ thành phần, full sai, gộp sai và thiếu/lặp lý do. History/SSE là phép kiểm tra riêng.
- Dùng câu kiểm tra bổ sung sau khi đóng băng code; nếu dùng kết quả để sửa tiếp thì ghi chúng là ca chẩn đoán, không gọi là tập chưa từng dùng khi tinh chỉnh.

Tài liệu này mô tả quyết định và tiêu chí, chưa phải báo cáo đã pass. Kết quả triển khai sẽ được ghi riêng cùng output thực tế.
