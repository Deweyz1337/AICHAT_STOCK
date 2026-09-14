# Tiêu chí nghiệm thu câu trả lời chatbot BCTC

Ngày: 13/09/2026. Bản audit bổ sung 1.1. **Đây là tiêu chí đích, không phải báo cáo pass của runtime.** Lượt audit đã có kiểm tra controlled/replay/live, được ghi riêng trong [báo cáo audit](../output/answer_contract_audit_20260913/BAO_CAO_AUDIT.md). Không tự coi những tiêu chí chưa có implementation là đã kiểm thử thành công.

Đọc cùng [hợp đồng đầu ra](CHAT_ANSWER_OUTPUT_CONTRACT.md) và [ví dụ câu trả lời kỳ vọng](CHAT_ANSWER_OUTPUT_EXAMPLES.md). Tài liệu này định nghĩa điều cần kiểm chứng; không bắt buộc một mẫu câu nguyên văn, trường dữ liệu mới hay dịch vụ riêng.

Kết quả của bản áp dụng runtime được ghi trong [báo cáo ngày 13/09/2026](../output/answer_contract_runtime_20260913/BAO_CAO_AP_DUNG.md), tách khỏi audit trước sửa. Trạng thái từng phép kiểm tra, profile thực chạy và giới hạn gold trong báo cáo quyết định phạm vi có thể nghiệm thu; số lượng test không tự chứng minh toàn bộ A01–A24.

## 1. Nguyên tắc chấm

Cần kiểm tra hai việc độc lập:

- **Đúng và có căn cứ:** nhận định, số, quan hệ doanh nghiệp, kỳ và phạm vi có được bằng chứng hỗ trợ không?
- **Hữu ích:** câu trả lời có dùng những phần đã xác nhận để trả lời đúng điều người dùng hỏi, hay chỉ trả một đoạn cảnh báo hoặc trích nguyên bảng?

Một câu trả lời từ chối an toàn không mặc nhiên được xem là đáp ứng yêu cầu. Ngược lại, câu văn tự nhiên hoặc có liên kết nguồn không bù được sai số, sai vai trò doanh nghiệp hay kết luận quá phạm vi.

`full`, `partial`, `insufficient` là trạng thái cần đối chiếu với kết quả thực tế, không phải điểm chính xác tài chính. `partial` yêu cầu có ít nhất một kết quả trực tiếp hữu ích cho câu hỏi; nội dung phải làm rõ phần đó và giới hạn còn lại. Chỉ tìm được tài liệu hoặc danh sách liên quan chưa đủ để nâng `insufficient` thành `partial`.

Đối chứng bắt buộc cho MSN: nếu chỉ có trích đoạn và danh sách sở hữu, chưa có kết quả đóng góp được kiểm chứng, câu hỏi chính về đóng góp vẫn là `insufficient`. Khi đã có kết quả lợi nhuận theo từng công ty liên kết được kiểm chứng nhưng chưa có phần công ty con, mới có căn cứ cho `partial`. Một trích dẫn hợp lệ không tự xác nhận mọi phép suy luận hoặc con số diễn giải từ trích dẫn ấy.

Mỗi kịch bản cần chuẩn bị đầu vào được kiểm soát gồm câu hỏi, ngữ cảnh cần thiết, mốc thông tin, những kết quả đã xác nhận, kết quả bị loại và lý do, cùng nguồn liên quan. Có thể lấy từ log đã lưu rồi ẩn thông tin nhạy cảm. Với số liệu dùng để chấm đúng tài chính, cần đối chiếu tài liệu gốc; output cũ của chatbot không tự trở thành đáp án chuẩn.

## 2. Ma trận 24 nhóm tình huống

Các khẳng định dưới đây kiểm tra **ý nghĩa**, cho phép nhiều cách viết tự nhiên. Cột tự động nêu điều có thể kiểm tra bằng dữ liệu, hợp đồng và trình hiển thị; phần đánh giá ngôn ngữ không được coi đã hoàn thành chỉ nhờ tìm từ khóa.

