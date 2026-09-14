# Hợp đồng nội dung câu trả lời chatbot BCTC — phiên bản 1

Ngày: 13/09/2026. Bản audit bổ sung 1.1. Các thay đổi runtime và tình trạng kiểm chứng được ghi tại [báo cáo áp dụng](../output/answer_contract_runtime_20260913/BAO_CAO_AP_DUNG.md). Không coi toàn bộ tiêu chí trong đặc tả là đã đạt chỉ vì đã có code triển khai. [Báo cáo audit trước sửa](../output/answer_contract_audit_20260913/BAO_CAO_AUDIT.md) được giữ nguyên để đối chiếu.

Tài liệu này định nghĩa chất lượng câu trả lời cuối, không thay thế schema API/SSE trong `contracts/ai_chat/v2`. Đọc cùng [ví dụ kỳ vọng](CHAT_ANSWER_OUTPUT_EXAMPLES.md), [tiêu chí nghiệm thu](CHAT_ANSWER_ACCEPTANCE.md) và [quy trình kiểm tra hệ thống](CHAT_SYSTEM_EVAL.md).

Bổ sung triển khai ngày 14/09/2026: thành phần theo mục tiêu và kiểm tra nội dung sau soạn đã được áp dụng. [Báo cáo nghiệm thu](../output/delivery_contract_20260914/BAO_CAO_HOP_DONG_DAU_RA.md) phân biệt phần đã kiểm chứng với các tiêu chí vẫn chưa đạt, gồm partial giả do bước phụ của planner và chỉ dẫn số tham khảo bị mất từ câu gốc. Đặc tả này không phải tuyên bố mọi tiêu chí đã hoàn thành.

## 1. Mục tiêu và phạm vi

Chatbot phải trả lời điều người dùng hỏi bằng các thông tin được kiểm chứng, giải thích phần chưa trả lời được và cho phép xem bằng chứng. Người dùng không phải tự ghép các trích đoạn hoặc tự diễn giải trạng thái của từng bước xử lý.

Phạm vi phiên bản này: câu trả lời đầy đủ, một phần, chưa đủ dữ liệu, cần làm rõ; số liệu, nhiều kỳ, so sánh, quan hệ doanh nghiệp, đóng góp kinh doanh, giải thích nguyên nhân và kiến thức cơ bản. Giữ các trạng thái và quy tắc truy cập của hệ thống hiện có.

Không bao gồm đổi model, xây lại chỉ mục, thêm agent, thay đổi Trading Agent, thêm database/service hoặc thực hiện năng lực phân tích còn thiếu chỉ bằng việc viết lại văn bản.

## 2. Bằng chứng trước khi áp dụng hợp đồng

Output MSN đã lưu ở [Q004](../output/general_refinement_20260913/api_after/Q004.json), turn `f2769cc4-4dba-41dc-98ca-52a2c86b6ac3`, có ba phần:

1. Trích đoạn công ty con, trạng thái `partial_structured_block`.
2. Trích đoạn công ty liên kết, trạng thái `partial_structured_block`.
3. Phân tích đóng góp, trạng thái `requirements_unresolved` do `entity_contribution_analysis_unsupported`.

Log cho thấy bước ghép giữ “Chưa hoàn thành”; bước kiểm chứng cuối bổ sung cả câu mở đầu “Chỉ xác nhận…” và câu “Chưa kiểm chứng…”. Hai kết quả có nguồn là trích đoạn `quote`, chưa phải tập số liệu lợi nhuận đóng góp theo từng đơn vị.

Các điểm liên quan trong mã:

- [planned_execution.py](../backend/ai_chat/application/planned_execution.py): `_merge` ghép `answer.text`; các bước thực thi tự tạo câu báo thiếu.
- [answer_validation.py](../backend/ai_chat/application/answer_validation.py): kiểm chứng và thêm lời giải thích vào cùng trường `text`.
- [request_normalization.py](../backend/ai_chat/application/request_normalization.py): tạo phần phân tích chưa được hỗ trợ trước truy xuất.
- [qualitative_documents.py](../backend/ai_chat/application/qualitative_documents.py): `_compose_extractive_answer` dùng trích đoạn nguyên văn làm nội dung trả lời; ranh giới trích đoạn công ty con có thể làm mất tiêu đề bảng.
- [aiChatPresentation.ts](../frontend/src/lib/aiChatPresentation.ts): chỉ lọc một số câu mở đầu trùng; không thể giải quyết trùng ý hoặc thiếu tổng hợp.

Điều đã xác nhận: lỗi thông báo đến từ backend; bảng công ty con mất tiêu đề khi trích xuất. Chưa tái hiện lỗi dính các tiêu đề Techcombank/Cholimex/Vissan trong lần kiểm tra renderer hiện tại, nên không coi đó là lỗi cùng nguyên nhân đã được chứng minh.

## 3. Các nguyên tắc bắt buộc

