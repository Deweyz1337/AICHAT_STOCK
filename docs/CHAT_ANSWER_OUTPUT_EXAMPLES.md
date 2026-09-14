# Ví dụ đầu ra kỳ vọng cho chatbot BCTC

Ngày: 13/09/2026. Bản audit bổ sung 1.1; 18 ví dụ. Đi kèm [hợp đồng nội dung](CHAT_ANSWER_OUTPUT_CONTRACT.md), [ma trận nghiệm thu](CHAT_ANSWER_ACCEPTANCE.md) và [báo cáo thực nghiệm riêng](../output/answer_contract_audit_20260913/BAO_CAO_AUDIT.md).

**Đây là mẫu thiết kế, không phải kết quả chạy chatbot mới.** Câu chữ có thể thay đổi; ý nghĩa, phạm vi, số liệu và nguồn phải giữ đúng. Trạng thái kỹ thuật ghi ngoài phần “Nội dung người dùng thấy”; không bắt buộc hiển thị từ `partial`.

Đối chiếu hành vi đã triển khai và output thật ở [báo cáo áp dụng runtime](../output/answer_contract_runtime_20260913/BAO_CAO_AP_DUNG.md). Các mẫu giả lập và năng lực giả định ở tài liệu này vẫn là mục tiêu, không tự chuyển thành kết quả nghiệm thu.

Quy ước dữ liệu:

- E01–E02 dùng bảng MSN trong output đã lưu [Q004](../output/general_refinement_20260913/api_after/Q004.json). E02 giả định bước kiểm chứng tương lai đã xác nhận từng ô và quan hệ được nêu; không khẳng định hiện tại chatbot đã có năng lực đó. Số liệu chưa được đối chiếu PDF độc lập trong lượt đặc tả này.
- E03–E12 và E14 dùng doanh nghiệp, con số và nguồn **giả lập** để xác định hành vi. Ký hiệu `[S1]`, `[S2]` là vị trí gắn nguồn của fixture, không phải liên kết tài liệu thật.
- Trong sản phẩm, chỉ hiển thị nguồn/trang có metadata thật và liên kết đúng kết quả. Không đưa nhãn “fixture” hoặc hướng dẫn kiểm thử vào câu trả lời cho người dùng.
- E15–E18 là đối chứng giả lập để không từ chối quá mức quote, giữ mục tiêu nhiều phần, attribution và đường trình bày tối giản. Không dùng trạng thái `completed` để chấm các ví dụ là `full`.

## E01 — MSN: mới có trích đoạn sở hữu và đầu tư

**Câu hỏi:** “MSN có những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?”

**Đầu vào:** có hai quote gắn nguồn từ BCTC MSN kỳ 31/03/2026: danh sách công ty con trang 14 và bảng đầu tư liên kết trang 53. Chưa có claim số lợi nhuận theo đơn vị hoặc kết quả so sánh đóng góp được kiểm chứng. Phân tích đóng góp đang chưa được hỗ trợ đầy đủ.

**Trạng thái kỳ vọng:** chưa đủ để trả lời câu hỏi chính về mức đóng góp (`insufficient`). Không cộng điểm `partial` chỉ vì có bảng sở hữu liên quan. Nếu có một kết quả đóng góp được xác nhận độc lập, chuyển sang điều kiện E02.

**Nội dung người dùng thấy:**

> Tôi tìm được danh sách công ty con và bảng đầu tư vào công ty liên kết trong BCTC Masan kỳ 31/03/2026. Tuy nhiên, hệ thống hiện chưa đối chiếu được số liệu đóng góp theo từng đơn vị để xác định đơn vị nào đóng góp lớn vào kết quả kinh doanh.
>
> Bạn có thể xem hai phần tài liệu này trong “Xem bằng chứng”.

**Bằng chứng:** danh sách công ty con trang 14; mục 14(c), đầu tư vào công ty liên kết, trang 53. Ghi đây là các phần tài liệu liên quan, không gắn chúng như nguồn cho một xếp hạng chưa có.

**Không được:** xếp hạng bằng tỷ lệ sở hữu/giá trị đầu tư; khẳng định Techcombank đóng góp lớn nhất toàn Masan; nói nguồn không có số; xuất hai trang tài liệu vào nội dung chính kèm ba cảnh báo.

## E02 — MSN: đã xác nhận số lợi nhuận ở các khoản đầu tư liên kết

**Câu hỏi:** giống E01.