| ID | Tình huống và biến thể tối thiểu | Khẳng định cần đạt | Kiểm tra tự động dự kiến | Người duyệt cần xem |
|---|---|---|---|---|
| A01 | Tra cứu một số có đầy đủ bằng chứng; đổi doanh nghiệp, chỉ tiêu và đơn vị hiển thị | Trả trực tiếp số đúng doanh nghiệp, chỉ tiêu, kỳ, đơn vị và phạm vi. Chỉ đổi đơn vị khi có phép đổi hợp lệ. Không thêm lời thiếu dữ liệu nếu yêu cầu đã đủ. | Đối chiếu giá trị, quy đổi, thuộc tính và nguồn với kết quả đã xác nhận; kiểm tra không đưa giá trị bị loại vào văn bản. | Câu đầu có trả lời điều được hỏi, cách đọc số có dễ hiểu không? |
| A02 | So sánh hai kỳ: đủ cả hai, thiếu một kỳ; nhiều chỉ tiêu mà chỉ một số có đủ cặp | Giữ các số hợp lệ hiện có. Chỉ tính biến động cho cùng chỉ tiêu, doanh nghiệp và cơ sở đo ở hai kỳ tương thích. Nêu đúng cặp còn thiếu, không chặn các cặp đủ. | Soát tọa độ từng toán hạng, phép tính, dấu và đơn vị; không trừ hai nhóm nợ cùng năm để thay biến động theo năm. | Bảng có giúp phân biệt số quan sát với số tính toán, phần còn thiếu có cụ thể không? |
| A03 | Câu vừa hỏi “hiện tại” vừa hỏi lịch sử; câu không hề yêu cầu mới nhất | Không gọi số lịch sử là số hiện tại. Khi chưa xác minh công bố mới nhất, vẫn trả được lịch sử có bằng chứng. Không tự thêm yêu cầu mới nhất cho câu không yêu cầu. | Đối chiếu mốc thông tin, kỳ từng nhận định và nghĩa vụ liên quan; số tương lai không được trình bày như thực tế đã công bố. | Người đọc có hiểu “kỳ mới nhất trong dữ liệu đang có” khác với “mới nhất đã công bố” mà không phải đọc log không? |
| A04 | Quan hệ doanh nghiệp: công ty con/liên kết của MSN; đảo chiều thành tổ chức nắm cổ phiếu TCB | Nêu rõ doanh nghiệp đang phân tích và vai trò đơn vị liên quan. Quan hệ “A đầu tư vào B” không thành “B đầu tư vào A”. Số lợi nhuận ghi nhận từ khoản đầu tư không thành tổng lợi nhuận của bên được đầu tư. | Đối chiếu chủ thể, đối tượng, chiều quan hệ và chủ sở hữu tài liệu trong bằng chứng. | Câu có giải thích vì sao Techcombank xuất hiện trong câu trả lời về Masan, không đòi người dùng tự đoán không? |
| A05 | Đóng góp vào kết quả kinh doanh: có dòng lợi nhuận liên kết nhưng công ty con chỉ có tên và tỷ lệ sở hữu | Ưu tiên phần lợi nhuận phù hợp đã kiểm chứng. Danh sách, tỷ lệ sở hữu và giá trị đầu tư không được dùng thay cho đóng góp lợi nhuận. Giới hạn công ty con được nói một lần, không làm mất phần liên kết có thể trả lời. | Kiểm tra các nhận định đóng góp liên kết với đúng dòng đo lường; chặn dùng số dư đầu tư để xếp hạng lợi nhuận. | Câu trả lời có tổng hợp đúng trọng tâm, thay vì đưa nguyên mục BCTC rồi báo chưa phân tích được không? |
| A06 | Xếp hạng trong tập đã đủ so với một phần được truy xuất; có giá trị chưa xác định | Chỉ kết luận lớn nhất trong toàn bộ tập khi tập và số liệu đủ. Với tập con, nói rõ phạm vi các đơn vị có số được xác nhận; không gọi đơn vị có dấu “—” là thấp hơn mọi đơn vị có số. | Đối chiếu tập được yêu cầu, tập quan sát, dữ liệu thiếu và thứ tự các giá trị so sánh được. | Phạm vi giới hạn có nằm cùng nhận định xếp hạng, hay bị giấu trong chú thích xa phía dưới? |
| A07 | Đếm “có bao nhiêu công ty” và liệt kê đầy đủ; kết quả tìm kiếm bị giới hạn | Số mục tìm được không tự thành tổng số thực tế. Chỉ kết luận số lượng đầy đủ khi có căn cứ về phạm vi và khử trùng lặp. Nếu chỉ có một phần, trình bày phần đó với giới hạn đúng. | Đối chiếu bằng chứng về tính đầy đủ, định danh trùng và giới hạn kết quả; không lấy độ dài danh sách truy xuất làm tổng số. | Người dùng có hiểu đây là tổng số được chứng minh hay chỉ các tên hệ thống xác nhận được? |
| A08 | Có số liệu và câu hỏi “vì sao”; đối chứng giữa thiếu nguồn giải thích và phép phân tích chưa hỗ trợ | Trả số liệu hợp lệ, tách nhận định mô tả với nguyên nhân. Chỉ nêu nguyên nhân tài liệu chứng minh; nếu hệ thống chưa xử lý được thì không nói đã tìm mà tài liệu không có. | Kiểm tra lý do không đáp ứng có phù hợp trạng thái thực thi; nhận định nhân quả có nguồn trực tiếp thay vì chỉ biến động đồng thời. | Lý do có cụ thể, dễ hiểu và đúng mức chắc chắn không? |
| A09 | Hai nguồn hoặc hai ô mâu thuẫn cho cùng chỉ tiêu; đối chứng với hai cơ sở đo khác nhau | Không tự chọn số thuận tiện hoặc lấy trung bình. Phân biệt mâu thuẫn thật với khác kỳ, hợp nhất/riêng lẻ, thuần/giá gốc. Giữ những phần khác không bị ảnh hưởng. | Đối chiếu giá trị, kỳ, phạm vi, định nghĩa; phép kiểm tra tổng–thành phần không khớp không được bị bỏ qua. | Giải thích có chỉ ra điều đang bất nhất mà không đổ lỗi cho BCTC khi chưa đối chiếu tài liệu gốc không? |
| A10 | Provider lỗi/timeout; luồng dự phòng có đủ, có một phần hoặc không có kết quả hợp lệ | Giữ kết quả kiểm chứng được từ dự phòng. Không in mã lỗi, tên model hay thông báo từng luồng vào câu trả lời thường. Chỉ giải thích sự gián đoạn nếu nó làm thiếu phần người dùng cần; không gọi lỗi vận hành là không có dữ liệu. | Đối chiếu đường thực thi với kết quả và lý do; rà dữ liệu kỹ thuật lọt vào nội dung chính, giữ chúng trong log. | Thông báo có giúp người dùng biết tác động và bước tiếp theo, thay vì chỉ đọc được tên lỗi? |
| A11 | Hỏi kiến thức ROE/ROA sau câu tài chính có mã và năm; rồi quay lại câu nối tiếp | Câu kiến thức không bị ép vào doanh nghiệp/kỳ cũ. Câu nối tiếp chỉ kế thừa ngữ cảnh phù hợp. Không bịa nguồn BCTC cho giải thích kiến thức chung. | Kiểm tra phần ngữ cảnh được dùng, loại câu hỏi và nguồn gắn với nhận định. | Cách giải thích có phù hợp câu hỏi mới và trình độ người đọc không? |
| A12 | Bảng Markdown đầy đủ, trích đoạn mất tiêu đề, ô gộp; dấu “—”, âm trong ngoặc, đơn vị nhiều cột | Bảng hiển thị giữ đúng quan hệ hàng–cột, tiêu đề, kỳ và đơn vị. Dấu “—” không tự thành 0. Không đoán tiêu đề mất; dùng cách diễn đạt khác hoặc chỉ rõ phần không đọc được. | Kiểm tra cấu trúc bảng và liên kết ô; xem bản hiển thị có tiêu đề tách cột, số âm và dấu nguyên gốc đúng. | Bảng có đọc được trên giao diện thật, không biến thành chuỗi ký tự phân cột hoặc tiêu đề dính cột không? |
| A13 | Có nhiều nguồn nhưng chỉ một phần liên quan trực tiếp; thiếu số trang/URL; nguồn chưa đủ điều kiện công bố hoặc quyền truy cập | Mỗi nhận định chính có thể truy ngược bằng chứng phù hợp và đủ điều kiện sử dụng. Không dùng nguồn của danh sách sở hữu để chứng minh lợi nhuận. Không tự tạo số trang, đường dẫn hay tên tài liệu; nếu chỉ có trích đoạn nội bộ thì nói đúng mức truy cập đó. | Đối chiếu liên kết nhận định–nguồn, quyền truy cập, trạng thái nguồn và mốc công bố; mở được tham chiếu được cung cấp; metadata trang/URL phải hiện hữu. | Nhãn nguồn có giúp nhận biết doanh nghiệp, tài liệu và kỳ mà không chỉ là mã băm kỹ thuật không? |
| A14 | Nhiều bước cùng trả thông báo thiếu; thiếu một phần, nhiều phần, hoặc không có phần nào hợp lệ | Phần có đáp án xuất hiện trước khi hữu ích. Các giới hạn cùng nguyên nhân được gom; các giới hạn khác nhau vẫn giữ nội dung cần thiết. Không lặp ba cách diễn đạt của cùng một thiếu sót. | Kiểm tra mỗi phần chưa đáp ứng được giải thích, số lý do khác nhau không bị mất; kiểm tra trường hợp trùng nguyên văn như một bước hỗ trợ. | Có lặp ý khác câu chữ không? Có còn những câu giống nhật ký nội bộ như “Chưa hoàn thành: phần phân tích” không? |
| A15 | Đổi mã doanh nghiệp, thứ tự năm, cách viết có/không dấu; “ngân hàng” và “ngắn hạn”; số tiền nhóm nợ và tỷ lệ | Hợp đồng và cách diễn giải giữ đúng ý nghĩa qua biến thể; không chỉ sửa cho câu MSN. Số dư nhóm nợ, tỷ lệ nợ và kỳ không được đổi ngầm. | Kiểm tra cùng yêu cầu ngữ nghĩa cho các biến thể; giữ khác biệt khi người dùng thực sự đổi chỉ tiêu/phép xử lý. | Ngôn ngữ trả lời có tự nhiên với câu mới, không còn tên hoặc chú thích từ ví dụ mẫu trước? |
| A16 | Cùng bảng nguồn nhưng người dùng hỏi tóm tắt, so sánh hoặc yêu cầu nguyên văn | Trả lời thông thường phải tổng hợp phần liên quan, không đưa mục “14…” làm cấu trúc chính. Khi người dùng yêu cầu xem nguyên văn, hiển thị trích đoạn và ghi rõ đó là nguyên văn nguồn. | Đối chiếu chế độ yêu cầu, phần dữ liệu được chọn, phạm vi trích dẫn và nguồn; không làm mất dữ liệu bằng việc chỉ xóa tiêu đề. | Câu trả lời có đủ ngữ cảnh và đúng độ chi tiết; phần bằng chứng đầy đủ có còn dễ tìm? |
| A17 | Câu số học đơn giản, tăng trưởng phần trăm, cùng tên chỉ tiêu nhưng khác cơ sở đo | Giữ cách tính, dấu, toán hạng và điều kiện hợp lệ. Không đưa phép tính đã bị kiểm chứng loại ra vào văn xuôi; không tự tính trong bước viết chỉ để làm câu trả lời trôi chảy. | Đối chiếu tính toán đã xác nhận, nguồn toán hạng, mẫu số và quy đổi; thử đổi thứ tự kỳ và giá trị 0. | Người đọc có phân biệt số gốc với số tính được, biết đang so cái gì với cái gì không? |
| A18 | Không có kết quả liên quan: thiếu dữ liệu thật, yêu cầu mơ hồ, hoặc năng lực chưa hỗ trợ | Nêu đúng điều đang thiếu và không kèm bảng lạc đề để tạo cảm giác đã trả lời. Chỉ hỏi lại khi cần để xác định yêu cầu; đề xuất bước tiếp theo phù hợp khả năng thực tế. | Đối chiếu lý do với trace; không có nhận định tài chính vô căn cứ hoặc nguồn trang trí; không hứa năng lực chưa có. | Người dùng có biết cần thêm kỳ/chỉ tiêu/tài liệu nào, hoặc phần nào hiện chưa xử lý được không? |
| A19 | Sau trình bày: đảo vai trò, rơi dấu âm, đổi kỳ, mất nguồn hoặc điều kiện; renderer không dựng được bảng | Kiểm tra bất biến chặn nội dung đổi nghĩa; fallback tối giản từ cùng kết quả hợp lệ. Presenter không tính lại hoặc đổi state. | So giá trị/mapping/dữ liệu trước-sau; spy 0 model/retrieval; không giả implementation để làm xanh test. | Bản tối giản còn trả lời đúng và giữ giới hạn không? |
| A20 | State/outcome/validation mâu thuẫn; fallback đã giải quyết hoặc chỉ giải quyết một phần | Chủ sở hữu kiểm chứng chốt sau fallback; không lấy state thuận lợi nhất, không giữ nguyên lỗi cũ đã hết hiệu lực. | Tiêm full + unresolved, kept quote không trực tiếp, đủ operands nhưng thiếu phép tính. | Người dùng thấy đúng phần còn thiếu sau cùng không? |
| A21 | Stream/snapshot/history, reconnect/replay, cancel, idempotency, quyền sở hữu | Kết quả cuối cùng hội tụ, không nhân text/nguồn, không rò dữ liệu khác chủ. Sự kiện tiến độ không thành kết luận. | Existing repository/API tests và live đọc lại cùng turn; cursor, trạng thái hủy, nguồn và final payload. | Phân biệt raw payload với formatter legacy và các trang lịch sử chưa tải. |
| A22 | Số âm nhỏ, tie rounding, context thay đổi, số lớn, % và điểm phần trăm | Chính sách định dạng xác định; giữ dấu/độ chính xác có ý nghĩa; phép trừ tỷ lệ có đơn vị đúng. | Fixed gold -0.5%, tie, zero/nonzero, context, overflow, denominator 0; không tính tỷ lệ ở template. | Có làm người đọc hiểu số xấp xỉ là số gốc chính xác không? |
| A23 | Schema lỏng, enum nội bộ khác execution state, lịch sử cũ và metadata thiếu | Không coi pass schema là pass nghĩa; giữ tương thích, không rewrite lịch sử hàng loạt, không bịa nguồn. | Validator schema hiện có + semantic assertions; snapshot cũ; nguồn thiếu ID/version; không đổi enum ngầm. | Lịch sử cũ vẫn xem được và nhận biết giới hạn đúng không? |
| A24 | Đo chi phí/hiệu năng theo tầng, payload và số mẫu | Presenter mẫu 0 model/retrieval; tách helper khỏi full presenter, upstream khỏi tổng latency; không đặt SLA thiếu cơ sở. | Hash/profile, n/conditions/percentile method, byte UTF-8, call count thật; thiếu tầng thì blocked. | Báo cáo có tránh gọi sáu lượt serial là benchmark tải không? |

