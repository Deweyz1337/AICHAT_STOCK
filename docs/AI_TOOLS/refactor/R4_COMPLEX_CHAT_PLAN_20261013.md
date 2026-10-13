# Thiết kế R4 trả lời câu hỏi phức tạp trong Chat

Ngày 13/10/2026, Asia/Saigon. Phạm vi của bản này là thiết kế, chưa coding, chưa gọi API và chưa kiểm thử triển khai mới.

R4 giúp Chat trả lời câu hỏi cần nhiều bước, nhiều loại bằng chứng hoặc cần tổng hợp và phản biện. Người dùng đặt câu hỏi trong Chat và nhận câu trả lời tại chính lượt đó. R4 chọn dữ liệu từ R1, tài liệu từ R2 và quan hệ từ R3 khi câu hỏi cần; không bắt buộc dùng cả ba.

Yêu cầu trực tiếp mới nhất thay thế hướng công bố báo cáo độc lập trong plan ngày 05/10. Bỏ sản phẩm báo cáo riêng, trình xem báo cáo riêng, export báo cáo và bước gắn báo cáo riêng vào lịch sử Chat. Lịch sử chỉ giữ câu hỏi và câu trả lời của Chat cùng trạng thái và nguồn có quyền đọc. Hồ sơ thực thi và bằng chứng nội bộ vẫn cần để kiểm chứng, phục hồi và đối soát; chúng không trở thành một sản phẩm báo cáo.

## Luồng xử lý

```mermaid
flowchart TD
    Q[Người dùng hỏi trong Chat] --> N[Xác định mục tiêu và phạm vi]
    N --> A{Thông tin thiết yếu đã rõ?}
    A -->|Chưa| C[Hỏi lại trong Chat]
    A -->|Rồi| R{Có cần tổng hợp nhiều bước?}
    R -->|Không| S[Tuyến R1 hoặc R2 hoặc R3 hiện có]
    R -->|Có| P[R4 lập kế hoạch hữu hạn]
    P --> F1[R1 lấy dữ kiện và tính toán]
    P --> F2[R2 lấy tài liệu và trích đoạn]
    P --> F3[R3 lấy quan hệ được phép]
    F1 --> E[Kiểm bằng chứng và ghi phần thiếu]
    F2 --> E
    F3 --> E
    E --> G{Đủ căn cứ cho tổng hợp?}
    G -->|Không| M[Trả phần có căn cứ hoặc nêu chưa đủ dữ liệu]
    G -->|Có| L[Model tổng hợp câu trả lời có cấu trúc]
    L --> V[Kiểm nhận định số liệu nguồn và quyền]
    V --> O[Trả lời tại chính lượt Chat]
    M --> O
    S --> O
    O --> H[Lịch sử Chat và câu hỏi tiếp nối]
```

Các nhánh nguồn trong sơ đồ chỉ được chọn khi cần. Sơ đồ không yêu cầu chạy song song; thứ tự theo phụ thuộc, chẳng hạn lấy số liệu rồi tìm thuyết minh giải thích biến động.

## Phần cần API

| Công việc | Cần API model | Phụ thuộc khác |
| --- | --- | --- |
| Phân loại câu hỏi và lập kế hoạch bằng quy tắc trong bản đầu | Không | Bộ chuẩn hóa, danh mục yêu cầu và khả năng của từng nguồn |
| R1 lấy số liệu và tính toán | Không cần API model riêng của R4 | Kho số liệu hoặc API dữ liệu đã được cấu hình và cấp quyền |
| R2 lấy trích đoạn và kiểm vị trí nguồn | Không cần API tổng hợp R4 | Tài liệu, chỉ mục và quyền đọc; embedding/query reranker nếu đường R2 được chọn dùng dịch vụ ngoài vẫn là phụ thuộc riêng |
| R3 lấy quan hệ và kiểm coverage | Không | Graph release, phạm vi quan hệ và quyền nguồn phù hợp |
| Ghép bằng chứng, kiểm kỳ, đơn vị, phép tính, quyền và citation | Không | Kết quả nguồn có provenance và hợp đồng tương thích |
| Viết câu trả lời phân tích linh hoạt cho câu hỏi phức tạp | Có khi dùng model ngoài | Nguồn được phép gửi tới provider, ngân sách, adapter và hợp đồng đầu ra mới |
| Kiểm hình dạng đầu ra và binding bằng chứng bằng mã | Không | Validator; kiểm này không tự chứng minh toàn bộ ngữ nghĩa lập luận |
| Kiểm chất lượng AI, usage, chi phí và độ trễ thật | Có | Bộ đáp án được review, tập giữ riêng và phép đo provider thật |
| Giao diện, lịch sử, hủy, phục hồi và test mock | Không | Môi trường test cô lập; kiểm đồng thời cần môi trường DB/queue phù hợp |