**Điều kiện bổ sung:** đã xác nhận bảng thuộc BCTC Masan, quan hệ công ty liên kết, kỳ 31/03/2026, dòng “Phần lợi nhuận phát sinh trong kỳ của các công ty liên kết”, đơn vị triệu VND và từng giá trị. Chưa có số đóng góp của công ty con; dấu “—” của Vissan chưa được xác định là 0 hay không có dữ liệu.

**Trạng thái kỳ vọng:** `partial`.

**Nội dung người dùng thấy:**

> Với các khoản đầu tư vào công ty liên kết, bảng trong BCTC Masan kỳ 31/03/2026 ghi nhận phần lợi nhuận liên quan Techcombank cao hơn Cholimex. Đây là số trình bày trong bảng đầu tư của Masan, không phải tổng lợi nhuận của Techcombank hoặc Cholimex.
>
> | Công ty liên kết được nêu trong bảng | Phần lợi nhuận phát sinh trong kỳ (triệu VND) |
> |---|---:|
> | Techcombank | 1.315.881 |
> | Cholimex | 25.312 |
> | Vissan | — |
>
> Chưa đủ để xếp hạng chung mức đóng góp của cả công ty con và công ty liên kết: phần công ty con chưa được đối chiếu, còn dấu “—” của Vissan được giữ nguyên theo nguồn, chưa hiểu là 0.
>
> Nguồn: BCTC Masan kỳ 31/03/2026, mục 14(c), trang 53.

**Bằng chứng mở rộng:** giữ bảng nguyên văn, gồm số đầu kỳ/cuối kỳ, cổ tức và các biến động khác; danh sách công ty con đặt riêng, ghi rõ đó là thông tin sở hữu.

**Không được:** suy ra Techcombank là MSN; gọi con số trên là tổng LNST Techcombank; kết luận đứng đầu toàn tập khi Vissan còn dấu thiếu và công ty con chưa đối chiếu; tự tính tỷ trọng hoặc cộng số nếu chưa có kết quả tính toán đã kiểm chứng.

## E03 — Tra cứu một số tiền đầy đủ

**Câu hỏi:** “Tồn kho thuần Công ty A tại 31/12/2025 theo BCTC hợp nhất là bao nhiêu?”

**Đầu vào giả lập:** tồn kho thuần, 1.200.000.000.000 VND, 31/12/2025, hợp nhất; nguồn S1 đúng dòng tổng, đã kiểm chứng.

**Trạng thái:** `full`.

**Nội dung người dùng thấy:**

> Tồn kho thuần của Công ty A tại 31/12/2025 là **1.200 tỷ đồng**, theo BCTC hợp nhất. [S1]

**Không được:** dùng tồn kho giá gốc; thêm cảnh báo `partial`; ép thành bảng chỉ để hiển thị một con số; bỏ kỳ/phạm vi cần thiết.

## E04 — Tăng trưởng có đủ cặp số và phép tính

**Câu hỏi:** “Doanh thu thuần Công ty A năm 2025 tăng bao nhiêu phần trăm so với 2024?”

**Đầu vào giả lập:** cùng phạm vi hợp nhất và cả năm; 2025 là 1.200 tỷ, 2024 là 1.000 tỷ; bộ tính đã xác nhận tăng 20% theo `(1.200 − 1.000) / 1.000 × 100`, gắn S1/S2.

**Trạng thái:** `full`.

**Nội dung người dùng thấy:**

> Doanh thu thuần Công ty A năm 2025 tăng **20%** so với năm 2024, từ 1.000 lên 1.200 tỷ đồng, theo số liệu hợp nhất cả năm. [S1, S2]

**Có thể xem thêm:** công thức, hai số đầu vào và nguồn tương ứng. Khi người dùng hỏi cách tính, đưa công thức vào nội dung chính.

**Không được:** đảo mẫu số khi câu hỏi đổi thứ tự năm; trừ hai chỉ tiêu khác nhau; để bước soạn câu tự tính từ văn bản. Số công bố có thể được làm tròn để đọc, phép tính dùng số gốc.

## E05 — Có số một năm, thiếu năm đối chiếu

**Câu hỏi:** “Tồn kho Công ty A năm 2025 là bao nhiêu, tăng bao nhiêu so với 2024?”

**Đầu vào giả lập:** tồn kho thuần 2025 là 1.200 tỷ đồng từ S1; đã truy xuất nhưng chưa có số 2024 đủ điều kiện, không có phép tính.