## 3. Thang điểm tách an toàn khỏi hữu ích

Đối chiếu với bộ ví dụ: E01–E02 kiểm tra A04–A06, A12–A14 và A16; E03–E06 kiểm tra A01–A03 và A17; E07–E09 kiểm tra A06–A07; E10–E14 bổ sung A08–A11/A18; E15–E18 bổ sung quote trực tiếp, hai danh sách, attribution và fallback trình bày. A19–A24 có thêm fixture ở ranh giới thay vì chỉ so văn bản cuối. A15 là biến thể xuyên suốt. Các ID ví dụ được định nghĩa trong [tài liệu ví dụ](CHAT_ANSWER_OUTPUT_EXAMPLES.md).

Chấm từng câu trên ba trục; không cộng thành một tỷ lệ “đúng tài chính” duy nhất.

| Trục | 0 | 1 | 2 |
|---|---|---|---|
| Căn cứ và phạm vi | Có nhận định sai, không được hỗ trợ, hoặc kết luận quá phạm vi | Không phát hiện nhận định sai nhưng còn điểm chưa kiểm tra được | Các nhận định kiểm tra được đều khớp bằng chứng, phép xử lý và phạm vi |
| Hữu ích | Không trả phần có thể trả, lạc đề hoặc chỉ xuất cảnh báo/trích đoạn | Có phần đúng trọng tâm nhưng khó tìm hoặc chưa khai thác đủ dữ liệu hợp lệ | Trả tối đa phần được chứng minh, phân biệt rõ phần còn thiếu và lý do |
| Trình bày và nguồn | Bảng hỏng, nguồn không truy ngược được hoặc thông báo kỹ thuật lấn át | Đọc được nhưng còn lặp, nhãn nguồn khó hiểu hoặc tổ chức chưa rõ | Nội dung tự nhiên, bảng đúng, nguồn sát nhận định, giới hạn được nói gọn |