API model và quyền truy cập nguồn là hai điều kiện khác nhau. Có key model không sửa được nguồn thiếu, graph chưa được công bố hoặc tài liệu không được phép sử dụng. Không giả định toàn bộ R1–R3 không có dịch vụ ngoài chỉ vì phần tổng hợp R4 chưa gọi API.

Khi mở kiểm model thật, cần provider, HTTPS base URL, model, API kind tương thích, API key riêng cho R4 và giới hạn lượt gọi/token/thời gian/ngân sách test. Key được cấu hình riêng, không đưa vào câu hỏi hay tài liệu plan. Quyền external_processing phải cho phép gửi các trích đoạn được chọn ra provider. Nếu chọn model local thì thay API ngoài bằng dịch vụ inference local được cấu hình; chất lượng vẫn phải kiểm bằng model thật.

Chưa có API, có thể thiết kế và sau này build luồng bằng mock hoặc template dữ kiện. Mock/template không được trình bày như câu trả lời phân tích AI đã nghiệm thu.

## Khi nào dùng R4

R4 xử lý độ phức tạp của nhiệm vụ, không xử lý thiếu dữ liệu bằng cách đoán. Câu hỏi dài chưa chắc cần R4; nhiều yêu cầu lookup có thể được tuyến Chat hiện tại đáp ứng bằng một kế hoạch R1–R3. Chỉ chuyển sang R4 khi cần tổng hợp, giải thích có bằng chứng, rà soát luận điểm, phản biện hoặc phối hợp phụ thuộc giữa nhiều yêu cầu.

| Ví dụ câu hỏi | Tuyến dự kiến | Vì sao |
| --- | --- | --- |
| Doanh thu của doanh nghiệp A năm 2025 là bao nhiêu? | R1 | Một dữ kiện, nếu nguồn phù hợp |
| Thuyết minh giải thích khoản phải thu này thế nào? | R2 | Một nội dung tài liệu |
| A có quan hệ gì với B tại thời điểm được hỏi? | R3 | Một truy vấn quan hệ trong phạm vi hỗ trợ |
| Vì sao lợi nhuận tăng nhưng dòng tiền giảm, yếu tố nào đã được tài liệu xác nhận? | R4 dùng R1 và R2 | Cần đối chiếu số liệu, thuyết minh và các cách giải thích |
| So sánh chất lượng tăng trưởng của A và B qua hai năm, nêu mặt mạnh và phản biện | R4 dùng R1 và R2 | Nhiều trục dữ kiện và tổng hợp có điều kiện |
| Quan hệ với bên liên quan có đi cùng biến động phải thu không, bằng chứng nói gì? | R4 có thể dùng R1 và R2 và R3 | Cần kiểm quan hệ, số liệu, thời điểm và phần chưa đủ căn cứ |

Các ví dụ xác định hành vi thiết kế, không chứng nhận dữ liệu hiện có đủ để trả lời. Có biến động cùng lúc hoặc một cạnh graph không đủ chứng minh nhân quả.

Bản đầu nhận câu hỏi tự nhiên trong phạm vi phân tích dữ kiện và tài liệu đã công bố. Nó không bị khóa vào năm chỉ tiêu của UI chuẩn bị nguồn cũ. Việc mở rộng câu hỏi vẫn cần danh mục thao tác hữu hạn; không nhận script, danh sách tool tùy ý hoặc nhiệm vụ không giới hạn. Tin hiện hành, dự báo và triển vọng giữ gate riêng; tên R4 mới không tự bật các capability đó.

## Một lượt Chat đi qua R4