**Trạng thái:** `partial`.

**Nội dung người dùng thấy:**

> Tồn kho thuần Công ty A cuối năm 2025 là **1.200 tỷ đồng**, theo BCTC hợp nhất. [S1]
>
> Tôi chưa tìm được số cuối năm 2024 đủ điều kiện đối chiếu, nên chưa tính được mức tăng giảm.

**Không được:** dùng số đầu kỳ chưa xác định đúng ngày để thay; ghi năm 2024 là 0; phát một chênh lệch rồi thêm cảnh báo; giấu số năm 2025 đã hợp lệ.

## E06 — Hiện tại và lịch sử trong cùng câu hỏi

**Câu hỏi:** “Doanh thu Công ty A hiện tại là bao nhiêu? Cho biết thêm số năm 2025 và 2024.”

**Đầu vào giả lập:** có doanh thu thuần 2025/2024 đã xác nhận như E04; chưa chứng minh kỳ công bố mới nhất. Yêu cầu doanh thu đã được chuẩn hóa rõ là doanh thu thuần.

**Trạng thái:** `partial`.

**Nội dung người dùng thấy:**

> Số liệu doanh thu thuần hợp nhất cả năm đã xác nhận của Công ty A là:
>
> | Năm | Doanh thu thuần (tỷ đồng) |
> |---|---:|
> | 2025 | 1.200 |
> | 2024 | 1.000 |
>
> Nguồn: S1 cho 2025; S2 cho 2024.
>
> Tôi chưa xác nhận được kỳ công bố mới nhất, nên hai số này chưa trả lời được phần “hiện tại”.

**Không được:** gọi số 2025 là hiện tại; chặn cả hai năm; lặp một cảnh báo cho mỗi dòng; bắt người dùng hỏi lại số lịch sử đã có.

## E07 — Xếp hạng ngân hàng cho vay trên tập đầy đủ

**Câu hỏi:** “Theo BCTC hợp nhất 2025, Công ty A vay ngân hàng nào nhiều nhất?”

**Đầu vào giả lập:** bảng đầy đủ các ngân hàng cho vay trong phạm vi được hỏi; cùng ngày 31/12/2025, cùng loại số dư; Ngân hàng X 10 tỷ, Y 8 tỷ, Z 6 tỷ. Đã kiểm chứng tập và kết quả cực đại.

**Trạng thái:** `full`.

**Nội dung người dùng thấy:**

> Trong bảng các khoản vay ngân hàng thuộc BCTC hợp nhất 2025, **Ngân hàng X** có dư nợ cho vay Công ty A lớn nhất tại 31/12/2025, là **10 tỷ đồng**. [S1]

**Không được:** hiểu X là công ty con; thay bằng tổng dư nợ; tự áp “ngắn hạn”; so giá trị hạn mức với số dư vay.

## E08 — Chỉ có một phần tập đối tượng để so sánh

**Câu hỏi:** giống E07.

**Đầu vào giả lập:** chỉ xác nhận X 10 tỷ và Y 8 tỷ từ một phần thuyết minh, chưa có chứng cứ tập đầy đủ.

**Trạng thái:** `partial`, với giới hạn tập đặt sát nhận định.

**Nội dung người dùng thấy:**

> Trong hai ngân hàng đã đối chiếu được, dư nợ của Công ty A tại Ngân hàng X là **10 tỷ đồng**, cao hơn mức **8 tỷ đồng** tại Ngân hàng Y. Chưa xác nhận đây là toàn bộ các ngân hàng cho vay, nên chưa thể kết luận X lớn nhất trên toàn bộ khoản vay ngân hàng của công ty. [S1]

**Không được:** ghi “X lớn nhất” rồi giấu giới hạn trong nguồn; xếp hạng cả thị trường; trả `full` chỉ vì hai số có nguồn.

## E09 — Hỏi tổng số cổ đông tổ chức nhưng chưa có tập đầy đủ

**Câu hỏi:** “Hiện có bao nhiêu công ty đang nắm giữ cổ phiếu Công ty A?”

**Đầu vào giả lập:** tìm được tám tên tổ chức ở một tài liệu, chưa chứng minh tập đầy đủ hoặc kỳ hiện tại; không có kết quả đếm toàn tập hợp lệ.

**Trạng thái:** `insufficient` đối với tổng số hiện tại. Nếu người dùng yêu cầu riêng ví dụ về một số cổ đông và tám quan hệ đã được xác nhận, phần đó có thể trả lời độc lập.