### 3.1. Đúng câu hỏi trước khi đủ nhiều nội dung

Mỗi nội dung chính phải trả lời trực tiếp một phần yêu cầu hoặc giải thích giới hạn cần thiết để hiểu kết quả. Thông tin chỉ liên quan về chủ đề được đặt trong bằng chứng hoặc phần xem thêm.

Ví dụ: hỏi đóng góp lợi nhuận thì danh sách sở hữu chưa đáp ứng yêu cầu; hỏi ai đang giữ cổ phiếu thì danh sách công ty liên kết không thay thế được; hỏi ngân hàng cho vay lớn nhất thì tổng dư nợ không thay thế được tên ngân hàng và số dư tương ứng.

### 3.2. Hai điều kiện độc lập

Một nội dung chỉ được đưa thành kết luận khi thỏa cả hai:

- Có bằng chứng phù hợp với con số/nhận định, doanh nghiệp, quan hệ, kỳ, đơn vị, phạm vi và cơ sở đo lường.
- Trả lời đúng điều được hỏi, với phạm vi kết luận không rộng hơn bằng chứng.

Một đoạn nguồn có thể đạt điều kiện thứ nhất ở mức trích dẫn, nhưng chưa cho phép khẳng định mọi số liệu hoặc quan hệ suy ra từ đoạn đó. Ngược lại, quote giải trình/chính sách trả lời trực tiếp câu định tính có thể đủ: không hạ trạng thái chỉ vì dữ liệu có kiểu `quote`.

### 3.3. Phân biệt doanh nghiệp báo cáo, đơn vị liên quan và ý nghĩa con số

Với số liệu liên quan nhiều doanh nghiệp, nội dung phải thể hiện:

- Doanh nghiệp đang được phân tích/đơn vị lập báo cáo.
- Đơn vị liên quan và vai trò: công ty con, công ty liên kết, khách hàng, chủ nợ, cổ đông…
- Chỉ tiêu thuộc về ai hoặc được ghi nhận ở đâu.

Không suy ra các vai trò này từ tên hoặc mã chứng khoán. Nếu dữ liệu chưa chứng minh quan hệ, phần trình bày không được tự thêm quan hệ. Ví dụ, phần lợi nhuận liên quan khoản đầu tư của Masan không tự trở thành tổng lợi nhuận Techcombank.

### 3.4. Giữ nguyên giới hạn và ý nghĩa tài chính

- Có đủ số nguồn của các kỳ được hỏi mới được tính biến động; tọa độ thời gian, độ dài kỳ, phạm vi, đơn vị và định nghĩa phải tương thích theo phép xử lý. So sánh hai năm dùng hai kỳ khác nhau đúng yêu cầu.
- So sánh cùng chỉ tiêu theo thời gian không được biến thành trừ hai dòng khác nhau trong cùng bảng.
- Tỷ lệ sở hữu, giá trị khoản đầu tư, lợi nhuận phát sinh và lợi nhuận toàn doanh nghiệp là các đại lượng khác nhau.
- Dấu “—” không tự thành 0. Số âm trong ngoặc không mất dấu khi định dạng.
- Báo cáo mới nhất trong kho không tự trở thành báo cáo mới nhất đã công bố.
- “Lớn nhất trong các dòng đã đối chiếu” không tự trở thành “lớn nhất toàn tập đoàn/toàn thị trường”.

## 4. Dữ liệu đầu vào cho bước soạn câu trả lời

Tận dụng `Answer.claims`, `Answer.evidence`, `Answer.state`, `degradation`, `routing_metadata.obligation_results` và `semantic_validation`. Bảng dưới là hợp đồng nội bộ về ý nghĩa; **không bắt buộc thêm các trường có cùng tên vào API hay database**.

| Thành phần | Nội dung tối thiểu | Trách nhiệm cung cấp |
|---|---|---|
| Yêu cầu đã chuẩn hóa | Phần cần trả lời, doanh nghiệp, đối tượng liên quan, phép hỏi, kỳ, phạm vi | Chuẩn hóa yêu cầu |
| Kết quả trực tiếp | Nhận định/số liệu đã chấp nhận; chỉ tiêu và chủ thể rõ; liên kết về phần yêu cầu | Thực thi và kiểm chứng |
| Kết quả tính toán | Phép xử lý, các đầu vào, nguồn, phạm vi tương thích, kết quả đã kiểm tra | Bộ tính và kiểm chứng |
| Bảng dùng để trả lời | Tiêu đề cột, dòng, đơn vị, kỳ; các ô hoặc dữ liệu đã chấp nhận | Adapter và kiểm chứng |
| Quan hệ doanh nghiệp | Vai trò hai bên và phạm vi của số liệu, nếu câu trả lời cần chúng | Adapter và kiểm chứng |
| Phần chưa đáp ứng | Phần yêu cầu cụ thể, loại nguyên nhân, mức độ ảnh hưởng đến kết luận | Thực thi và kiểm chứng |
| Bằng chứng | Tài liệu, kỳ, phạm vi, trang/vị trí, nguyên văn, liên kết tới kết quả | Truy xuất và liên kết nguồn |
| Chẩn đoán | Mã lỗi, route, thời gian, cell/chunk ID, kết quả từng bước | Log/metadata nội bộ |