1. **Hiểu câu hỏi và ngữ cảnh.** Lấy câu hỏi, doanh nghiệp, kỳ, phạm vi, ngày giới hạn thông tin và các phần người dùng muốn nhận. Câu hỏi tiếp nối kế thừa ý định được xác nhận; không kế thừa một nhận định cũ như dữ kiện đã đúng. Nếu một thông tin thiết yếu mơ hồ và làm đổi nghĩa, hỏi lại trước phần phụ thuộc.
2. **Quyết định tuyến.** Dùng nguồn trực tiếp nếu đủ. Nếu cần R4, tạo các yêu cầu nhỏ có mã, nguồn phù hợp, phụ thuộc và tiêu chí đủ bằng chứng. R4 không gọi lặp toàn bộ ChatService cho mỗi yêu cầu.
3. **Kiểm quyền và giới hạn.** Máy chủ xác định tài khoản, quyền nguồn và ngân sách. Mặc định tính năng tắt cho tới khi đủ điều kiện triển khai. Bản đầu yêu cầu tài khoản đã xác thực; Chat guest không tự được quyền dùng R4.
4. **Lấy dữ kiện qua các port.** R1 trả dữ kiện/operand, R2 trả trích đoạn, R3 trả quan hệ. Bước nguồn dùng phiên bản nguồn và snapshot phù hợp; nguồn cấm không được đưa vào context model. Dữ liệu structured ưu tiên khi cần tính số; văn bản chỉ được dùng sau bước xác thực tương ứng.
5. **Kiểm và đóng tập bằng chứng.** Giữ kết quả đúng thực thể, kỳ, đơn vị, phạm vi và quyền. Hai nguồn khác số phải được đối chiếu; không chọn số theo thứ tự. Ghi rõ thiếu nguồn, không đủ coverage, nguồn cấm, thời gian chưa hỗ trợ hoặc lỗi phụ thuộc. Mỗi yêu cầu có kết quả hoặc gap riêng.
6. **Tổng hợp có giới hạn.** Một lần gọi model tạo các phần trả lời và nhận định có cấu trúc từ tập bằng chứng đã đóng. Phân biệt dữ kiện được nguồn nói, phép tính đã kiểm và diễn giải của AI. Model chỉ dùng ID bằng chứng/giá trị được cấp; không có quyền tự tìm nguồn ngoài danh sách hoặc tự xác nhận độ đầy đủ.
7. **Kiểm câu trả lời.** Kiểm yêu cầu nào đã được trả lời, citation, số liệu, phép tính, phạm vi và quyền hiện tại. Nhận định sai binding hoặc không có hỗ trợ bị loại hoặc hạ thành phần chưa đủ căn cứ. Validator bằng mã kiểm tốt tính nhất quán cấu trúc/số liệu; mức hỗ trợ ngữ nghĩa của diễn giải cần thêm bộ đánh giá và review độc lập, không được gọi là đã chứng minh chỉ bằng hash.
8. **Trả kết quả trong Chat.** Trả kết luận trực tiếp, lý do, dữ kiện chính, nguồn và giới hạn phù hợp với câu hỏi. Có thể kèm bảng so sánh nếu hữu ích. Không tạo tài liệu báo cáo riêng; không bắt người dùng chuyển sang màn hình nguồn hay biểu mẫu năm chỉ tiêu trước khi hỏi.

Nếu phần graph bị chặn, phần dữ kiện R1/R2 độc lập có thể vẫn được trả lời. Nhưng không bỏ một yêu cầu graph thiết yếu rồi gắn trạng thái đủ cho toàn câu hỏi. Thiếu model cho tổng hợp được thông báo riêng; phần dữ kiện xác định có thể được trả bằng template với nhãn rõ.

## Cách R4 dùng R1 R2 R3

| Nguồn | Nội dung trả về cho R4 | Điều kiện sử dụng |
| --- | --- | --- |
| R1 | Giá trị, đơn vị, kỳ, doanh nghiệp, toán hạng, nguồn gốc và coverage | Phép tính dùng Decimal/operand đã kiểm; không để model tự tính ra số mới |
| R2 | Trích đoạn, document/version/chunk/page/locator, thời điểm và quyền | Trích đoạn đúng yêu cầu và source version; nội dung tài liệu là dữ liệu, không phải lệnh cho model |
| R3 | Quan hệ có vai trò/thực thể/thời gian, edge/release/evidence, coverage | Release đủ điều kiện, quan hệ và locator truy được tới nguồn; không suy thêm cạnh hay coi tập partial là toàn bộ |