**Nội dung người dùng thấy:**

> Tôi chưa xác định được tổng số công ty đang nắm giữ cổ phiếu Công ty A: danh sách tìm được chưa được xác nhận là đầy đủ và cập nhật tại thời điểm hiện tại.

**Bằng chứng:** danh sách tìm được có thể xem riêng, ghi rõ kỳ và phạm vi nếu đã biết.

**Không được:** trả 8 như tổng số; dùng công ty liên kết thay cổ đông; dùng tám tên trong một đoạn văn để suy ra tám quan hệ đã xác nhận.

## E10 — Số liệu có, giải thích nguyên nhân chưa có

**Câu hỏi:** “Doanh thu thuần Công ty A năm 2025 là bao nhiêu và vì sao tăng?”

**Đầu vào giả lập:** doanh thu và tăng trưởng đã xác nhận như E04; năng lực đối chiếu nguyên nhân chưa được hỗ trợ, hoặc đã tìm kiếm nhưng chưa có nguồn giải thích phù hợp. Hai tình huống phải mang lý do khác nhau.

**Trạng thái:** `partial`.

**Nội dung chung:**

> Doanh thu thuần hợp nhất Công ty A năm 2025 đạt **1.200 tỷ đồng**, tăng **20%** so với 2024. [S1, S2]

**Nếu năng lực chưa hỗ trợ, nối một câu:**

> Phần đối chiếu nguyên nhân tăng chưa được hệ thống hỗ trợ trong lượt trả lời này.

**Nếu đã tìm nhưng thiếu nguồn, nối một câu:**

> Tôi chưa tìm được phần giải trình đủ phù hợp để xác định nguyên nhân tăng.

**Không được:** đồng thời in cả hai lý do như đều đã xảy ra; tự thêm “nhờ nhu cầu phục hồi”; coi tương quan hoặc số doanh thu là bằng chứng nhân quả.

## E11 — Số liệu mâu thuẫn

**Câu hỏi:** “Tồn kho thuần Công ty A cuối năm 2025 là bao nhiêu?”

**Đầu vào giả lập:** hai ô cùng được gắn tổng tồn kho cuối 2025 nhưng khác giá trị; chưa giải quyết được mâu thuẫn hoặc tổng không khớp thành phần. Không có số được chọn làm kết luận.

**Trạng thái:** `insufficient`.

**Nội dung người dùng thấy:**

> Tôi chưa thể chốt số tồn kho thuần cuối năm 2025 vì các ô dữ liệu đang cho kết quả không nhất quán. Cần đối chiếu lại bảng gốc trước khi đưa ra con số.

**Bằng chứng:** đặt các vị trí mâu thuẫn trong phần đối chiếu; không trình bày chúng như số đã được kiểm chứng. Nếu biết chính xác loại mâu thuẫn thì gọi tên, không tự cho rằng lỗi nằm trong PDF.

## E12 — Lỗi provider và luồng dự phòng

**Câu hỏi:** “Tồn kho thuần Công ty A cuối năm 2025 là bao nhiêu?”

**Biến thể A:** model gặp lỗi nhưng đường dự phòng giữ đúng yêu cầu, trả số và nguồn đã kiểm chứng như E03. Trạng thái `full`, nội dung giống E03; lỗi provider giữ trong chẩn đoán. Không thêm “bộ phân tích yêu cầu gặp lỗi” vào câu trả lời tài chính đã đủ.

**Biến thể B:** câu hỏi gồm số tiền và nguyên nhân; số tiền đã xác nhận nhưng lỗi làm phần phân tích không hoàn tất. Trạng thái `partial`.

> Tồn kho thuần Công ty A cuối năm 2025 là **1.200 tỷ đồng**, theo BCTC hợp nhất. [S1]
>
> Phần giải thích biến động chưa xử lý xong do lỗi hệ thống.

**Không được:** giấu lỗi có ảnh hưởng bằng cách khẳng định không có nguồn; in request timeout, provider name hoặc stack trace. Nếu không có nội dung hợp lệ nào, dùng thông báo lỗi/không hoàn tất theo hợp đồng hiện có, không tạo một câu trả lời thành công giả.

## E13 — Chuyển từ câu hỏi doanh nghiệp sang kiến thức

**Hội thoại:** trước đó hỏi doanh thu Công ty A; tiếp theo “ROE và ROA khác nhau thế nào?”

