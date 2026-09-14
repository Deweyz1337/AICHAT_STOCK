# Kiến trúc chatbot hiện tại

Cập nhật ngày 14/09/2026, gồm đợt bổ sung hợp đồng thành phần đầu ra. Tài liệu mô tả trách nhiệm trong code; kết quả kiểm chứng từng đợt được ghi riêng trong báo cáo, không đồng nhất năng lực được khai báo với năng lực đã có đủ dữ liệu để trả lời. [Nghiệm thu đợt hợp đồng đầu ra](../output/delivery_contract_20260914/BAO_CAO_HOP_DONG_DAU_RA.md) vẫn ghi nhận partial giả và chỉ dẫn tham khảo chưa được bảo toàn; chưa đạt tiêu chí ổn định tổng thể.

## 1. Tổng thể

Chatbot là một pipeline điều phối tập trung trong Django, kết hợp model lập kế hoạch, các bộ thực thi theo loại dữ liệu, kiểm chứng có quy tắc và bộ soạn nội dung xác định. R1–R4 là nhánh xử lý trong pipeline; không phải bốn model hay bốn agent tự do tranh luận với nhau.

```mermaid
flowchart TD
    UI[Người dùng / React UI] --> API[Django Chat API v2: xác thực, quyền, nhận và lưu lượt hỏi]
    API --> CTX[Giải quyết ngữ cảnh, doanh nghiệp và kỳ]
    CTX --> PLAN[Qwen lập kế hoạch / compiler dự phòng]
    PLAN --> NORM[Chuẩn hóa mục tiêu, ràng buộc và vai trò bước hỗ trợ]
    NORM --> COMPONENTS[Giữ thành phần đầu ra từ câu hỏi gốc theo từng mục tiêu]
    COMPONENTS --> ROUTE[Kiểm tra coverage và chọn nhánh cho từng nghĩa vụ]
    ROUTE --> R1[R1: dữ liệu cấu trúc và kiến thức có quy tắc]
    ROUTE --> R2[R2: tài liệu BCTC và bảng thuyết minh]
    ROUTE --> R3[R3: quan hệ doanh nghiệp]
    ROUTE --> R4[R4: nghiên cứu - chưa bật]
    R1 --> VERIFY[Gắn nguồn, kiểm chứng kết quả, phép tính và fallback]
    R2 --> VERIFY
    R3 --> VERIFY
    R4 --> VERIFY
    VERIFY --> SOURCE[Đối chiếu bằng chứng: kết quả trực tiếp, tham khảo, phần thiếu]
    SOURCE --> COMPOSE[Soạn câu trả lời và kiểm tra bất biến]
    COMPOSE --> DELIVERY[Kiểm tra độc lập các thành phần trên bản cuối]
    DELIVERY --> FINAL[Thẩm quyền hiện có chốt trạng thái công bố]
    FINAL --> SAVE[Lưu bản cuối nhất quán và phát sự kiện]
    SAVE --> VIEW[SSE, snapshot, lịch sử và giao diện nguồn]
```

Sơ đồ biểu diễn trách nhiệm chính. Trong code có kiểm chứng ở từng bước và kiểm chứng lại sau fallback; không phải chỉ có một lần kiểm tra ở cuối. Các nhánh không bắt buộc chạy đồng thời hoặc cùng được gọi cho mỗi câu hỏi.

## 2. Từ câu hỏi tới kế hoạch

Frontend dùng `AiChatPanel` và `useAiChatV2` để tạo lượt hỏi, nhận sự kiện và đọc kết quả cuối. API kiểm tra phiên truy cập, tenant/principal, quyền sử dụng, CSRF và khóa idempotency để tránh tạo trùng lượt khi retry. Hội thoại và lượt hỏi được lưu trước khi thực thi.

`ChatApplicationService.run` là điểm điều phối chính. Nó đọc ngữ cảnh trước đó để xử lý câu nối tiếp, ví dụ “Còn năm 2024?”, nhận diện mã doanh nghiệp và tạo yêu cầu đã giải quyết ngữ cảnh. Câu kiến thức ROE/ROA phải được tách khỏi mã hoặc kỳ của câu trước khi phù hợp.

