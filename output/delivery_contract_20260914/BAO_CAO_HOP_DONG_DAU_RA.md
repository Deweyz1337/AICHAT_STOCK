# Áp dụng và nghiệm thu hợp đồng nội dung đầu ra

Ngày 14/09/2026. Phạm vi: chatbot BCTC, từ yêu cầu gốc tới nội dung được công bố. Tất cả thay đổi code và test trong đợt này được giao cho **Luna, mức suy luận max**. Code đã áp dụng vào chatbot local.

**Kết luận nghiệm thu tổng thể: chưa đạt.** Đã bổ sung hợp đồng thành phần, kiểm tra sau soạn, gộp fact có bằng chứng và sửa các lỗi trình bày đã tái hiện. Lượt kiểm tra chưa dùng khi sửa chỉ có **1/3 câu đạt trọn yêu cầu**; còn báo `partial` giả và mất yêu cầu diễn đạt số tham khảo. Những thất bại này được giữ như điều kiện chưa đạt, không được che bằng số lượng unit test hoặc tỷ lệ thành phần đã hiện.

## 1. Quan điểm về đánh giá được gửi

Tôi đồng ý với trọng tâm của đánh giá: hệ thống có thể tìm đúng số, tính đúng và có nguồn nhưng vẫn bỏ một yêu cầu khi soạn câu trả lời. Các kiểm tra trước đó tập trung vào tính nhất quán giữa những bước xử lý; chúng chưa đủ độc lập để chứng minh bản người dùng đọc đáp ứng câu hỏi gốc. Vì vậy, việc từng mô tả hai năng lực “giữ đúng yêu cầu” và “soạn đầy đủ, không lặp” là đã hoàn thiện vượt quá bằng chứng thực tế.

Có bốn điểm cần làm rõ khi áp dụng đánh giá:

1. Hai lượt cùng câu chữ chỉ so sánh được khi ngữ cảnh, bộ lọc thời điểm công bố và bằng chứng tương đương. Trong đợt này, runner có ngày cutoff đã tạo đầu vào khác UI không có cutoff. Đây không phải bằng chứng rằng cùng đầu vào luôn cho hai kết quả khác nhau.
2. Hợp đồng thành phần được triển khai trong phạm vi hữu hạn: kết quả, công thức, số đầu vào, nguồn và kiến thức riêng. Chưa có cơ sở nói mọi yêu cầu ngôn ngữ, định dạng hoặc nghiên cứu đã được hỗ trợ.
3. Không thêm vòng gọi model để “viết lại cho hay”. Chỉ soạn lại tối đa một lần khi quyết định công bố thay đổi và phải kiểm tra lại bản cuối. Lặp cùng dữ liệu qua một bộ soạn xác định không tự sửa được lỗi.
4. Bốn chỉ số được đề xuất cần bổ sung **partial giả**. Chỉ đo full sai có thể cho kết quả đẹp trong khi hệ thống trả đủ nội dung nhưng vẫn tuyên bố thiếu vì một bước phụ do planner tạo. Lượt chạy cuối đã chứng minh tình huống này. Đây là bổ sung cụ thể vào phương pháp nghiệm thu, không phải lý do bỏ bốn chỉ số ban đầu.

Những giới hạn này không cần thay kiến trúc nền hoặc chờ sửa dữ liệu nguồn. Các phần phù hợp đã được triển khai trong luồng hiện có.

## 2. Nguyên nhân đã xác nhận