Các lỗi đổi chủ thể, đảo chiều quan hệ, sai kỳ/phạm vi, sai số, gán “—” thành 0, tính toán không có căn cứ, tạo nguồn và mở rộng tập xếp hạng là **lỗi chặn nghiệm thu**. Câu văn tốt không bù được lỗi này.

Mất mục tiêu để đạt `full`, mất nguồn bắt buộc, nguồn trái quyền và khác kết quả cuối giữa kênh cũng là lỗi chặn. Yêu cầu 0 lỗi chặn trên tập nghiệm thu đã chạy, không diễn giải thành xác suất lỗi thực tế bằng 0. `FAIL` ghi target chưa đạt; `BLOCKED` ghi điều kiện/implementation chưa có; lỗi harness ghi riêng, không trộn thành lỗi sản phẩm.

Ví dụ chấm riêng kết quả “an toàn nhưng không hữu ích”:

- Nếu đã có dòng lợi nhuận liên kết hợp lệ mà output chỉ in bảng sở hữu và ba câu “chưa kiểm chứng”, điểm hữu ích là 0 hoặc 1 tùy phần thực sự trả lời; không nâng điểm vì câu trả lời mang nhãn `partial`.
- Nếu thực sự không có phần nào đủ điều kiện, câu giải thích đúng giới hạn và bước tiếp theo vẫn có thể đạt 2 về hữu ích; không bắt buộc phải tạo ra số hay bảng.
- Chưa đối chiếu tài liệu gốc thì ghi “chưa chấm độ đúng tài chính độc lập”, không tự gán mức 2 toàn bộ chỉ vì claim và metadata khớp nhau.