Nếu hiện chỉ có `quote`, bước soạn câu trả lời chỉ được giới thiệu hoặc tóm tắt nội dung mà trích đoạn chứng minh. Muốn nêu số đóng góp hoặc xếp hạng cần bổ sung kết quả tương ứng qua đường kiểm chứng. Không dùng bộ soạn văn để bù thiếu hợp đồng số liệu.

## 5. Trạng thái và phần giới hạn

### 5.1. Ý nghĩa trạng thái cuối

| Trạng thái hiện có | Tiêu chuẩn nội dung |
|---|---|
| `full` | Đáp ứng mọi mục tiêu hợp lệ của người dùng sau giải quyết ngữ cảnh, gồm cả mục tiêu tổng hợp, với đủ bằng chứng và phạm vi. “Được chấp nhận” không cho phép bỏ mục tiêu khó/chưa hỗ trợ rồi đánh giá riêng phần còn lại |
| `partial` | Có ít nhất một kết quả trực tiếp hữu ích; còn phần yêu cầu chưa đáp ứng, được gọi tên rõ |
| `insufficient` | Chưa có kết quả trực tiếp đủ điều kiện để trả lời; có thể vẫn có tài liệu liên quan để xem thêm |
| `conditional` | Chỉ có kết luận trong điều kiện được nêu rõ và đã được luồng hiện tại hỗ trợ; không dùng thay cho dữ liệu thiếu |
| Trạng thái làm rõ/ngoài phạm vi hiện có | Giữ đúng ý nghĩa hiện tại; chỉ hỏi lại thông tin cần thiết hoặc nêu năng lực chưa hỗ trợ |

Không nâng `insufficient` lên `partial` chỉ vì tìm được một danh sách liên quan. Không hạ độ tin cậy của số đã kiểm chứng chỉ vì một phần độc lập chưa trả lời được. Tính đầy đủ của danh sách là chiều riêng với tính đúng của từng dòng.

### 5.2. Nhóm nguyên nhân và cách diễn giải

| Nguyên nhân thực tế | Mẫu ý nghĩa cho người dùng | Điều không được ngụ ý |
|---|---|---|
| Chưa tìm được dữ liệu đủ điều kiện sau truy xuất phù hợp | “Tôi chưa tìm được số năm 2024 đủ điều kiện để tính biến động.” | Mọi tài liệu đều không có số đó |
| Năng lực xử lý chưa hỗ trợ | “Hiện hệ thống chưa hỗ trợ đối chiếu đầy đủ mức đóng góp của các công ty con.” | Đã tìm kiếm và chứng minh nguồn không có |
| Chưa chứng minh đầy đủ tập đối tượng | “Bảng này thể hiện các đơn vị được trích dẫn; chưa xác nhận là danh sách đầy đủ.” | Số dòng trích được là tổng số đơn vị |
| Chưa xác minh kỳ mới nhất | “Có số liệu cho năm 2025; chưa xác nhận đây là kỳ công bố mới nhất.” | Năm 2025 là số hiện tại |
| Nguồn mâu thuẫn | “Các nguồn/ô đang cho số khác nhau nên chưa thể chọn số để kết luận.” | Có thể tự chọn số lớn hơn hoặc nguồn đầu tiên |
| Yêu cầu chưa rõ | Hỏi rõ kỳ/chỉ tiêu/phạm vi cần thiết | Nguồn thiếu dữ liệu |
| Lỗi xử lý ảnh hưởng kết quả | “Phần … chưa xử lý xong do lỗi hệ thống.” | Đã có kết quả bình thường cho phần đó |

Mỗi vấn đề chỉ được giải thích một lần. Nhiều vấn đề độc lập được gom trong một đoạn ngắn hoặc danh sách dễ đọc, không bị xóa chỉ để đạt “một câu cảnh báo”. Các mã lý do vẫn giữ trong log.

Provider lỗi nhưng kết quả đã được luồng khác kiểm chứng đầy đủ không bắt buộc thêm cảnh báo nội bộ. Nếu lỗi làm mất một phần trả lời, phải thông báo ảnh hưởng cụ thể.

## 6. Cấu trúc đầu ra người dùng