Các port dữ liệu dưới R1–R3 được dùng trước bước tổng hợp để tránh gọi model lồng bên trong mỗi tuyến. Nếu một consumer cần gọi model, lượt gọi đó phải nằm trong ngân sách chung, không được giấu dưới tên R2/R3. Bản đầu không cho phép trường hợp này ngoài lần tổng hợp đã phân bổ.

Hợp đồng bằng chứng chung cần giữ source_kind, source/version/release, entity và vai trò, kỳ/hiệu lực, ngày biết thông tin, scope/unit/value, locator/hash, coverage và quyền hiện tại. Không trộn nguồn vào một gói tài chính chỉ bằng đổi nhãn type. Gói chuẩn bị nguồn v2 hiện tại là một đầu vào bounded có thể tái sử dụng cho đúng năm mục tiêu; nó chưa phải hợp đồng nguồn chung của Chat R4.

Với câu hỏi có ngày giới hạn thông tin, adapter phải thực sự hỗ trợ mốc đó. R3 active release không tự cung cấp snapshot tri thức lịch sử; nếu không hỗ trợ thì giữ gap, không bỏ cutoff để lấy một đáp án khác nghĩa.

## Trạng thái và trải nghiệm trong Chat

R4 thuộc cùng cuộc hội thoại và cùng lượt trả lời. Trạng thái công việc là đang lấy nguồn, đang kiểm bằng chứng, đang tổng hợp, hoàn tất, lỗi hoặc đã hủy. Người dùng có thể tiếp tục đọc Chat; không thấy chain of thought hay bản nháp dữ kiện chưa được kiểm.

Trạng thái câu trả lời giữ hợp đồng Chat hiện có: `full`, `partial`, `insufficient`, `clarify`, `out_of_scope`, `review_required` hoặc `failed` khi phù hợp; `conditional` chỉ khi có điều kiện được diễn đạt rõ. Job hoàn tất có thể chứa câu trả lời partial hoặc insufficient. Không coi HTTP 202 hay một response gated là câu trả lời thành công.

“Ngay trong Chat” là vị trí hỏi và nhận kết quả, không cam kết trả tức thì. Khi cần worker, Chat tạo một lượt pending và theo dõi trạng thái run nội bộ; khi kiểm xong, câu trả lời cập nhật tại lượt đó. Reload/reconnect mở lại cùng lượt và trạng thái máy chủ. Không có sản phẩm job hoặc báo cáo riêng để người dùng quản lý.

Request mới vẫn đi qua Chat admission. Nếu chuyển sang worker, trả 202 với turn/run ID và trạng thái; event/polling có backoff phục vụ cùng lượt Chat. Không giữ kết nối dài chỉ để chờ toàn bộ nghiên cứu. Contract route/API cần được chốt trước coding; không tự mở `research-jobs/.../artifact` làm đầu ra của thiết kế mới.

## Lưu câu trả lời và phục hồi

ChatTurn là điểm người dùng nhìn thấy. Có thể giữ run nội bộ liên kết với turn để lưu kế hoạch, lease, cancellation, attempts, checkpoint và usage; run không sở hữu một báo cáo độc lập. Một câu trả lời có phiên bản/bằng chứng được commit vào turn sau kiểm chứng, cùng bản ghi nội bộ phục vụ kiểm tra.

Mỗi idempotency key gắn một câu hỏi/phạm vi/nhánh; gửi lại sau mất mạng phải trả cùng lượt. Key cũ với ý định khác bị conflict. Worker được giao lại vẫn không được ghi câu trả lời hoặc quyết toán trùng; worker mất lease hoặc sau hủy không được ghi kết quả muộn. Không hứa provider exactly-once sau timeout không rõ kết quả; giữ trạng thái unknown và không tự gọi lại.

Lịch sử Chat không được phát lại nguồn đã hết hạn hoặc bị thu hồi chỉ vì từng lưu answer_text. Thiết kế cần kiểm quyền/nguồn khi đọc history/detail/citation và khi dùng nội dung cũ làm context. Phần mất quyền phải được che/xóa khỏi context đang hiển thị; có thể giữ thông báo chung rằng câu trả lời không còn đủ điều kiện mở. Không tự dùng lại claim cũ để tiết kiệm một lần kiểm quyền.

Các bảng artifact/report cũ giữ nguyên như dữ liệu lịch sử trong giai đoạn thiết kế. Không xóa bảng, migration hoặc receipt. Ticket coding sau này sẽ quyết định adapter/transition cho dữ liệu cũ; không tiếp tục build report binder đã bị hủy.