`qwen3.8-flash` tạo kế hoạch có cấu trúc. Kế hoạch được kiểm tra; khi provider lỗi, output sai cấu trúc hoặc confidence thấp, hệ thống dùng compiler có quy tắc. Yêu cầu capability tường minh và một số nhánh làm rõ có đường xử lý riêng.

`normalize_obligations` chuẩn hóa mỗi **nghĩa vụ**, tức một phần việc cần đáp ứng, gồm:

- Doanh nghiệp, chỉ tiêu hoặc loại quan hệ.
- Phép xử lý: tra cứu, so sánh, tính tăng trưởng, liệt kê, giao tập, xếp hạng…
- Kỳ, phạm vi hợp nhất/riêng lẻ, đơn vị, cutoff công bố và yêu cầu tính đầy đủ nếu có.
- Vai trò `direct` — mục tiêu người dùng cần trả lời; hoặc `support` — bước lấy dữ liệu hỗ trợ.
- Phần chưa xác định hoặc chưa có năng lực thực hiện.

`OutputRequirement` bổ sung thành phần phải giao theo từng mục tiêu: kết quả, công thức, số đầu vào, nguồn và kiến thức; mỗi thành phần giữ mệnh đề phát sinh yêu cầu. `attach_output_requirements` đọc câu hỏi gốc sau chuẩn hóa. Yêu cầu nêu công thức của phép tính gắn vào phép tính đó. Một bước kiến thức do planner thêm chỉ được hấp thụ khi chứng minh có mục tiêu tính toán tương ứng giữ phần việc này; yêu cầu kiến thức thật hoặc chưa xác định được mục tiêu thay thế vẫn được giữ. Đây là tập quy tắc hữu hạn, chưa phải hợp đồng cho mọi chỉ dẫn định dạng hoặc mọi cách diễn đạt.

Ví dụ “đơn vị nào đóng góp lớn vào lợi nhuận” có thể cần tìm danh sách công ty và lấy số liệu từng công ty. Danh sách và các số đầu vào là bước hỗ trợ; chưa có phép phân tích phù hợp thì chưa thể coi mục tiêu đóng góp đã hoàn thành. Nếu người dùng đồng thời hỏi riêng doanh thu, mục tiêu doanh thu vẫn phải được giữ.

Phép xử lý đã chuẩn hóa là căn cứ cho quyết định cuối: planner đề xuất `lookup` không được biến một yêu cầu so sánh thành tra cứu đơn lẻ. Khi chỉ có số của một kỳ, số đó là tham khảo cho mục tiêu so sánh; nếu người dùng hỏi riêng giá trị và đồng thời yêu cầu so sánh, mục tiêu tra cứu riêng vẫn được giữ. Thu nhập/lãi từ cho vay margin cũng không được thay bằng số dư cho vay margin.

## 3. Bốn nhánh thực thi

| Nhánh | Chức năng hiện có | Điều kiện và giới hạn |
|---|---|---|
| R1 | Tra cứu dữ liệu có cấu trúc, tính toán có quy tắc; điều phối các capability về kiến thức, hồ sơ/sự kiện/thị trường khi được hỗ trợ | Với BCTC local, đọc `LocalStructuredFinancialFact` được tạo từ các ô đã được chấp nhận. Có dòng dữ liệu chưa đủ nếu thiếu kỳ, phạm vi hoặc cơ sở đo cần thiết |
| R2 | Truy xuất BCTC/thuyết minh; chọn bảng, dòng, cột; trả số từ ô hoặc trích đoạn định tính phù hợp | Dùng hybrid cho tìm đoạn và kết hợp chọn bảng theo cấu trúc. Trích đoạn liên quan không tự chứng minh phép tính, danh sách đầy đủ hoặc xếp hạng |
| R3 | Đọc quan hệ như công ty con, liên kết, HĐQT, ban điều hành từ graph release đã công bố | Cần đúng chủ thể, chiều quan hệ, kỳ và coverage. Các phép đếm/giao tập/toàn bộ danh sách cần bằng chứng tính đầy đủ. Có thể tìm tài liệu R2 khi graph không đáp ứng |
| R4 | Điểm định tuyến dành cho nghiên cứu/phân tích mở rộng | Hiện bị khóa trong luồng này; không phải agent nghiên cứu đang hoạt động |