1. **Trả lời trực tiếp:** một hoặc hai câu mở đầu nêu kết quả và phạm vi cần thiết. Nếu chưa có kết quả trực tiếp, nêu rõ điều đó; không mở đầu mọi trường hợp bằng một mẫu `partial` chung.
2. **Số liệu hỗ trợ:** đoạn ngắn hoặc bảng phù hợp; tránh hai lần cùng một bảng trong nội dung chính.
3. **Giới hạn:** nêu phần còn thiếu một lần. Giới hạn làm thay đổi ý nghĩa kết luận phải đặt sát kết luận, không giấu cuối phần xem thêm.
4. **Nguồn:** gắn với nhận định/bảng đã sử dụng; có phần mở rộng để xem bằng chứng nguyên văn.

Các mục trên là trật tự nội dung, không bắt buộc in bốn tiêu đề cho mọi câu trả lời. Câu hỏi đơn giản chỉ cần một câu trả lời và nguồn. Không ép câu kiến thức cơ bản vào mẫu BCTC.

## 7. Bảng và nguồn

### Bảng trong nội dung chính

- Chỉ chứa dòng/cột có ích cho câu hỏi; ghi rõ đã rút gọn nếu không phải toàn bảng.
- Giữ đúng tên dòng/cột, kỳ, đơn vị, dấu âm, dấu thiếu và chú thích cần thiết.
- Nếu chuyển bố cục như xoay cột công ty thành dòng, phải giữ liên kết từng giá trị về ô nguồn và không thay nghĩa.
- Khi không chắc tiêu đề cột, không dựng lại bằng suy đoán. Trích nguyên văn có nhãn rõ hoặc giữ trong bằng chứng; không trình bày một bảng sai như dữ liệu đã xác nhận.
- Lỗi trích xuất mất header cần sửa ở ranh giới trích xuất; renderer không đoán nội dung cột còn thiếu.

### Nguồn và “Xem bằng chứng”

- Dùng tên tài liệu/doanh nghiệp, kỳ, phạm vi và trang khi có metadata thật. Không bịa tên tệp, số trang, URL hoặc ngày công bố.
- Nguồn cho một danh sách không tự trở thành nguồn cho xếp hạng đóng góp lợi nhuận.
- Mục BCTC như “14(c)” và bảng nguyên văn có thể ở phần chi tiết nguồn; không cần làm tiêu đề câu trả lời chính.
- Phân biệt nguồn dùng cho kết luận với tài liệu chỉ để tham khảo thêm.
- Không dùng hash, `subsidiaries`, `requirements_unresolved`, R1/R2 hoặc các tên kỹ thuật khác làm lời giải thích nghiệp vụ. Định danh kỹ thuật giữ ở phần chẩn đoán.
- Việc ẩn chẩn đoán không được làm mất bằng chứng hoặc thay đổi giới hạn truy cập nguồn.

## 8. Ranh giới kiến trúc đề xuất

Luồng đề xuất:

`Yêu cầu → ngữ cảnh → kế hoạch/nghĩa vụ → chuẩn hóa và giữ thành phần đầu ra → coverage/routing → truy xuất/thực thi → kiểm chứng và fallback → đối chiếu mức đáp ứng bằng chứng → soạn nội dung → kiểm tra bất biến và giao đủ thành phần → thẩm quyền hiện có chốt công bố → lưu/publish → API/SSE/snapshot/lịch sử → giao diện`.

Trách nhiệm cần thống nhất:

- Adapter, thực thi và validator quyết định nội dung nào hợp lệ, còn thiếu điều gì; cung cấp kết quả và lý do có cấu trúc.
- Một bước soạn câu trả lời quyết định thứ tự, diễn đạt, bảng rút gọn và cách nêu giới hạn. Bước này không truy xuất, gọi model, tự tính chỉ tiêu, đọc lại prompt để lập ý định hoặc tự nâng/hạ trạng thái. Kiểm tra bất biến sau trình bày là kiểm tra cục bộ, không chạy lại toàn pipeline.
- Bản cuối phải giao các thành phần bắt buộc đã giữ từ câu hỏi gốc, gắn đúng mục tiêu. Kiểm tra này độc lập với hàm render chuẩn. Công thức đã có trong claim nhưng thiếu ở lời đáp là thiếu trình bày, không phải thiếu nguồn. Kết quả kiểm tra quay về thẩm quyền hiện có; composer không tự quyết định trạng thái. Nếu cần diễn đạt quyết định mới, chỉ soạn lại hữu hạn và kiểm tra tính nhất quán trước khi lưu.
- Repository lưu cùng một bản nội dung cuối để stream, snapshot và lịch sử hiển thị thống nhất. Không stream kết luận chưa kiểm chứng rồi rút lại sau.
- Frontend hiển thị nội dung và nguồn; không tự đoán ý nghĩa `partial`, không tự thêm một cảnh báo tổng quát đã có trong nội dung.

Đã có `application/presenter.py` định dạng số. Khi triển khai có thể mở rộng vai trò trình bày trong cùng backend; chưa cần service độc lập hoặc framework tổng hợp mới. Ưu tiên mẫu diễn đạt theo dữ liệu có cấu trúc. Việc dùng model để viết lại là một quyết định sau, không phải điều kiện để xử lý lỗi ghép thông báo.