| Hiện tượng | Nguyên nhân và bằng chứng | Mức kết luận |
|---|---|---|
| Q207 có kết quả 151,28% nhưng mất công thức | Công thức và toán hạng tồn tại trước bước soạn; output cũ không hiển thị. Hai cách phân rã kế hoạch còn tạo khác biệt hoàn thành giả | Xác nhận ở hai turn lịch sử và các replay đã ghi nhận |
| Q321 vẫn mất công thức ở bản ứng viên | Model tạo thêm mục tiêu tính toán/tài liệu không có chỉ tiêu. Thành phần đầu ra bị gán cho bước phụ thay vì phép tính thực tế | Xác nhận bằng raw plan, chuẩn hóa và lời đáp của lượt live mới |
| Q203 in hai lần cùng số doanh thu | R1/R2 biểu diễn `direct`/`observed` và kỳ khác hình thức, nhưng cùng ô và phiên bản nguồn | Xác nhận bằng receipt; gộp hiển thị không được gộp trạng thái hai nghĩa vụ |
| Q325 lỗi công bố khi chạy dự phòng | Bản trình bày tối giản trộn giới hạn của mục tiêu số vào nội dung kiến thức ROE; guard cuối chặn bản không còn giữ nguyên claim | Xác nhận bằng trace và test tái hiện; không sửa bằng bỏ guard |
| Q326 trả hai số thay vì tăng trưởng | Kế hoạch dùng `period_comparison` cho mệnh đề tăng trưởng; yêu cầu chênh lệch lợi nhuận gộp là mục tiêu riêng | Xác nhận ở lượt ứng viên. Sửa theo mệnh đề, giữ các phép tra cứu/xếp hạng/chênh lệch đã tường minh |
| Q327 có thêm thông báo thiếu chung | Metadata thẩm quyền chưa mang đủ loại giải trình; bộ soạn suy nguyên nhân từ lý do chung | Xác nhận. Hai phần thiếu kỳ và giải trình thực ra đã có trong output; bộ chấm cũ cũng cần được hiệu chỉnh cách đối chiếu |

Chi tiết các lượt ứng viên và những lỗi chưa xử lý nằm trong [đọc từng output](CANDIDATE_REVIEW.md). Những ca này đã được dùng để sửa, nên không còn là tập kiểm tra chưa từng được dùng khi tinh chỉnh.

## 3. Những thay đổi đã thực hiện

**Giữ yêu cầu theo từng mục tiêu.** Bổ sung `OutputRequirement` với loại thành phần, mục tiêu sở hữu và mệnh đề gốc. Công thức của một phép tính gắn vào phép tính ấy. Bước kiến thức hoặc tài liệu phụ chỉ chuyển thành hỗ trợ khi có căn cứ tương ứng; yêu cầu kiến thức thật, đánh giá nguồn riêng, mục tiêu khác doanh nghiệp hoặc có ngữ nghĩa định tính vẫn được giữ.

**Kiểm tra nội dung sau soạn.** Bộ kiểm tra độc lập đối chiếu kết quả, biểu thức, toán hạng, nguồn và mục tiêu. Nó không lấy hàm tạo câu chuẩn của composer làm đáp án. Thiếu công thức trong khi công thức đã được tính là lỗi giao nội dung, không phải thiếu dữ liệu. Trạng thái chỉ được công bố sau khi lớp thẩm quyền hiện có tiếp nhận kết quả kiểm tra này.

**Gộp số có căn cứ và giữ vai trò.** Danh tính tài chính và receipt cùng phiên bản/tọa độ được dùng để nhận diện một fact. Cùng giá trị không đủ để gộp. Lời đáp nói rõ khi một số chỉ làm tham khảo cho mục tiêu chưa hoàn thành. Các nghĩa vụ vẫn giữ trạng thái riêng dù cùng dùng một đoạn số liệu.

**Gộp giới hạn theo mục tiêu và phụ thuộc.** Hệ quả chung của cùng phần thất bại có thể được nói một lần. Thiếu kỳ, thiếu toán hạng trong kỳ đã xác định và thiếu giải trình doanh nghiệp vẫn được phân biệt. Bỏ cách suy “thiếu doanh nghiệp” thành “thiếu giải trình” khi người dùng không hỏi giải trình.