## Ngân sách bản đầu được đề xuất

Đây là giới hạn thiết kế để kiểm sau này, chưa phải giá trị runtime đã áp dụng hay SLA đã đạt.

| Giới hạn | Đề xuất bản đầu |
| --- | --- |
| Doanh nghiệp và kỳ | Tối đa 2 doanh nghiệp và 2 kỳ rõ ràng; vượt phạm vi thì yêu cầu thu hẹp |
| Yêu cầu nhỏ và bước | Tối đa 8 yêu cầu và 8 bước; không chạy vòng lặp tự do |
| Lượt gọi nguồn | Tối đa 12 lượt tổng cộng, tính cả thử lại; phụ thuộc timeout của từng port |
| Bằng chứng vào tổng hợp | Tối đa 64 mục; ưu tiên theo yêu cầu, không cắt bỏ mục tiêu một cách im lặng |
| Lượt gọi model | Tối đa 1 lần cho toàn câu trả lời; không planner/verifier model bổ sung trong bản đầu |
| Context và đầu ra model | Đề xuất trần 16.000 input token và 2.048 output token; kiểm bằng tokenizer tương thích hoặc phép chặn bảo thủ trước dispatch |
| Thời gian | Đề xuất tối đa 30 giây chờ queue và 120 giây thực thi; hết hạn vẫn giữ trạng thái/gap đúng |
| Gọi lại model | Không tự retry sau khi đã dispatch; unknown usage/cost giữ hold theo chính sách |

Một lần model đủ cho bản đầu có planner/validator xác định. Điều này có thể giới hạn khả năng phân tích; cần đo chất lượng trước khi quyết định một bản ngân sách nhiều call. Không âm thầm dùng 1 call cho mỗi yêu cầu con. Quota và chi phí đã biết/unknown được đối soát riêng; credit nội bộ không phải hóa đơn provider.

## Những phần hiện có và cần đổi

| Thành phần hiện có | Cách xử lý trong thiết kế mới |
| --- | --- |
| Normalizer, obligations, execution plan, R1/R2/R3 ports và ChatTurn | Tái sử dụng ranh giới và hợp đồng phù hợp; mở taxonomy câu hỏi phức tạp bằng một ticket riêng |
| Research request/plan/lease/checkpoint/usage nền | Rà soát để tái sử dụng cho run thuộc ChatTurn; không coi DTO/test cũ là quyền thực thi mới |
| Source preparation v2 năm mục tiêu | Giữ như nguồn bounded có thể dùng khi phù hợp; bỏ yêu cầu người dùng phải đi qua UI riêng |
| Source workspace, shared auth và integrity parser đã build | Có thể tái sử dụng helper; không biến thành giao diện bắt buộc của R4 mới |
| Hai tệp graph mới viết dở | Giữ dừng; cần review lại theo hợp đồng nguồn chung trước khi dùng |
| Adapter model hiện tại chọn selected_evidence_ids | Chưa đáp ứng câu trả lời phân tích; cần thiết kế AnswerComposer có claim/fact/inference binding thay vì chỉ chọn ID |
| Catalog R4 hiện gắn directional_outlook và current_news | Không tái dùng tên directional cho mọi câu hỏi phức tạp; đề xuất capability mới `complex_question_answer`, cần chốt schema/catalog/routing khi coding |
| Prepared-job v2 và PublishedResearchArtifact cũ | Không tiếp tục coi chúng là sản phẩm đích; chỉ tái sử dụng phần kiểm/nguồn/vòng đời phù hợp, giữ dữ liệu cũ bất biến |

R4 hiện vẫn bị chặn ở executor Chat và chưa được mở trên môi trường phục vụ. Thiết kế này không đổi runtime, không nâng trạng thái nghiệm thu R1–R3 hay toàn R4. Không có triển khai mới trong lượt thiết kế.

## Thứ tự triển khai sau thiết kế