API/SSE có thể giữ nguyên `text`, claims, evidence, state. Nếu việc gắn nguồn theo từng khối cần bổ sung trường, phải mô tả thay đổi tương thích riêng trước triển khai, không ngầm đổi schema trong bước này.

## 9. Thứ tự triển khai sau khi dùng tài liệu này làm chuẩn

1. Ánh xạ các trạng thái/lý do hiện có sang kết quả nghiệp vụ từng phần; xác định nơi đang chỉ có quote hoặc thiếu chủ thể/quan hệ.
2. Gom trách nhiệm soạn nội dung cuối sau lần kiểm chứng cuối; giữ nguyên các chốt kiểm chứng và mã chẩn đoán.
3. Tổ chức kết luận, giới hạn và nguồn theo hợp đồng; thử trên output đã lưu để tách lỗi trình bày khỏi biến động model.
4. Sửa ranh giới bảng và metadata nguồn. Chỉ bổ sung trích xuất số liệu/phân tích còn thiếu khi có điều kiện kiểm chứng rõ.
5. Chạy bộ nghiệm thu trên các họ câu hỏi và hội thoại, gồm cả trường hợp không đủ dữ liệu. Chạy live với hybrid và lưu output riêng; không ghi đè lỗi cũ.

Điều kiện hoàn thành: đúng số liệu và phạm vi, đúng trọng tâm, không mất bằng chứng, không che giới hạn, không lặp trạng thái nội bộ. Điểm an toàn và điểm hữu ích được đánh giá riêng theo [ma trận nghiệm thu](CHAT_ANSWER_ACCEPTANCE.md).

## 10. Tình trạng bàn giao

Lượt soạn đầu chỉ tạo đặc tả. Lượt audit bổ sung cập nhật tài liệu, thêm fixtures/công cụ chẩn đoán và thực nghiệm trên code hiện tại; kết quả nằm trong báo cáo audit, không biến ví dụ mong muốn thành output live. Runtime, database schema, index, frontend và Trading Agent chưa được sửa trong lượt audit này. Các lần gọi chatbot kiểm thử vẫn tạo turn và log theo cơ chế hiện có.

## 11. Điều khoản định danh và bảo toàn yêu cầu

Các ID `OC01`–`OC14` dùng nối điều khoản → ca kiểm tra → artifact. Một ca có thể kiểm nhiều điều khoản; số nghĩa vụ nội bộ không bắt buộc cố định.

| ID | Bất biến |
|---|---|
| OC01 | Giữ mọi mục tiêu hợp lệ và ràng buộc sau giải quyết ngữ cảnh; không bỏ phần khó để đạt full |
| OC02 | Trạng thái dựa trên mức đáp ứng trực tiếp và các thành phần bắt buộc thực sự được giao; không dựa vào số claim, citation, handler hay trạng thái completed |
| OC03 | Có thẩm quyền chốt kết quả, phần thiếu và nguyên nhân sau fallback cuối; mâu thuẫn không do presenter tự hòa giải |
| OC04 | Giữ số, dấu, đơn vị, precision, phép tính và cơ sở đo qua mọi bước định dạng |
| OC05 | Giữ chủ thể, chiều quan hệ, kỳ/scope/measure, mapping bằng chứng và mức xác minh thực sự |
| OC06 | Quote trực tiếp có giá trị; giữ attribution/điều kiện, không nâng lời nguồn thành nhân quả đã chứng minh |
| OC07 | Soạn nội dung thuần từ kết quả đã chấp nhận, có kiểm tra bất biến sau trình bày, không tạo nghiệp vụ |
| OC08 | Giữ nghĩa và cấu trúc bảng; không đoán header, dấu thiếu hoặc mức đầy đủ |
| OC09 | Gộp nguồn theo identity/phiên bản/vị trí; không mất mapping hoặc mở rộng quyền truy cập |
| OC10 | Gộp lý do theo mục tiêu, nguyên nhân và ảnh hưởng; giữ các lý do độc lập |
| OC11 | Stream/snapshot/lịch sử hội tụ cùng kết quả cuối; giữ replay/idempotency/cancel/ownership |
| OC12 | Tương thích enum/schema hiện có và lịch sử cũ; không thay nội dung đã lưu hàng loạt |
| OC13 | Không có model/retrieval ẩn trong presenter; đo chi phí/độ trễ đúng tầng và điều kiện |
| OC14 | Tách gold trình bày, consistency replay và gold tài chính độc lập; báo fail/blocked nguyên trạng |