**Bảo vệ bản thực sự được lưu.** Text, các khối trình bày, trạng thái, thẩm quyền và kết quả kiểm tra sau soạn phải cùng phản ánh quyết định cuối. Nhánh dự phòng kiến thức–số liệu được sửa mà vẫn giữ guard. Lịch sử cũ giữ nội dung đã lưu; phải hỏi một lượt mới để kiểm tra code mới.

## 4. Kiến trúc thay đổi ở đâu?

```mermaid
flowchart TD
    Q[Câu hỏi và ngữ cảnh gốc] --> P[Kế hoạch và chuẩn hóa mục tiêu]
    P --> O[Thành phần đầu ra gắn đúng mục tiêu]
    O --> E[Coverage, R1/R2/R3 và kiểm chứng nguồn]
    E --> A[Thẩm quyền xác định mức đủ bằng chứng]
    A --> C[Bộ soạn tạo câu trả lời]
    C --> D[Kiểm tra thành phần trên bản đã soạn]
    D --> F[Thẩm quyền chốt trạng thái công bố]
    F --> G[Guard bản cuối, lưu, SSE và lịch sử]
```

Trước đây, trạng thái đã chốt trước soạn và guard chủ yếu bảo vệ quyết định đó. Hiện có thêm bước chứng minh nội dung sau soạn đã giao đủ phần được yêu cầu. **Đây là thay đổi hợp đồng giữa các bước và thời điểm chốt công bố**, không chỉ sửa parser hay giao diện. Composer vẫn không tự quyết định hoàn thành.

Giữ Qwen3.8-flash, PostgreSQL/pgvector, hybrid, embedding BGE-M3 và các nhánh truy xuất hiện có. Không thêm framework, agent sản phẩm, dịch vụ hay database. Không sửa PDF/MD/OCR, metadata corpus hay xây lại chỉ mục trong đợt này. Không chỉnh sửa Trading Agent.

## 5. Nghiệm thu

Code sản phẩm đã đóng băng trước lượt chạy cuối. Các loại bằng chứng được báo riêng: test có kiểm soát, replay kế hoạch đã lưu, lượt gọi model thật, kiểm tra UI, và đối chiếu snapshot/history/SSE. Test xanh hoặc dữ liệu nhất quán giữa các kênh không thay thế việc chấm đủ ý và không tự xác nhận số tài chính trong PDF.

| Kiểm tra | Kết quả và giới hạn |
|---|---|
| Toàn bộ `ai_chat` cùng năm nhóm kiểm tra tọa độ/chỉ tiêu trong `ai_knowledge` | **792 bài: 790 đạt, 2 bỏ qua**, không lỗi. Hai bài bỏ qua: kiểm tra cạnh tranh giao dịch yêu cầu PostgreSQL khi suite dùng SQLite; cấu hình Nginx production đã được lưu trữ ngoài đường dẫn test. [Log đầy đủ](tests_full_release_v2.log) |
| Hợp đồng schema | 14 schema, 5 P0 manifest, 1 skill catalog hợp lệ. [Log](schema_validation_final.log) |
| Bản đang phục vụ | Đối chiếu SHA-256 của sáu module điều phối/chuẩn hóa/soạn/kiểm tra đều khớp file hiện tại; không có lỗi cài observer. [Profile](traces_release/profile.json) |
| Dịch vụ và retrieval | Qwen3.8-flash; hybrid; index `vn-financial-reports-bge-m3-local-20260912-v1`; 140.306 chunk có embedding |
| Phạm vi bảo vệ | SHA-256 của **157 file Trading Agent không thay đổi** so với đầu đợt. Đối chiếu bảng HDC bằng công cụ chỉ đọc: không thay đổi ô/projection, không ghi database nguồn |