`CoverageResolver` thăm dò khả năng đáp ứng theo nghĩa vụ; `AutomaticRoutePlanner` chọn bước thực thi. Coverage có thể là exact, partial, unknown hoặc none. **Coverage exact là thông tin để chọn đường, không phải giấy chứng nhận câu trả lời đúng hoặc đầy đủ.**

R1 và R2 là hai cách lấy bằng chứng. Câu tra cứu đơn giản có dữ liệu cấu trúc phù hợp có thể dùng R1 trực tiếp. Khi thiếu hoặc cần đúng tọa độ thuyết minh, hệ thống chọn R2. Không bắt mọi câu R1 chạy vector. Với margin lending, projection R1 hiện không đủ metadata cơ sở đo/tọa độ để nhận coverage; bộ thực thi thuyết minh R2 cung cấp dòng cho vay ký quỹ, cột ghi sổ cuối kỳ.

## 4. Dữ liệu, indexing và hybrid

Kho tri thức biểu diễn tài liệu, phiên bản, đoạn nội dung, hợp đồng bảng có cấu trúc, chỉ mục embedding và dữ liệu quan hệ. Đây là các biểu diễn khác nhau của nguồn; không thể lấy việc đã có embedding để suy ra đã có mọi chỉ tiêu cấu trúc hoặc mọi quan hệ.

```mermaid
flowchart LR
    DOC[Tài liệu BCTC / phiên bản nguồn] --> CH[Đoạn nội dung và metadata nguồn]
    CH --> LEX[Chỉ mục tìm từ khóa]
    CH --> VEC[Embedding và chỉ mục vector]
    DOC --> TAB[Bảng và ô có cấu trúc được chấp nhận]
    TAB --> FACT[Projection số liệu R1]
    DOC --> REL[Trích xuất và duyệt quan hệ]
    REL --> GRAPH[Graph release và coverage]
```

Đây là các công đoạn chuẩn bị dữ liệu, không phải mỗi lần hỏi lại chạy toàn bộ ingestion/indexing. Trong schema hiện tại, thông tin bảng có thể nằm trong hợp đồng metadata của chunk; sơ đồ không hàm ý cần một database riêng cho từng ô.

Khi R2 tìm tài liệu:

1. Chọn index ACTIVE theo tenant/corpus và kiểm tra tương thích encoder.
2. Mã hóa câu truy vấn bằng dịch vụ embedding local dùng BGE-M3.
3. Tìm theo từ khóa trong PostgreSQL full-text search và theo vector trong pgvector, với điều kiện lọc tương ứng.
4. Gộp ứng viên bằng weighted reciprocal rank fusion — kết hợp thứ hạng hai kênh. Luồng live hiện dùng `HybridKnowledgeSearchService`.
5. Giữ thêm các bảng được chọn theo cấu trúc, tránh để tìm kiếm tương đồng loại mất bảng cần cho phép so sánh.
6. Với câu số liệu, bộ lập tọa độ và bộ thực thi bảng chọn đúng ô; với câu định tính, adapter chọn trích đoạn phù hợp.

Nhóm bảng được chọn theo chỉ tiêu: `net_revenue` có thể nằm trong `income_statement` hoặc `revenue`. Việc mở nhóm bảng không nới điều kiện đúng dòng, kỳ, phạm vi và đơn vị. Alias dòng lợi nhuận gộp bao gồm tên đầy đủ “Lợi nhuận gộp về bán hàng và cung cấp dịch vụ”.

Embedding giúp **tìm nội dung**. Nó không tự tính tăng trưởng, chứng minh mới nhất, xác định vai trò doanh nghiệp hoặc xác nhận xếp hạng toàn thị trường.

## 5. Kiểm chứng và chốt câu trả lời

Đầu ra từ các nhánh được biểu diễn bằng `Answer`, các claim và `EvidenceReceipt`. Nguồn có thể kèm document version, trang, locator, ô/bảng, kỳ và scope tùy loại dữ liệu. Số tính toán giữ phép tính và toán hạng cùng nguồn.