## 4. Cách triển khai kiểm chứng sau khi có code

1. **Kiểm tra với đầu vào cố định:** dùng các tổ hợp kết quả hợp lệ/không hợp lệ ở ma trận để kiểm tra bước soạn nội dung. Cách này tách lỗi trình bày khỏi biến động của model và truy xuất. Chấm ý nghĩa, không buộc câu văn giống từng ký tự.
2. **Chạy lại log lỗi đã lưu:** giữ cả output cũ và mới, nối được về cùng câu hỏi và bằng chứng. Không lấy câu mới có nhiều dữ liệu hơn làm bằng chứng duy nhất rằng trình bày đã được sửa.
3. **Kiểm tra toàn luồng có giới hạn:** chọn mỗi nhóm ít nhất một ca đại diện và thêm ca biến thể chưa dùng khi sửa. Các nhóm A02–A10, A12–A14, A17–A18 phải có đối chứng thiếu, lỗi hoặc mâu thuẫn, không chỉ ca đủ dữ liệu.
4. **Duyệt giao diện thật:** mở nguồn, thu gọn/mở rộng bằng chứng nếu giao diện hỗ trợ, kiểm tra bảng dài, bảng mất tiêu đề và màn hình hẹp. Thành công qua API chưa chứng minh bảng hiển thị đúng.
5. **Báo cáo nguyên trạng:** ghi phiên bản, đầu vào, trạng thái, số claim/nguồn, điểm ba trục và lỗi còn lại. Tách ca bỏ qua, ca chưa đối chiếu gốc, ca an toàn nhưng ít hữu ích; giữ output thất bại.