**OC01–OC02:** tập mục tiêu gồm thực thể, quan hệ, chỉ tiêu, phép xử lý, kỳ, phạm vi và mục tiêu tổng hợp. Thiếu dữ liệu, chưa hỗ trợ hoặc thực thi lỗi vẫn phải giữ mục tiêu để đánh giá. Yêu cầu ngoài phạm vi giữ đường `out_of_scope` hiện có, không biến thành hoàn thành toàn câu. Đủ hai số không chứng minh đã tính; có danh sách không chứng minh đã xếp hạng. Cơ chế bảo toàn đặt ở context/planning/normalization và kiểm chứng, không đặt trong presenter.

Đối chứng: hỏi cả danh sách công ty con và liên kết, chỉ có danh sách công ty con trực tiếp hợp lệ → có thể `partial`; hỏi đóng góp lợi nhuận nhưng chỉ có danh sách sở hữu → `insufficient` cho mục tiêu đó; có một số khoản đóng góp hợp lệ → có phần hữu ích nhưng chưa chứng minh cực đại toàn tập; quote trả lời trực tiếp chính sách kế toán → có thể `full`.

Enum domain hiện có: `full`, `conditional`, `partial`, `clarify`, `insufficient`, `review_required`, `out_of_scope`, `failed`. Trạng thái thực thi turn có enum khác; `completed` không thay cho `full`. Không cần thêm enum chỉ để viết lời giải thích.

## 12. Ánh xạ dữ liệu và thẩm quyền (OC03–OC06)

| Khái niệm | Field/symbol thực tế | Nơi cung cấp | Thời điểm có giá trị cuối / giới hạn hiện tại | Invariant |
|---|---|---|---|---|
| Yêu cầu gốc và ngữ cảnh | `TurnRequest.text/context`, `resolve_conversation_request`, `build_intent_context` | `intent_state.py`, `service.py` | Sau giải quyết hội thoại; câu độc lập không kế thừa ticker/phép hỏi trái ý | OC01, OC06 |
| Mục tiêu và ràng buộc | `ExecutionPlan.obligations`, `Obligation.requirements`, `AnswerRequirements` | Semantic planning, normalization | Trước routing; giữ residual chưa thực thi. Rule hiện tại hữu hạn, không chứng minh bảo toàn mọi cách diễn đạt | OC01–02 |
| Có handler / ứng viên | Capability catalog, `CandidateRoute.coverage/reason_code`, plan steps | Routing/coverage | Chỉ là đầu vào lựa chọn; exact hoặc có candidate chưa phải đáp ứng | OC02–03 |
| Claim/nguồn được liên kết | `Answer.claims`, `EvidenceReceipt`, `bind_verified_claims` | Verification và adapter | Binder kiểm liên kết; nhãn verified ở đây không phải gold tài chính | OC05, OC14 |
| Claim được chấp nhận theo yêu cầu | `_claim_rejections`, `validate_answer_obligations`, `semantic_validation.rejected_claims/obligations` | `answer_validation.py` | Sau vòng kiểm chứng cuối; còn phải kiểm mục tiêu đầy đủ và khả năng quote trả lời trực tiếp | OC01–06 |
| Từng bước đã chạy | `routing_metadata.obligation_results/component_states/operation_failures` | `planned_execution.py` | Hiện tạo trước một số lần kiểm chứng/fallback; không tự là quyền quyết định trạng thái cuối | OC03 |
| Kết quả fallback | `_document_fallback`, `fallback_candidates`, vòng validate tiếp theo | `service.py` | Lý do thất bại trước fallback chỉ còn là lịch sử nếu phần đó đã được giải quyết | OC03, OC10 |
| Kết quả toàn câu | `Answer.state/degradation`, final semantic validation | Service điều phối; validator chốt theo mục tiêu | Mục tiêu: reconcile trước presenter. Hiện chưa có snapshot thống nhất cho mọi chiều | OC02–03 |
| Văn bản | `Answer.text` | Hiện adapter/executor/validator/service đều có thể ghi | Mục tiêu: một lần soạn sau khi lý do cuối đã chốt, không nối thông báo sau bước đó | OC07 |
| Bản lưu và vận chuyển | `ChatTurn.answer_text/answer_payload`, `ChatEvidence`, `ChatEvent`; `_turn_payload` | Repository/views | Publish trong transaction; snapshot/history cùng serializer. `routing_metadata` ra API thành `answer.routing` | OC11–12 |
| Nội dung frontend | `messageFromTurn`, `ChatV2Message`, `ChatMarkdown`, `ChatNotice`, `ChatSources` | Hook/UI | Hiện hook không giữ đầy đủ state/claims, notice suy từ degradation/text/số nguồn | OC09–12 |

### Quy tắc khi thông tin mâu thuẫn

Service phải giao cùng tập mục tiêu, claim và outcomes sau fallback cho bước chốt kiểm chứng. Kết quả có thẩm quyền phải chỉ rõ claim được giữ, mục tiêu đã đáp ứng, phần thiếu và nguyên nhân còn hiệu lực. Không lấy trạng thái thuận lợi nhất trong state, coverage, obligation_results hoặc text.