Các tầng kiểm chứng kiểm tra liên kết claim–nguồn, chỉ tiêu, chủ thể/quan hệ, kỳ, phạm vi, đơn vị, tương thích toán hạng và phép xử lý. Fallback tìm đường khác trong phạm vi yêu cầu; kết quả từ fallback vẫn phải qua kiểm chứng.

Sau fallback cuối, `reconcile_answer_obligations` xác định:

| Trạng thái | Ý nghĩa |
|---|---|
| full | Các mục tiêu hợp lệ được đáp ứng đủ trong phạm vi được chứng minh |
| partial | Có kết quả trực tiếp trả được một phần, còn mục tiêu độc lập chưa đáp ứng |
| insufficient | Chưa có kết quả trực tiếp đủ điều kiện; có thể vẫn giữ tài liệu tham khảo |
| clarify / out_of_scope | Cần làm rõ hoặc nằm ngoài năng lực/phạm vi đang hỗ trợ |
| conditional | Có trong hợp đồng, nhưng không phải cách hợp thức hóa thiếu toán hạng; producer kết luận điều kiện chưa được hoàn thiện trong đợt này |

Metadata `answer_authority` lưu quyết định theo nghĩa vụ. Sau soạn, `validate_postcompose_delivery` kiểm tra thành phần bắt buộc trên nội dung thực tế và `apply_delivery_acceptance` đưa kết quả về thẩm quyền hiện có để chốt công bố. Đủ bằng chứng chưa đủ để phát hành `full` nếu công thức được yêu cầu vẫn chưa hiện. Thiếu thành phần trình bày được phân biệt với thiếu nguồn. Chẩn đoán kỹ thuật chi tiết vẫn có thể còn trong `semantic_validation`, nhưng không tự trở thành mọi câu cảnh báo hiển thị cho người dùng. `completed` chỉ có nghĩa lượt xử lý kết thúc; không đồng nghĩa full.

Với yêu cầu doanh nghiệp giải trình biến động doanh thu/lợi nhuận, R2 có loại claim `company_published_explanation`. Claim và receipt giữ doanh nghiệp, chỉ tiêu, kỳ, phạm vi, cơ sở số liệu, nguồn công bố và đoạn trích. Validator đối chiếu receipt độc lập với claim; không lấy một nguyên nhân của lợi nhuận gán cho doanh thu. Phần giải trình là điều doanh nghiệp công bố, không phải kết luận nhân quả độc lập của chatbot. Nó không thay thế hai toán hạng cần cho phép tính tăng trưởng.

## 6. Soạn, lưu và hiển thị

`compose_answer` tạo nội dung từ kết quả đã được chấp nhận và ledger cuối. Nó dùng mẫu và helper xác định; không gọi thêm LLM để viết lại, không truy xuất hoặc tự tính chỉ tiêu mới.

`guard_presentation` kiểm tra bản trình bày có giữ số, dấu, đơn vị, kỳ, scope, vai trò và mapping nguồn không. Nếu formatter thất bại, có đường dựng bản tối giản độc lập. Nếu bản tối giản vẫn không qua guard, hệ thống chặn publish và trả lỗi xử lý có kiểu.

Bộ soạn gộp các đoạn số liệu lặp khi danh tính tài chính và bằng chứng đủ xác nhận cùng fact; tọa độ có thể nằm trong receipt. Nhãn `direct`/`observed` hoặc cách ghi kỳ khác nhau không tự chứng minh hai fact khác nhau. Việc gộp giữ toàn bộ liên kết claim, bằng chứng và nghĩa vụ; không gộp hai số chỉ vì giá trị tình cờ bằng nhau. Số chỉ đủ làm tham khảo phải được diễn đạt rõ trong lời đáp. Lý do thiếu được nhóm theo mục tiêu/phụ thuộc đã xác định; trạng thái của các nghĩa vụ vẫn độc lập.