Trong quá trình tích hợp có bản mở rộng nhận diện phép xử lý làm hỏng 10 kiểm tra cũ. Bản đó đã bị thu hẹp và các kiểm tra cũ được chạy lại. Một kỳ vọng của test Q325 mới viết còn giả định ROE bị trộn vào chỉ tiêu doanh thu; test được sửa để xác nhận hai mục tiêu đã tách đúng. Không sửa test cũ để chấp nhận hành vi sai mới.

Xem [phương pháp và mẫu số](EVALUATION_METHOD.md) để phân biệt bằng chứng lịch sử, lượt mạng lỗi và lượt không có cutoff. Lượt ứng viên `11/12` thành phần chỉ tính trên ba ca đủ điều kiện chấm, không phải tỷ lệ thành công của cả sản phẩm.

Lượt `live_final` đầu tiên vẫn được giữ nguyên như một mốc trung gian: cả 10 câu xử lý xong, 3 full, 2 partial và 5 insufficient. Q321/Q322 đã có công thức, Q325 có cả ROE và tăng trưởng. Bộ chấm đạt 17/17 thành phần trên **bốn ca** Q321/Q322/Q325/Q327, không có full sai trên bốn ca đó; sáu ca còn lại được đọc riêng. Không có đối chứng distinct-fact trong mẫu live nên chỉ số gộp sai ở đây là **0/0, chưa đo được**, không phải đã chứng minh không gộp sai.

Lượt này còn phát hiện Q324 tạo mục tiêu tài liệu `action_types=[source]` cho yêu cầu “dẫn nguồn”, khiến hệ thống báo partial giả. Bản sửa sau đó chỉ nhận diện bước dẫn nguồn này là hỗ trợ khi có mệnh đề nguồn rõ ràng và mục tiêu tính toán tương ứng duy nhất; không hấp thụ việc đánh giá nguồn độc lập hoặc bước không có căn cứ. Vì có sửa sau lượt `live_final`, tên thư mục không được hiểu là nghiệm thu code cuối. Mốc sau sửa được ghi riêng, không ghi đè output cũ.

### Kết quả trên code cuối

| Tập | Kết quả quan sát | Ý nghĩa |
|---|---|---|
| [10 câu chẩn đoán chạy lại](live_final_v2/summary.json) | 10 xử lý xong: 2 full, 4 partial, 4 insufficient; một planner timeout | Không còn lỗi thực thi làm mất câu trả lời trong tập này. Các trạng thái không phải điểm đúng/sai |
| [Bộ chấm độc lập cho 10 câu](evaluation/live_final_v2/acceptance_live.md) | Bốn ca có chuẩn để chấm; sáu ca đọc ngữ nghĩa riêng. Máy chấm 16/17 thành phần, full sai 0/4, gộp nhầm 0/0 chưa đo được; cùng fact không lặp 1/1 ca kiểm tra | Q322 đủ nội dung nhưng sai trạng thái. Q327 có hai câu nói thiếu phép tính và giải trình, song câu thiếu phép tính không cụ thể về kỳ; bộ chấm báo thiếu một thành phần. Giữ số tự động và nhận xét thủ công riêng, không coi đó là hoàn toàn im lặng về phép so sánh |
| [Ba câu chưa dùng khi sửa](withheld_final/summary.json) | Cả ba xử lý xong: một full, hai partial; một planner timeout | Chỉ Q403 đạt trọn yêu cầu. Không sửa code dựa vào ba kết quả này |
| [Snapshot/history/SSE của 10 câu](channels_final/runtime_verification_report.md) và [ba câu riêng](channels_withheld/runtime_verification_report.md) | **13/13 nhất quán** giữa bản cuối, bản đã lưu và sự kiện đọc lại | Đây là kiểm tra các kênh giữ cùng nội dung/trạng thái, không chứng minh nội dung đó đã đáp ứng câu hỏi. So sánh baseline cũ và golden SSI margin không áp dụng cho các ID/câu hỏi của tập này |
| [Hỏi trực tiếp bằng UI sau cùng](UI_REVIEW.md) | Turn `1eb56775-8820-4497-af09-32d605df86d0`: full, có 151,28%, công thức, hai số đầu vào; mở được một tài liệu với hai vị trí trang 48 cho hai kỳ | Xác nhận một lượt UI mới trên bản hiện tại; không thay cho các biến thể đã trượt |