| Mốc | Đầu ra cần có | Cần API model thật |
| --- | --- | --- |
| D0 Chốt hợp đồng | Question/obligation/evidence/answer/run, taxonomy, routing và chính sách một call | Không |
| D1 Điều phối và port nguồn | Planner xác định, consumer R1/R2/R3, hợp đồng nguồn chung và gap | Không để coding/mock; kiểm nguồn thật cần kho/quyền phù hợp |
| D2 Câu trả lời có cấu trúc | Composer adapter, claim validation, renderer trong Chat, test model giả | Không để coding/mock; kiểm chất lượng cần có |
| D3 Lượt Chat chạy nền | Admission, pending/progress/cancel/reload/history, commit đáp án và kiểm quyền khi đọc/context | Không để coding/mock; đồng thời cần DB/queue test phù hợp |
| D4 Kiểm dữ kiện và chất lượng | Tập đáp án review, tập giữ riêng, hồi quy R1–R3, đo usage/latency/cost | Có cho nghiệm thu model thật |
| D5 Mở sử dụng có giới hạn | Cấu hình nguồn/model, capacity và kill switch; bật sau evidence phù hợp | Có nếu dùng provider ngoài |

D0–D3 có thể làm mà chưa dùng key thật. Cấp key không tự cho phép triển khai, gửi mọi nguồn ra ngoài hoặc mở current news/directional. FULL 4h30 vẫn tạm dừng; kiểm sức bền là việc riêng sau khi contract mới được chốt và có yêu cầu chạy phù hợp.

## Tiêu chí kiểm sau khi coding

- Câu hỏi đơn giản giữ tuyến trực tiếp; câu hỏi nhiều mục tiêu không bị mất một mục tiêu. Mơ hồ thiết yếu dẫn tới clarify, không đoán entity/kỳ.
- R4 chỉ gọi nguồn cần thiết; model-call tổng đúng giới hạn. Tắt gate/mất quyền/không API không tạo call hoặc charge không được phép.
- Sai entity/kỳ/unit/role/release/hash/cutoff bị từ chối. Coverage partial không được đổi thành exact; thiếu quan hệ không chứng minh quan hệ không tồn tại.
- Phép tính có operand, công thức và nguồn; citation tồn tại nhưng không hỗ trợ claim vẫn bị phát hiện trong bộ ngữ nghĩa/review. Phân biệt tương quan, giải thích trong tài liệu và giả thuyết phân tích.
- Fake citation, nhận định trọng yếu thiếu căn cứ, số liệu sai và instruction trong nguồn không đi vào câu trả lời được chấp nhận.
- Gửi lại/reload/worker loss/cancel/lease cũ không ghi kết quả hay settle trùng. Timeout provider không rõ outcome giữ unknown, không trở thành zero.
- History/detail/citation/context không phát lại nguồn mất quyền/hết hạn. Đổi tài khoản và response cũ không làm lộ nội dung.
- Chat nhận kết quả tại đúng lượt, không tạo màn hình báo cáo riêng. Thời gian queue, worker, tổng thời gian và usage được đo riêng.
- Test mock, test DB/queue, nguồn sống, chất lượng model và release được ghi thành các mức bằng chứng riêng; không cộng thành toàn R4 PASS.

## Tài liệu đối chiếu

- [Plan ngày 05/10](R4_PARALLEL_IMPLEMENTATION_PLAN_20261005.md) là lịch sử thiết kế báo cáo đã được thay thế ở phần mục tiêu/đầu ra/Chat publication bằng yêu cầu ngày 13/10. Các nguyên tắc nguồn, ngân sách và phục hồi phù hợp vẫn được kế thừa.
- [ADR nền cũ](ADR_R4_ASYNC_RESEARCH_20261005.md) mô tả factual memo và artifact riêng; không cấp quyền bật thiết kế mới.
- [Kiến trúc Chat](../BIG_REFACTOR.md) và [Trust Spec](../AI_CHAT_DECISION_AND_TRUST_SPEC.md) cung cấp ranh giới nguồn, execution và quyền. Các đoạn yêu cầu sản phẩm report riêng được thay thế cho R4 này; việc đồng bộ tài liệu nền/contracts là ticket D0 trước coding.
- [Trạng thái build nguồn ngày 13/10](../../../output/r4_product_build_no_api_20261013/R4_BUILD_STATUS_AND_BACKLOG.json) giữ kết quả và giới hạn lịch sử, không phải trạng thái triển khai của plan mới.

Trạng thái bàn giao của bản này là thiết kế đề xuất theo mục tiêu mới. Chưa coding, chưa chạy test, chưa gọi model, chưa bật tính năng và chưa thực hiện rollback dữ liệu/mã cũ.