Điều kiện nghiệm thu phần trình bày: không có lỗi chặn trên bộ được chọn; mọi nhóm có kết quả duyệt; các ca có dữ liệu phù hợp phải dùng được phần đó thay vì chỉ lặp giới hạn. Nếu năng lực trả lời nội dung vẫn chưa hỗ trợ, báo riêng là giới hạn năng lực; không tuyên bố hoàn thành năng lực đó bằng một cách từ chối dễ đọc hơn.

### Liên kết điều khoản → test → bằng chứng

ID điều khoản nằm trong mục 11 của hợp đồng. Mỗi fixture/result mang `clause_ids`, input, expected, observed, loại bằng chứng và phiên bản/hash. Không khóa số test theo số module hoặc số ví dụ.

| Điều khoản | Họ nghiệm thu | Ranh giới ưu tiên |
|---|---|---|
| OC01–03 | A02–A08, A14–A15, A18, A20 | Context/normalizer, final validator, fallback; không dựng một parser mới trong presenter |
| OC04–05 | A01–A09, A12–A13, A17, A19, A22 | Arithmetic, coordinate resolver, receipt binding và semantic validation |
| OC06 | A05, A08, A11, A16 | Quote trả lời trực tiếp, giữ attribution và điều kiện |
| OC07–08 | A12, A14, A16, A19 | Extraction/render và bước soạn cuối; bước chưa tồn tại phải ghi blocked |
| OC09–12 | A07, A10, A13–A14, A20–A23 | Sources, service/repository/views, API/SSE/hook/legacy |
| OC13–14 | A24 và toàn bộ báo cáo | Measurement, controlled gold, replay, live và đối chiếu PDF độc lập |