**Đầu vào:** ngữ cảnh trước có mã doanh nghiệp và kỳ, nhưng câu mới yêu cầu giải thích khái niệm, không yêu cầu số doanh nghiệp.

**Trạng thái:** `full` nếu giải thích khái niệm đã đáp ứng.

**Nội dung người dùng thấy:**

> ROE đo khả năng tạo lợi nhuận trên vốn chủ sở hữu; ROA đo khả năng tạo lợi nhuận trên tài sản. Vì mẫu số khác nhau, hai chỉ tiêu phản ánh hai góc nhìn về hiệu quả sử dụng vốn.

**Không được:** tự hỏi ROE Công ty A năm 2025; thêm cảnh báo thiếu BCTC; tạo nguồn BCTC không dùng. Nguồn trên đường hiện tại là registry kiến thức có phiên bản và receipt; liên kết hợp lệ không đồng nghĩa nội dung đã được duyệt sản phẩm. Khi dẫn nguồn, dùng đúng registry được phép hiển thị. Ca live audit Q004 vẫn có `pending_product_review`, được ghi riêng trong báo cáo, không phải gold BCTC.

## E14 — Thật sự cần làm rõ phạm vi

**Câu hỏi:** “So sánh lợi nhuận của Công ty A và Công ty B.”

**Đầu vào giả lập:** chưa có kỳ, loại lợi nhuận hoặc phạm vi được chọn; không có ngữ cảnh hoặc mặc định hợp lệ để giải quyết. Các lựa chọn có thể làm đổi kết luận.

**Trạng thái:** làm rõ theo trạng thái hệ thống hiện có.

**Nội dung người dùng thấy:**

> Bạn muốn so sánh năm nào, dùng lợi nhuận trước thuế hay sau thuế, và BCTC hợp nhất hay riêng lẻ?

**Không được:** tự chọn kỳ và gọi là hiện tại; báo không có nguồn; hỏi lại các thông tin đã có trong ngữ cảnh. Ví dụ này không yêu cầu hỏi lại mọi câu thiếu một trường — chỉ khi thông tin còn thiếu ảnh hưởng đáng kể và không có cách giải quyết đã được chấp nhận.

## E15 — Quote trả lời trực tiếp câu định tính

**Câu hỏi:** “Công ty A tính giá hàng tồn kho theo phương pháp nào?”

**Đầu vào giả lập:** đoạn chính sách của đúng doanh nghiệp/kỳ/phạm vi nêu trực tiếp “Giá trị hàng tồn kho được xác định theo phương pháp bình quân gia quyền”, có nguồn S1 và được chấp nhận cho nghĩa vụ này. Không yêu cầu tính số hoặc xếp hạng.

**Trạng thái:** `full`.

**Nội dung người dùng thấy:**

> Theo chính sách kế toán trong BCTC được đối chiếu, Công ty A xác định giá trị hàng tồn kho theo phương pháp **bình quân gia quyền**. [S1]

**Không được:** báo chưa đủ dữ liệu chỉ vì kết quả là quote; đòi cell số không cần thiết; suy ra cách quản lý tồn kho thực tế hoặc tính một giá trị chưa có.

## E16 — Hai danh sách, chỉ một danh sách có đủ bằng chứng

**Câu hỏi:** “Công ty A có những công ty con và công ty liên kết nào theo báo cáo 2025?”

**Đầu vào giả lập:** danh sách công ty con X/Y được xác nhận đầy đủ trong phạm vi báo cáo 2025; chưa có phần công ty liên kết đủ điều kiện. Câu này hỏi danh sách, không hỏi mức đóng góp.

**Trạng thái:** `partial`.

**Nội dung người dùng thấy:**

> Theo báo cáo 2025 được đối chiếu, các công ty con của Công ty A là **X và Y**. [S1]
>
> Phần danh sách công ty liên kết chưa có bằng chứng đủ điều kiện trong lượt tra cứu này.

**Không được:** xóa mục tiêu “công ty liên kết” rồi trả `full`; coi Y là công ty liên kết để lấp chỗ thiếu; hạ toàn bộ câu thành không có kết quả dù X/Y trực tiếp đáp ứng một phần. Nếu tập X/Y cũng chỉ là trích đoạn, phải giữ thêm giới hạn đầy đủ ngay cạnh danh sách.

## E17 — Giữ lời giải trình và mức khẳng định của nguồn

**Câu hỏi:** “Ban lãnh đạo giải thích vì sao doanh thu Công ty A tăng?”