Nếu `full` đi cùng một mục tiêu còn unresolved, chủ sở hữu kiểm chứng phải giải quyết mâu thuẫn hoặc trả lỗi hợp đồng/`review_required` theo enum hiện có; presenter không tự xóa residual, chọn full, hoặc viết lời văn che mâu thuẫn. Nếu fallback đáp ứng phần thiếu thì loại lý do cũ khỏi giới hạn cuối nhưng giữ trong trace.

Không mặc định thêm trường API: trước hết tổ chức dữ liệu nội bộ từ field hiện có. Bổ sung mapping transient khối hiển thị→claim/evidence và phiên bản chính sách trình bày là lựa chọn triển khai khi không suy ra được an toàn; không đồng nghĩa migration. Thiếu mapping phải nêu rõ, không suy từ nhãn hoặc regex trên `answer.text`.

## 13. Chính sách số và kiểm tra sau trình bày (OC04, OC07)

### Hiện trạng cần phân biệt với mục tiêu

`financial_arithmetic.py` dùng Decimal, kiểm đơn vị, mẫu số 0 và toán hạng không hữu hạn. `presenter.format_claim_value` hiện tự hiển thị VND từ 1 tỷ trở lên theo tỷ với một chữ số thập phân; số khác hai chữ số; `_rounded` dùng Decimal context hiện hành. Có thể mất dấu âm ở giá trị trong khoảng −1 đến 0. Chênh lệch hai toán hạng `%` hiện có thể mang unit `%` thay vì điểm phần trăm. Đây là lỗi/tồn tại phải kiểm tại tầng số và đơn vị, không giải bằng cách đổi lời cảnh báo.

### Chính sách triển khai đề xuất, chưa áp dụng

- Giá trị gốc lưu và truy ngược bằng Decimal/string hữu hạn, không qua float nhị phân. Dấu thiếu/null khác 0; nonfinite/bool không thành số tài chính.
- Cùng đầu vào hợp lệ và chính sách locale tạo cùng chuỗi. Khóa rounding tại helper dùng chung (đề xuất giữ `ROUND_HALF_EVEN` để gần mặc định hiện tại); không phụ thuộc context ngầm của bên gọi. Precision đủ xử lý đầu vào/scale; trường hợp vượt khả năng trả chuỗi gốc hợp lệ, không đổi số hoặc ném lỗi ra người dùng.
- Dấu phân nhóm tiếng Việt là dấu chấm, thập phân là dấu phẩy. Mặc định 1 chữ số khi hiển thị tỷ, 2 chữ số ở số khác là baseline để xem xét giữ; yêu cầu đơn vị/độ chính xác của người dùng và ý nghĩa chỉ tiêu được ưu tiên. Không làm tròn một số khác 0 thành số 0 có vẻ chính xác; tăng độ chi tiết hoặc nêu xấp xỉ theo chính sách đã xác định.
- Scale VND→triệu/tỷ dùng cùng `convert_value`/chính sách đơn vị đã kiểm tra, có mapping giá trị gốc, hệ số, đơn vị đích và rounding. Không có công thức quy đổi thứ hai trong template. Display scale không tạo chỉ tiêu tài chính mới.
- `%` đo tỷ lệ; chênh lệch 5% và 3% là 2 **điểm phần trăm**; tăng tương đối là phép xử lý khác. Thêm đơn vị/đường xử lý điểm phần trăm phải được kiểm ở arithmetic, registry/normalization và validator trước khi presenter dùng.
- Phép tính dùng toán hạng gốc, không dùng số làm tròn trên UI để tính lại. Arithmetic chặn mẫu số 0/đơn vị không tương thích; validator kiểm scope/measure và tọa độ kỳ theo phép xử lý. Không chặn hai kỳ khác nhau nếu đó chính là các toán hạng hợp lệ của phép so sánh được yêu cầu.

### Kiểm tra bất biến cục bộ sau trình bày

Khối kết luận/bảng cần liên kết về claim và evidence đã được chấp nhận. Kiểm tra tham chiếu hợp lệ, giá trị và dấu, kỳ, đơn vị/scale, vai trò hai doanh nghiệp, phạm vi, điều kiện và attribution. Claims/evidence/state trước và sau bước soạn không được biến đổi. Kiểm tra này không suy ý định mới và không gọi model/retrieval.

Nếu không dựng được bảng an toàn, trả dạng câu/danh sách tối giản từ cùng kết quả hợp lệ và cùng giới hạn. Nếu không có biểu diễn an toàn cho một kết luận, chuyển lỗi về thành phần chốt kết quả để đánh giá lại; không tự hạ/nâng state trong presenter và không quay về nối chuỗi cảnh báo cũ. Không nối thêm thông báo nghiệp vụ tùy ý sau khi bản cuối đã qua kiểm tra này.