Kiểm tra giao đủ thành phần không dùng hàm tạo text chuẩn của composer làm đáp án. Nó kiểm tra nội dung gắn với đúng mục tiêu, số đầu vào, biểu thức và liên kết nguồn đã được chấp nhận. Guard bảo toàn và kiểm tra giao đủ thành phần bổ sung cho nhau. Bộ điều phối chỉ soạn lại khi cần phản ánh một quyết định công bố đã thay đổi, trong số lần hữu hạn; bản lưu phải có text, trạng thái, presentation và kết quả kiểm tra nhất quán. Không thêm model viết lại hoặc vòng tìm nguồn để sửa lỗi trình bày. Turn cũ vẫn đọc nội dung đã lưu, không chạy lại hợp đồng mới để sửa lịch sử.

Backend lưu bản cuối qua repository. SSE truyền tiến độ/text/trạng thái; snapshot cuối cung cấp nội dung và metadata đầy đủ. Hook frontend đọc lại snapshot để hội tụ; lịch sử đọc bản đã lưu. Không phải mọi event SSE đều chứa toàn bộ presentation.

Frontend biết phiên bản `answer-content-v1` và không tự nối cảnh báo nghiệp vụ theo số nguồn hoặc tự suy trạng thái. `ChatSources` gộp theo tài liệu/phiên bản và vị trí; `ChatMarkdown` hiển thị bảng. Nguồn cho kết luận được phân biệt với tài liệu liên quan. Trích nguyên mục BCTC được giữ ở phần bằng chứng mở rộng khi phù hợp.

## 7. Triển khai local hiện tại

| Thành phần | Cấu hình đã kiểm chứng |
|---|---|
| Giao diện | React/TypeScript, Vite; `127.0.0.1:5177/ai` |
| API | Django ASGI/Uvicorn; `127.0.0.1:8008` |
| Semantic planner | `qwen3.8-flash`, provider OpenAI-compatible |
| Embedding | Process BGE-M3 local riêng, cổng 8011; ASGI không nạp Torch |
| Dữ liệu local | PostgreSQL có pgvector; alias default và knowledge cùng trỏ vào bản database local trong profile hiện tại |
| Chat storage | Hội thoại, lượt hỏi, sự kiện, nguồn và usage ledger |
| Graph | Các bảng entity/relation/evidence/coverage và graph release trong lớp knowledge; không có yêu cầu Neo4j cho luồng này |
| Cache local | Cache trong bộ nhớ process |
| Thực thi local | `AI_CHAT_V2_ASYNC_EXECUTION=False`; lượt local được kích hoạt khi subscribe SSE, không cần Celery worker |
| Đường async trong code | Có worker/queue, idempotency, cancel và replay; đây không phải cấu hình đang test trên local |
| Index đã nạp | `vn-financial-reports-bge-m3-local-20260912-v1`, 140.306 chunk có embedding |

Readiness xác minh dependency/index tương thích; nó không chứng minh dữ liệu tài chính đúng hoặc mọi câu hỏi có coverage. Test backend dùng SQLite có mục đích khác với database PostgreSQL chạy chatbot.

## 8. Thay đổi kiến trúc vừa áp dụng và giới hạn

Các nhánh truy xuất và kho dữ liệu vẫn được giữ. Các đợt trước đã chuẩn hóa vai trò mục tiêu/bước hỗ trợ, mở rộng hợp đồng giải trình có nguồn, đối chiếu kết quả cuối sau fallback và tập trung việc soạn nội dung vào một bộ soạn có guard. Đợt hợp đồng đầu ra ngày 14/09 bổ sung thành phần phải giao theo mục tiêu và bước kiểm tra sau soạn; quyết định công bố vẫn thuộc lớp thẩm quyền hiện có. Không thêm một agent viết lại, model kiểm chứng, dịch vụ, database hay framework mới.

Trong đợt nâng cấp trước, một bảng HDC ở trang 48 đã được chạy lại parser hiện có: hai ô dưới cột “Quý 1 năm 2025” được sửa metadata kỳ từ 2026-03-31 thành 2025-03-31. Giá trị, nội dung nguồn và ID ô giữ nguyên; không có projection R1 tham chiếu cần xây lại. Đợt hợp đồng đầu ra hiện tại chỉ đọc lại để đối chiếu, không sửa PDF/MD, metadata nguồn hay xây lại chỉ mục. Số chunk có embedding vẫn là 140.306.