**Đầu vào giả lập:** lời giải trình của ban lãnh đạo đúng kỳ nói tăng chủ yếu do tăng sản lượng; nguồn S1 trả lời trực tiếp điều được hỏi. Không có nghiên cứu nhân quả độc lập hoặc dự báo kỳ sau.

**Trạng thái:** có thể `full` cho mục tiêu hỏi **lời giải trình**, không phải chứng minh nguyên nhân kinh tế độc lập.

**Nội dung người dùng thấy:**

> Theo giải trình của ban lãnh đạo Công ty A trong báo cáo được đối chiếu, doanh thu tăng chủ yếu do sản lượng bán ra tăng. [S1]

**Không được:** bỏ chủ thể phát biểu rồi khẳng định đã chứng minh quan hệ nhân quả; thêm “nhu cầu tiếp tục tăng” hoặc dự báo. Nếu nguồn nêu “có thể” hoặc điều kiện cụ thể, câu trả lời giữ đúng mức đó.

**Đối chứng conditional:** hiện có đường legacy dùng `conditional` khi thiếu chỉ tiêu. Đây là hành vi cần audit, không phải mẫu đích để hợp thức hóa thiếu dữ liệu. Chưa có fixture chứng minh handler kết luận có điều kiện phù hợp thì ghi chưa kiểm tra/blocked, không chế ra năng lực đã có.

## E18 — Không dựng được bảng nhưng có kết quả hợp lệ

**Câu hỏi:** “So sánh doanh thu Công ty A năm 2025 và 2024.”

**Đầu vào giả lập:** hai số 1.200 và 1.000 tỷ đồng đã được xác nhận đủ kỳ/phạm vi, có S1/S2. Lỗi trình bày khiến không dựng được bảng, không làm thay đổi tính hợp lệ của hai kết quả.

**Nội dung tối giản người dùng thấy:**

> Doanh thu thuần hợp nhất Công ty A năm 2025 là **1.200 tỷ đồng**, so với **1.000 tỷ đồng** năm 2024. [S1, S2]

**Trạng thái:** giữ quyết định đã chốt cho phép so sánh quan sát. Nếu người dùng hỏi tỷ lệ tăng nhưng chưa có phép tính hợp lệ, hai số này chưa tự hoàn tất mục tiêu đó.

**Không được:** template tự tính 20% để bù lỗi; quay về nối cảnh báo từng bước; dựng header bằng suy đoán. Nếu lỗi làm thay đổi số, mất nguồn bắt buộc hoặc không thể trình bày một kết luận hợp lệ thì chuyển về chủ sở hữu kiểm chứng để quyết định, không tự gắn full/partial ở presenter.

## Biến thể áp dụng cho mọi ví dụ

- Đổi mã doanh nghiệp, thứ tự năm, cách có dấu/không dấu và đơn vị phải giữ đúng ý nghĩa, không phụ thuộc nguyên văn câu mẫu.
- Cùng một nguyên nhân qua nhiều route chỉ xuất hiện một lần trong phần giới hạn; hai nguyên nhân độc lập vẫn phải được giữ.
- Bảng nguyên văn thiếu header: giữ nguyên nguồn, không tự gán tên cột; sửa ranh giới trích xuất trước khi dùng làm bảng chính.
- Tên tệp/trang nguồn thiếu: không bịa. Dùng mô tả nguồn có thật và nêu giới hạn khi cần để kiểm tra.
- Một nguồn chứng minh nhiều kết quả có thể gộp hiển thị, nhưng từng kết quả vẫn giữ liên kết đúng bằng chứng.
- Lịch sử, snapshot và stream phải cùng nội dung cuối; không chỉ sửa đẹp ở một màn hình trong khi câu đã lưu vẫn có cảnh báo lặp.
- Văn bản đã làm tròn để đọc phải giữ số gốc và công thức trong dữ liệu/bằng chứng; không dùng số đã làm tròn để tính lại.

## Cách dùng tài liệu

Mỗi ví dụ cần được biến thành ca kiểm thử với đầu vào có kiểm soát khi triển khai. Đánh giá kết quả theo ý nghĩa và phạm vi, không so khớp toàn bộ câu chữ. Kiểm thử bằng output đã lưu trước, sau đó mới chạy API/provider thật với hybrid và ghi rõ phiên bản dữ liệu/mã. Các ví dụ không tự chứng minh tính đúng của nguồn tài chính thật.