Ba câu chưa dùng khi sửa được đối chiếu với gold đã đóng băng:

[Bản đọc độc lập từng ca](FINAL_CASE_REVIEW.md) giữ riêng kết quả máy chấm và đánh giá thủ công. Ba câu kiểm tra riêng được chấm thủ công theo gold đã đóng băng; bộ chấm tự động không có mapping cho ba ID này nên không đưa chúng vào mẫu số số học của bộ 10 câu.

| Ca | Điều người dùng yêu cầu | Kết quả và quyết định |
|---|---|---|
| Q401 | Tăng trưởng HDC, thay hai số vào công thức, kết quả và nguồn | Có đủ nội dung số học nhưng vẫn partial kèm phần thiếu giả. **Trượt** |
| Q402 | Doanh thu DGW, nguồn đối chiếu, ghi rõ số tham khảo, không suy diễn tăng giảm | Không viết rõ số tham khảo như yêu cầu; còn chuyển phần nguồn thành việc chọn nguồn ưu tiên. **Trượt**. Không tự coi R1 và R2 của cùng ô tài liệu là hai tài liệu độc lập |
| Q403 | Tăng trưởng HDC với công thức/nguồn, sau đó giải thích ROE | Có cả hai mục tiêu, công thức, toán hạng và nguồn; full. **Đạt** |

### Điểm thất bại mới được chứng minh

Q322 và Q324 ở lượt cuối tạo các nhãn bước phụ khác lần trước: `source_citation`, hoặc `source_citation` cùng `methodology_explanation`. Bộ chuẩn hóa giữ chúng thành mục tiêu riêng, dù lời đáp chính đã giao nguồn/cách tính. Q401 kiểm tra riêng tiếp tục bộc lộ partial giả. Vì vậy, bản sửa đúng với những dạng kế hoạch đã tái hiện **chưa đủ ổn định trước cách đặt tên bước phụ khác của model**.

Q402 cho thấy một ranh giới khác: bộ soạn đã biết viết số tham khảo khi ledger gán vai trò tham khảo, nhưng yêu cầu “ghi rõ đây là số liệu tham khảo” trong câu gốc chưa được bảo toàn tới vai trò đó. Chỉ kiểm tra lời văn dựa trên ledger không phát hiện được ý đã mất trước ledger. Đây là điều kiện nghiệm thu chưa đạt của việc giữ yêu cầu, không phải lỗi OCR hay indexing.

## 6. Những điểm chưa thể coi là hoàn thiện

- Câu chỉ ghi “doanh thu” còn có thể khiến bộ quy tắc chọn `operating_revenue` còn model chọn `net_revenue`. Không ép hai chỉ tiêu thành một để đạt đáp án mẫu; cần xử lý riêng ngữ nghĩa chỉ tiêu và cách hỏi lại rõ ràng.
- Khi kế hoạch nhiều phép tính bị từ chối, compiler dự phòng còn có thể gom hai chỉ tiêu vào một mục tiêu và một phép xử lý. Q326 trong `live_final` gặp `SemanticPlanValidationError`, sau đó không trả được phép tăng trưởng dù các lượt đơn mục tiêu có số. Đây là giới hạn của phân rã mục tiêu ở luồng dự phòng, không phải bằng chứng rằng nguồn HDC thiếu doanh thu.
- Gộp fact số không đồng nghĩa đã gộp tốt mọi nội dung định tính. Lượt MSN yêu cầu danh sách công ty con đầy đủ còn cho thấy lặp thông tin xuyên R3/R2 và hạn chế bằng chứng tính đầy đủ.
- Một số câu SSI chưa có kết quả và lời giải thích thiếu còn chung. Chưa đủ căn cứ kết luận database không có tài liệu chỉ từ trạng thái `insufficient`.
- Bộ lọc “biết tại ngày nào” yêu cầu ngày công bố chính thức hợp lệ. Trace có cutoff cho thấy tìm đoạn/bảng trả rỗng và bộ chọn tọa độ báo `no_eligible_cells`; trace không ghi lý do loại từng tài liệu nên chưa thể phân biệt đầy đủ ngày công bố thiếu, sai định dạng hay sau cutoff. Ở lượt không cutoff, một chunk HDC có `official_published_at=null` nhưng bảng vẫn được chọn. Ngày kỳ báo cáo không thay thế được ngày công bố. Đợt này không sửa metadata nguồn để vượt qua bộ lọc.
- Không đối chiếu lại toàn bộ PDF hoặc sửa OCR/MD theo yêu cầu hoãn của người dùng. Số học đúng từ hai toán hạng không tự chứng minh hai toán hạng đã đúng với tài liệu gốc.