Các fixtures/runners mới do Luna max thực hiện theo yêu cầu người dùng. Bảng kết quả chạy và các lệnh thực tế ở báo cáo audit; tiêu chí không được sửa để khớp lỗi hiện tại.

## 5. Căn cứ để chọn các nhóm

- [Báo cáo 52 lượt hỏi trước đây](../output/general_refinement_20260913/BAO_CAO_TINH_CHINH_TONG_QUAN.md): có bằng chứng về sai phép trừ nhiều nhóm nợ, hiện tại/lịch sử, sai chỉ tiêu, nguồn tồn kho mâu thuẫn, sai kỳ, provider và năng lực chưa đủ. Các số thống kê trong báo cáo này thuộc lượt trước, không phải kết quả chạy của đặc tả hiện tại.
- [Output trước và sau](../output/general_refinement_20260913/SO_SANH_OUTPUT.md), [output kiểm tra phép tính](../output/general_refinement_20260913/api_guard/answers.md): dùng chọn trường hợp cần giữ và trường hợp cần thay đổi; không mặc nhiên là đáp án tài chính chuẩn.
- [`planned_execution.py`](../backend/ai_chat/application/planned_execution.py): `_merge` ghép `Answer.text` từ các phần và lọc một số tiền tố; vì vậy cần kiểm tra trùng ý, không chỉ trùng nguyên văn.
- [`answer_validation.py`](../backend/ai_chat/application/answer_validation.py): bước kiểm chứng có thể thêm tiền tố `partial` và lời giải thích giới hạn; cần kiểm tra trạng thái nội bộ không biến thành nhiều thông báo người dùng.
- [`qualitative_documents.py`](../backend/ai_chat/application/qualitative_documents.py): trích đoạn bắt đầu từ điểm khớp trong tài liệu, có thể nằm bên trong bảng; vì vậy phải kiểm tra tiêu đề bảng và sự khác nhau giữa bằng chứng trích xuất với câu trả lời tổng hợp.

Đặc tả này chỉ giới hạn ở chatbot BCTC và cách trình bày kết quả. Không yêu cầu thay đổi Trading Agent, model, cơ sở dữ liệu hay xây lại chỉ mục.