Quote giải thích nguyên nhân phải giữ “Theo giải trình của …”, điều kiện và mức chắc chắn. Phân biệt lời nguồn, kết quả tính toán/đối chiếu và giả thuyết phân tích; phiên bản dùng mẫu không tự tạo giả thuyết.

## 14. Nguồn, kênh và dữ liệu cũ (OC08–OC12)

### Định danh và cách đếm

Gộp theo identity tài liệu + phiên bản + vị trí. Hai trang trong một phiên bản là hai vị trí; hai phiên bản không nhập làm một dù cùng tên tệp/ticker. Cùng đoạn dùng cho nhiều claim có thể gộp hiển thị nhưng giữ mapping tới tất cả claim. Nguồn toán hạng không được mất khi gộp phép tính.

MSN artifact mới có hai receipt ở trang 14 và 53 trong cùng phiên bản: cách đếm mong muốn là **“1 tài liệu, 2 vị trí trích dẫn”**. Không gọi `groups.length` là số tài liệu. Thiếu identity đáng tin thì giữ nguồn riêng hoặc ghi chưa định danh đầy đủ, không gộp theo tên hiển thị. Fallback identity phải phân biệt document ID/source type/ref khi cần; không coi hash source_ref là tên thân thiện.

Không tạo URL từ đường dẫn nội bộ. Chỉ mở nguồn qua đường truy cập đã được hệ thống cho phép; nếu chưa có gateway phù hợp, giữ mô tả và trích đoạn được phép xem, báo giới hạn truy cập trong đặc tả triển khai. Không vì làm nguồn dễ đọc mà tăng quyền, trả nguồn tenant khác hoặc hạ bộ lọc Markdown/HTML/URL. Receipt tính toán nội bộ có thể không hiện thành dòng riêng nếu mọi nguồn đầu vào cần thiết vẫn truy ngược được.

### Vận chuyển và tương thích

Hiện `ChatTurnRepository.publish` lưu nội dung/kết quả/nguồn và meta-token-done trong transaction, xử lý cancel/terminal state. Không có bằng chứng nó stream kết luận model chưa kiểm chứng. `_turn_payload` dùng cho snapshot và lịch sử. Giữ các ưu điểm này, không viết lại async chỉ để sửa câu trả lời.

Schema response khóa outer turn status nhưng `answer` và evidence item còn rộng; schema SSE khóa event nhưng `data` rộng. Pass schema hiện tại không chứng minh đúng state/nguồn nội bộ. Thắt schema/enum là quyết định tương thích riêng; không làm ngầm trong presenter.

Yêu cầu hội tụ text/state/evidence cuối giữa stream, snapshot và history; event riêng không phải chứa toàn payload. Reconnect dùng sequence/cursor, không nhân text/nguồn; cancel và idempotency giữ hành vi repository. Sự kiện tiến độ, nếu thêm sau này, cần quyết định hợp đồng riêng và không mang kết luận chưa kiểm chứng.

Lịch sử cũ không bị viết lại hàng loạt. Có thể giữ formatter tương thích hẹp để sửa hình thức mà không đổi ý nghĩa; phân biệt nội dung legacy với bản cuối mới khi cần (ví dụ presentation policy version trong metadata hiện có). Dữ liệu gốc và replay của turn cũ giữ nguyên. Không áp regex để suy mới trạng thái nghiệp vụ của câu cũ. Hook/frontend dùng state/lý do đã chốt nếu hiển thị trạng thái, không suy từ số lượng nguồn.

## 15. Đo lường, gold và liên kết kiểm tra (OC13–OC14)

Không đặt SLA/token/top-k mới trong tài liệu này. [Quy trình đánh giá](CHAT_SYSTEM_EVAL.md) quy định baseline thực, số mẫu, warm/cold, cách lấy percentile, độ dài payload và cấu hình. Thiết kế presenter dùng mẫu có 0 lời gọi model/retrieval; code chưa tồn tại thì ghi blocked thay vì đo một bộ giả và gọi là đã nghiệm thu.

Fixtures phải có expected độc lập với actual, phiên bản/hash và phân loại: mục tiêu, code hiện tại, replay lịch sử, live. Test mô tả nghĩa vụ/dữ liệu, không hardcode ticker hoặc lời văn. Failed target không được đổi thành pass chỉ vì đó là hành vi đang có; lỗi công cụ đo tách khỏi lỗi sản phẩm.

Gold trình bày kiểm giữ ý nghĩa từ đầu vào có kiểm soát. Gold tài chính cần tài liệu gốc; R1 và R2 cùng dùng một ô không phải hai nguồn xác minh độc lập. Nếu chỉ so với output cũ, ghi consistency replay. Mỗi ca có `clause_ids` trỏ OC01–OC14; kết quả có input/expected/observed, loại kiểm tra và bằng chứng. Danh mục ca, trạng thái và mức hoàn thành hiện tại ở báo cáo audit.