Các công việc tiếp theo nên dựa vào ba điều kiện chưa đạt trên, theo thứ tự:

1. **Chốt quyền tạo mục tiêu của planner.** Bước dẫn nguồn/cách tính phải đối chiếu thành phần đã yêu cầu của mục tiêu gốc; các nhãn model tự đặt không được tự tạo mục tiêu trực tiếp hoặc chi phối full/partial. Cần phân biệt rõ action nghiệp vụ với thành phần trình bày trong hợp đồng planner, thay vì tiếp tục thêm từng alias vào danh sách ngoại lệ.
2. **Giữ chỉ dẫn vai trò từ câu gốc.** Khi người dùng yêu cầu một số được trình bày như tham khảo, cần biểu diễn chỉ dẫn này trong hợp đồng đầu ra rồi kiểm tra chính câu văn; không chỉ suy vai trò từ việc đủ/thiếu dữ liệu.
3. **Tách nhiều mục tiêu trong compiler dự phòng và hoàn thiện tổng hợp định tính.** Phép tăng trưởng, chênh lệch và giải trình phải giữ riêng khi planner không dùng được. Với danh sách công ty, phải kiểm tra tên/thành viên và mức đầy đủ được giao, không lấy một câu “tài liệu có thông tin” làm thay thế.

Đây là các sửa hợp đồng và phân bổ trách nhiệm trong pipeline hiện tại. Chưa có bằng chứng cần thêm model, graph hay thay database. Đợt này không tiếp tục sửa theo ba câu riêng để giữ giá trị kiểm tra ngoài tập tinh chỉnh; chúng được ghi nhận là thất bại của bản đã chốt, và cần một tập câu riêng mới nếu dùng chúng cho đợt sửa tiếp theo.

## 7. Tài liệu và bằng chứng

- [Phạm vi và mức chắc chắn trước sửa](REVIEW_VA_PHAM_VI.md)
- [Review các rủi ro trong quá trình triển khai](REVIEW_IMPLEMENTATION.md)
- [Output ứng viên và chẩn đoán từng câu](CANDIDATE_REVIEW.md)
- [Phương pháp đánh giá và ý nghĩa mẫu số](EVALUATION_METHOD.md)
- [Đọc độc lập 10 câu cuối và ba câu chưa dùng khi sửa](FINAL_CASE_REVIEW.md)
- [Kiểm tra UI mới](UI_REVIEW.md)
- [Kiến trúc hiện tại](../../docs/CHATBOT_ARCHITECTURE_CURRENT.md)
- [Hợp đồng đầu ra](../../docs/CHAT_ANSWER_OUTPUT_CONTRACT.md)

Các thư mục lượt chạy lưu câu hỏi, request thực tế, output, sự kiện và ID turn để đối chiếu trace. File phiên truy cập cục bộ không thuộc nội dung báo cáo để chia sẻ.