Bộ đánh giá ngoài luồng phục vụ đối chiếu doanh nghiệp, chỉ tiêu, kỳ, phạm vi, đơn vị, cơ sở đo, giá trị và nguồn; phép tính phải có toán hạng độc lập. Nó không tham gia sinh câu trả lời. Kiểm tra hợp đồng đầu ra bổ sung đáp án thành phần từ câu hỏi gốc và đối chứng chủ động xóa/đổi nội dung. Tập 20 câu gốc, các biến thể cũ và lượt ứng viên đã dùng để sửa đều là tập chẩn đoán. Kết quả kiểm tra chưa dùng khi sửa, nếu có, phải được báo riêng với số ca và điều kiện chạy cụ thể.

Phần lập kế hoạch và chuẩn hóa vẫn có thể tạo ra khác biệt giữa hai cách diễn đạt. Các năng lực nghiên cứu đóng góp, nguyên nhân độc lập, mới nhất và xếp hạng toàn tập còn giới hạn. Metadata kỳ/OCR của một số bảng HPG và việc thiếu tài liệu giải trình DGW trong corpus vẫn ảnh hưởng khả năng trả lời. Không nên mô tả hệ thống là một GraphRAG có thể tự nghiên cứu và trả lời mọi câu hỏi BCTC.

Trading Agent là phân hệ khác, ngoài luồng và ngoài phạm vi thay đổi được mô tả ở đây.

## 9. Bản đồ code và bằng chứng

| Trách nhiệm | File chính |
|---|---|
| UI / hook | `frontend/src/pages/company/AiChatPanel.tsx`, `frontend/src/lib/hooks/useAiChatV2.ts` |
| API / lưu trữ | `backend/ai_chat/views.py`, `backend/ai_chat/infrastructure/repository.py` |
| Điều phối | `backend/ai_chat/application/service.py` |
| Ngữ cảnh / kế hoạch | `application/intent_state.py`, `infrastructure/semantic_planner.py`, `application/semantic_planning.py` trong `backend/ai_chat` |
| Chuẩn hóa / routing | `backend/ai_chat/application/request_normalization.py`, `routing.py` |
| Thực thi / số học | `backend/ai_chat/application/executor.py`, `planned_execution.py`, `financial_arithmetic.py` |
| R1 | `backend/ai_chat/infrastructure/local_structured.py` |
| R2 | `backend/ai_chat/infrastructure/knowledge.py`, `hybrid_retrieval.py`; `backend/ai_knowledge/application/coordinate_resolver.py`, `table_execution.py` |
| R3 | `backend/ai_chat/infrastructure/graph.py`, `backend/ai_knowledge/infrastructure/graph_repository.py` |
| Kiểm chứng / quyết định cuối | `backend/ai_chat/application/verification.py`, `answer_validation.py` |
| Thành phần đầu ra / kiểm tra sau soạn | `backend/ai_chat/application/output_requirements.py`, `answer_delivery.py`; kiểu dữ liệu tại `domain/contracts.py` |
| Soạn nội dung / guard | `backend/ai_chat/application/answer_composition.py` |
| Render nguồn | `frontend/src/pages/company/ChatSources.tsx`, `ChatMarkdown.tsx`, `frontend/src/lib/aiChatPresentation.ts` |

Đọc cùng [báo cáo nâng cấp](../output/chatbot_upgrade_20260913/BAO_CAO_NANG_CAP.md), [profile đang phục vụ](../output/chatbot_upgrade_20260913/traces_release/profile.json), [đối chiếu PDF nguồn](../output/chatbot_upgrade_20260913/SOURCE_REVIEW.md), [hợp đồng đầu ra](CHAT_ANSWER_OUTPUT_CONTRACT.md) và [hướng dẫn hybrid local](CHAT_HYBRID_LOCAL.md). [Báo cáo áp dụng v5](../output/answer_contract_runtime_20260913/BAO_CAO_AP_DUNG.md) là mốc trước đợt nâng cấp này.
