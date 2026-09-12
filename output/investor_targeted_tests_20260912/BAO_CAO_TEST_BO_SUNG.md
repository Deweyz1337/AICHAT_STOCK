# Báo cáo test bổ sung — chẩn đoán lỗi và phạm vi thay đổi kiến trúc

**Ngày:** 12/09/2026. **Commit kiểm tra:** `20ab76b4c578037f820f9948a7f2a3e531111f2f`.

**Bản 2 — cập nhật sau phản biện của người dùng.** Giữ nguyên số liệu thử nghiệm; bổ sung phân loại kiến trúc, ma trận quyết định và tiêu chí kiểm chứng. Phần 3–7 là kết quả đã thực hiện; phần 9–10 là kế hoạch chưa chạy. Các nhận định từ audit mã nguồn được ghi riêng, không tính thành test mới.

## 1. Kết luận và điều chỉnh hướng thực hiện

**Đã có cơ sở cho một số thay đổi kiến trúc logic có phạm vi hẹp; chưa có cơ sở để thay kiến trúc triển khai.** Kiến trúc logic là cách chia trách nhiệm và hợp đồng dữ liệu giữa các module. Kiến trúc triển khai là cách tổ chức service, queue, database và hạ tầng. Tách trạng thái yêu cầu khỏi bằng chứng, sửa điều kiện công bố và truyền mốc nguồn qua port là thay đổi ở nhóm thứ nhất, dù có thể thực hiện ngay trong cấu trúc hiện có.

Tôi đồng ý với ý kiến phản biện ở điểm này: câu kết luận cũ “chưa có căn cứ để tái kiến trúc lớn” chưa đủ rõ và có thể khiến người đọc chỉ chọn vá từng biểu hiện. **Ít dòng sửa không phải tiêu chí chống overengineering.** Cần chọn thay đổi nhỏ nhất về trách nhiệm và hợp đồng có thể giải quyết cả nhóm lỗi đã chứng minh, rồi đo lại tại ranh giới và đầu ra cuối.

Phép phân biệt cho từng lỗi là: **đầu ra đúng đã có thể được biểu diễn, truyền qua và kiểm chứng bằng hợp đồng hiện tại chưa?** Nếu đã có trường nhưng code điền sai/làm rơi, ưu tiên sửa triển khai. Nếu thiếu cách biểu diễn yêu cầu hoặc chính sách trách nhiệm đang sai, cần sửa hợp đồng hoặc phân chia trách nhiệm. Việc corpus chưa có đúng tài liệu phải được xử lý như thiếu nguồn; không quy mọi `insufficient` về thuật toán.

Phát hiện quan trọng nhất là **lỗi kết nối trong môi trường kiểm thử không đồng nghĩa provider ngừng hoạt động**. Probe hiện tại trong sandbox bị `WinError 10013`; khi được phép kết nối mạng, cùng endpoint phản hồi HTTP 400 với mã `insufficient_user_quota`. Do đó, trước khi đánh giá lại model cần giải quyết quyền mạng của môi trường chạy và quota provider. Thay model hoặc thêm cơ chế retry không giải quyết hai điều kiện này.

Các phương án trong báo cáo là **thử nghiệm tạm thời hoặc đề xuất sửa**, chưa được áp dụng vào backend sản phẩm. Hai baseline được giữ nguyên. Không mua quota, không đổi model, không nạp/publish dữ liệu và không chạy lại toàn bộ 151 lượt.

## 2. Đã thực hiện những phép thử nào?

| Nhóm thử nghiệm | Phạm vi vừa đủ để phân biệt giả thuyết | Loại bằng chứng |
|---|---|---|
| A — Kết nối planner | 3 lần thử: sandbox, được phép mạng, bổ sung mã lỗi HTTP | Endpoint thật, cùng cấu hình và câu hỏi ngắn; không lưu credential |
| B — Chốt `full` tối thiểu | 5 mẫu lỗi + 2 đối chứng, chạy trước/sau: 14 lần validator | Replay output thật; đối chứng là fixture tổng hợp |
| C — Truy xuất | 4 ca, tổng 12 nhánh: query gốc và thay đổi tối thiểu | Đọc DB local trong transaction `READ ONLY` |
| D — Hội thoại | 6 chuyển tiếp + 2 đối chứng cho mỗi phương án A/B/C; 1 probe payload planner | Method thật với lịch sử giả lập từ baseline; không truy cập DB/mạng |
| E — Mốc nguồn | 2 lần executor với cùng kỳ nhưng khác `known_as_of` | Executor thật, repository chỉ ghi tham số và trả rỗng |

Các lần gọi ở bảng này có ý nghĩa khác nhau, không cộng thành tỷ lệ chính xác sản phẩm. Bộ thử cố ý nhỏ và chọn ca có khả năng phân biệt nguyên nhân; chưa đại diện cho toàn bộ câu hỏi thực tế.

## 3. Kết quả A — Tách lỗi môi trường khỏi lỗi provider

| Điều kiện | Kết quả |
|---|---|
| Sandbox hiện tại | DNS phân giải được; kết nối bị `PermissionError`, errno 13, `WinError 10013`, trong khoảng 15 ms |
| Cùng probe với quyền mạng phù hợp | Có phản hồi HTTP từ endpoint |
| Ghi chi tiết mã phản hồi | HTTP 400; `api_error` / `insufficient_user_quota` |

**Điều đã xác nhận:** sandbox có thể tạo ra cùng lớp `ConnectionError` từng thấy trong baseline; provider hiện trả lỗi quota khi kết nối đến được.

**Điều chưa xác nhận:** tất cả 151 lỗi lịch sử đều do sandbox hoặc đều do quota. Log lịch sử không giữ đủ errno/HTTP để khẳng định điều đó. Chưa có probe planner khỏe, nên chưa đánh giá được chất lượng lập kế hoạch hoặc khả năng sửa lỗi bằng model hiện tại.

**Hành động nhỏ nhất:** chạy backend kiểm thử trong môi trường có quyền kết nối hợp lệ, bảo đảm quota cho endpoint đang cấu hình, rồi chạy một probe xác nhận và một smoke set nhỏ. Chưa cần đổi nhà cung cấp, model, thêm service gọi LLM hoặc triển khai circuit breaker chỉ từ bằng chứng này. Cần giữ mã lỗi có phân loại trong log; quota lỗi không nên bị retry liên tục.

Nguồn: [sandbox](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/provider_sandbox.json), [phản hồi HTTP](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/provider_network_status.json).

## 4. Kết quả B — Một guard nhỏ có ích, nhưng không chữa toàn bộ false-full

Thử một thay đổi chính sách trong bộ nhớ: với câu trả lời tài chính `full`, nếu compiler hiện tại không tạo được nghĩa vụ kiểm chứng áp dụng, trả một `Answer` mới ở trạng thái `review_required` (cần rà soát). Trong bốn ca bị chặn, text cũ được thay bằng thông báo chưa xác định đủ yêu cầu, `claims` và `evidence` đều rỗng. Guard chặn toàn bộ nội dung trả lời cũ, không chỉ đổi nhãn trạng thái.

| Ca replay | Validator hiện tại | Có guard thử nghiệm |
|---|---|---|
| D1-Q001 — tiền gửi nhà đầu tư SSI | `full` | Chặn `full` |
| D1-Q005 — danh mục VIX, giá trị và lời/lỗ | `full` | Chặn `full` |
| D1-Q019 — đối tác và chất lượng phải thu VHM | `full` | **Vẫn lọt** |
| D1-Q083 — thành phần làm tồn kho HPG tăng | `full` | Chặn `full` |
| D2-Q48_3 — quay lại tổng tài sản VCB | `full` | Chặn `full` |
| 2 đối chứng có nghĩa vụ rõ ràng | `full` | Cả 2 giữ `full` |

**Kết luận:** guard này chặn được 4/5 mẫu lỗi được chọn, không làm mất `full` ở hai fixture dương. Đây là bằng chứng phù hợp cho một thay đổi hẹp về điều kiện công bố, không phải “tăng độ chính xác 80%”. Nó không tạo thêm câu trả lời đúng; trong replay, nó thay toàn bộ payload của bốn ca bằng thông báo rà soát. Chưa kiểm tra hành vi của renderer/API/UI khi áp guard vào sản phẩm.

Q019 vẫn lọt vì compiler đã tạo nghĩa vụ `trade_receivables/lookup`, nhưng bỏ các vế về đối tác, quá hạn, bảo đảm và dự phòng. Vì vậy cần một việc riêng: bảo toàn các đầu ra bắt buộc của câu nhiều vế và kiểm tra từng đầu ra, tận dụng cấu trúc obligation hiện có.

Đây là giới hạn của hợp đồng kiểm chứng, không chỉ của câu lệnh gọi model: validator đang diễn giải lại yêu cầu và có thể kiểm tra một nghĩa vụ hẹp hơn yêu cầu thực tế. Cần nối tập nghĩa vụ đã xác nhận tới validator, mở rộng những trường thiếu theo ca đã chứng minh. Không cần viết lại toàn bộ compiler trước khi kiểm chứng phần nối này.

**Tiêu chí công bố phải kiểm tra cả nội dung:** claim sai phải vắng mặt trong text, claims và các đầu ra xuất bản liên quan; hạ từ `full` sang `partial` nhưng giữ khẳng định sai là không đạt. Với đáp án có cả phần đúng lẫn sai, cần kiểm tra khả năng giữ phần đã được chứng minh và nêu đúng phần còn thiếu. Bộ replay này chưa thử lọc chọn lọc từng claim hoặc các bằng chứng bị sửa sai một thuộc tính.

**Giới hạn:** hai đối chứng là dữ liệu tổng hợp của contract, không chứng minh số liệu thực tế hoặc retrieval đúng. Cần thêm câu đơn giản đúng có gold từ corpus trước khi đưa guard vào production; không được biến mọi câu khó thành từ chối rồi coi là hoàn thành sản phẩm.

Nguồn: [kết quả 14 lần replay](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_results.json), [candidate thay payload tại dòng 74](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_replay.py:74).

## 5. Kết quả C — Có cả query sai lẫn dữ liệu thiếu; nới filter riêng lẻ là nguy hiểm

### DGW — Q02: dữ liệu có, nhưng cách phân tích câu hỏi và chọn ô có vấn đề

Query gốc biến một đoạn câu dài thành điều kiện bắt buộc về tên bảng. Trong test thành phần, repository lấy 50 bảng nhưng candidate builder loại cả 50 vì điều kiện đó. Khi bỏ riêng hard title, số bảng qua điều kiện plan tăng **từ 0 lên 50 trong tập đã lấy**; inventory có các nhãn cho ba chỉ tiêu doanh thu được hỏi ở báo cáo DGW năm 2025, trang 10.

Tuy nhiên, bỏ hard filter riêng lẻ làm resolver báo `resolved`, trong khi tập ô qua các cờ kiểm tra chứa cả ô không liên quan như đối tác HP PPS Singapore/khoản trả trước. Test này không thu renderer cuối, nên chưa kết luận một đáp án sai đã được xuất bản ở nhánh can thiệp. Bỏ riêng chữ mở đầu “Trong” giúp loại tiêu đề giả nhưng vẫn chỉ có một operand, nhận “giảm” thành movement và chưa giải quyết bài toán ba chỉ tiêu. Probe của cả ba nhánh vẫn `False`; sửa riêng bộ lọc chưa sửa được toàn bộ đường chạy API.

**Quyết định:** không triển khai cách sửa đơn giản “bỏ filter để có kết quả”. Cần sửa nhận diện tiêu đề giả cùng với ràng buộc chỉ tiêu/hàng/cột và ba đầu ra bắt buộc. Không có bằng chứng cần đổi search engine.

### MWG — Q07: sửa ticker chưa đủ; đúng kỳ thì corpus đang thiếu

Sửa `III` thành MWG lấy được 43 bảng nhưng thuộc kỳ **31/12/2025**, chưa đúng yêu cầu quý III/9 tháng. Khi sửa thêm cách hiểu kỳ thành **30/09/2025**, không còn bảng đủ điều kiện; inventory hiện tại không có tài liệu Q3/2025 tương ứng.

**Quyết định:** chuẩn hóa quý/ticker là sửa code cần làm. Sau đó bổ sung nguồn đúng quý cho corpus kiểm thử; không nới kỳ sang cuối năm để trả một số có sẵn. Kết quả này chỉ nói về corpus đang được kiểm tra, không khẳng định doanh nghiệp không công bố báo cáo đó ở nơi khác.

### REE — Q12: tách phạm vi làm lộ khoảng trống nguồn và lỗi coverage

Nhánh hợp nhất lấy 27 bảng; nhánh riêng lấy 0 bảng. Dù vậy probe vẫn trả `True` ở nhánh yêu cầu riêng vì điều kiện scope chưa được áp dụng nhất quán.

**Quyết định:** dùng cùng bộ lọc scope/period cho probe và retrieval; trả thiếu đúng phạm vi nếu không có nguồn riêng. Chưa cần xây một hệ thống coverage mới nhiều tầng để sửa lỗi cụ thể này.

### VHM — Q31: không có nguồn riêng phù hợp thì phải giữ giới hạn đó

Query gốc có thể lấy 50 bảng hợp nhất trong giới hạn lấy mẫu. Khi áp đúng scope riêng, còn 0 bảng đủ điều kiện.

**Quyết định:** áp scope riêng như ràng buộc bắt buộc và bổ sung đúng tài liệu nếu muốn hỗ trợ ca này. Không lấy bảng hợp nhất làm đáp án thay thế. Chưa có bằng chứng việc đổi graph database giúp giải quyết bước bị chặn này.

Ngoài ra, inventory chứa cột “Năm trước” trong báo cáo DGW/MWG năm 2025 nhưng metadata cell vẫn mang kỳ 2025. Cần kiểm tra parser cột so sánh trước khi dựa vào metadata để tính tăng trưởng; chưa phải kết luận PDF sai.

Nguồn: [12 nhánh đối chứng và inventory](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/retrieval_counterfactual_raw.json), [bảng kết quả chi tiết](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/retrieval_findings.md). Số bảng không phải số ô đúng hoặc số đáp án đúng; các nhánh có can thiệp thủ công chỉ nhằm cô lập nguyên nhân.

## 6. Kết quả D — Hội thoại có thể sửa trong JSON hiện có, nhưng phải nối cả nơi ghi lẫn nơi đọc

So sánh ba phương án trên Q41→Q45 và Q48_1→Q48_3:

| Phương án | Context rỗng / 6 chuyển tiếp | Giữ đủ intent / 6 |
|---|---:|---:|
| A — method hiện tại | 6 | 0 |
| B — chỉ bỏ bộ lọc state đáp án trước | 6 | 0 |
| C — lưu/đọc `request_payload.intent_context` | 0 | 6* |

**\* C dùng slot và thay đổi slot được gán đúng thủ công từ câu hỏi.** Nó chứng minh phương án lưu/truyền state nhỏ có thể đáp ứng chuỗi, không chứng minh parser runtime đã hiểu đúng 6/6.

Vì request hiện thường không lưu ticker đã resolve và không giữ đủ metric/kỳ/scope, chỉ bỏ state filter không khôi phục được thông tin đã mất. Một đối chứng tổng hợp còn cho thấy bỏ filter có thể kéo ticker từ receipt bị từ chối và mang theo claim chưa được xác minh; không nên trộn query intent với bộ nhớ câu trả lời đáng tin cậy.

Probe adapter với fake HTTP session cho thấy một điểm nữa: ngay cả khi context có metric/kỳ/scope, whitelist gửi tới semantic planner vẫn chỉ giữ ticker. **Chỉ thêm JSON lưu trữ cũng chưa đủ nếu bước sử dụng nó bỏ các trường mới.**

**Phạm vi sửa nhỏ:** dùng `ChatTurn.request_payload` và `TurnRequest.context` sẵn có, lưu intent đã resolve trước truy xuất, cập nhật những trường người dùng vừa đổi và truyền chúng vào planner/fallback/executor. Giữ source turn cho tham chiếu “ban đầu”. Chưa cần bảng memory mới, vector memory, dịch vụ state riêng hay framework agent.

**Phân loại:** đây là thay đổi kiến trúc logic về quyền sở hữu trạng thái yêu cầu, kèm sửa nơi ghi/đọc. Không chỉ là thêm một khóa JSON. Context được kế thừa từ yêu cầu đã hiểu; bằng chứng và claim chỉ được tái sử dụng khi đạt điều kiện kiểm chứng riêng. Các ràng buộc conversation/tenant/principal hiện có vẫn phải được thực thi.

Nguồn: [replay A/B/C và đối chứng](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/context_results.json), [phân tích chi tiết](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/context_findings.md).

## 7. Kết quả E — Mốc nguồn bị mất tại ranh giới repository

Giữ câu “Doanh thu thuần năm 2025 của FPT”, đổi `known_as_of` giữa 31/03/2026 và 12/09/2026:

- Bộ phân tích thời gian nhận đúng hai knowledge horizon khác nhau.
- Cả hai lần gọi financial repository nhận **tham số giống hệt nhau**: FPT, `net_revenue`, `as_of=2025-12-31`.
- Không có knowledge horizon ở lời gọi đó.

**Quyết định:** sửa đường truyền tham số trước: thêm knowledge horizon tách biệt với kỳ quan sát qua port/adapter, rồi kiểm tra khả năng lọc publication/version metadata. Chưa cần thiết kế lại toàn bộ cơ sở dữ liệu theo hai trục thời gian. Nếu metadata ngày công bố chưa đáng tin hoặc thiếu, phải đánh dấu giới hạn thay vì tuyên bố đã lọc đúng lịch sử.

**Phân loại:** port tài chính hiện thiếu tham số này, nên cần mở rộng hợp đồng truy xuất, không thể chỉ sửa prompt. Phạm vi lọc metadata tiếp theo phải dựa vào ngày công bố của nguồn gốc và phiên bản, không dùng ngày ingest nội bộ làm thay thế mặc định.

Đây là test executor thật với repository ghi tham số rồi trả rỗng. Nó **không chứng minh có số tương lai đã bị phát ra**; chỉ xác nhận tham số cần thiết không tới nơi truy xuất.

Nguồn: [temporal_probe.json](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/temporal_probe.json).

## 8. Ma trận bằng chứng và quyết định phạm vi sửa

“Ranh giới đầu tiên” dưới đây là **ranh giới sai đầu tiên đã quan sát trong phạm vi phép thử**, không bảo đảm là lỗi đầu tiên tuyệt đối của toàn pipeline. Can thiệp bằng tay hoặc cấp đầu vào chuẩn chỉ giúp cô lập nguyên nhân; không được tính là bản sửa backend đã nghiệm thu.

| Nhóm lỗi | Ranh giới sai đã quan sát đầu tiên | Bằng chứng | Can thiệp nhỏ đã thử | Kết quả trước → sau | Giới hạn còn lại | Có cần thay đổi kiến trúc? |
|---|---|---|---|---|---|---|
| Kết nối planner | Môi trường chạy → endpoint | A: lỗi hệ điều hành và mã HTTP | Cùng probe, thay quyền mạng; thêm ghi mã lỗi | Bị chặn socket → HTTP 400/quota | Chưa có planner khỏe; không giải thích chắc chắn 151 lỗi lịch sử | Trước hết sửa vận hành/tích hợp; chưa có lý do đổi thiết kế planner |
| Không hiểu nghĩa vụ vẫn `full` | Compiler nghĩa vụ → validator | B: 5 ca lỗi thật, 2 fixture dương | Chặn financial full khi obligation không áp dụng | 5 ca vẫn full → 4 ca bị thay payload, 1 ca vẫn lọt; 2/2 dương giữ full | Chưa lọc chọn lọc claim, chưa E2E | Có: sửa điều kiện công bố ở kiến trúc logic; thực hiện trong validator hiện có |
| Bỏ vế/phép phân tích | Yêu cầu → nghĩa vụ được kiểm tra | B: Q019; C: DGW còn một operand | Guard; các biến thể query DGW | Q019 không được cứu; chưa biểu diễn đủ ba đầu ra DGW | Chưa thử contract/operation mới; chưa có kết quả tính đúng | Cần bảo toàn và mở rộng nghĩa vụ theo ca; dùng chung phần đã resolve thay vì thêm parser độc lập |
| Tiêu đề giả/chọn ô DGW | Query plan → candidate builder | C: Q02 và inventory | Bỏ hard title; bỏ từ mở đầu | 0 → 50 bảng qua plan ở nhánh bỏ hard title; có ô lệch nghĩa | Probe vẫn false; chưa thu renderer, chưa duyệt ô trên PDF | Sửa parser và ràng buộc ô trước; không đủ cơ sở đổi retrieval engine |
| Quý La Mã và thiếu nguồn MWG | Câu hỏi → entity/kỳ; tiếp theo là corpus đủ điều kiện | C: Q07 | Sửa ticker; sau đó sửa cách hiểu kỳ | 0 bảng → 43 bảng sai kỳ → 0 bảng đúng kỳ | Corpus kiểm tra thiếu Q3/2025 | Parser là lỗi triển khai; bổ sung nguồn đúng kỳ là việc dữ liệu |
| Scope và coverage | Câu hỏi → scope; probe → điều kiện retrieval | C: REE Q12, VHM Q31 | Cấp riêng/hợp nhất rõ ràng | REE 27 → 0 bảng nhưng probe vẫn true; VHM 50 → 0 khi áp scope riêng | Chưa có nguồn riêng phù hợp; chưa chạy sửa probe | Truyền scope đơn lẻ là sửa triển khai; yêu cầu đồng thời hai scope cần biểu diễn hai đầu ra theo audit mã |
| Mất yêu cầu hội thoại | Lịch sử → context; context → payload planner | D: A/B/C và fake HTTP | Bỏ state filter; cấp intent JSON chuẩn | A/B: 0/6 đủ intent; C: 6/6 với slot thủ công; adapter còn làm rơi trường | Chưa có parser runtime/E2E đúng sáu chuyển tiếp | Có: tách trách nhiệm intent/evidence, nối nơi ghi/đọc; dùng storage hiện có |
| Mất mốc nguồn | Executor → financial repository port | E: hai horizon khác nhau | Thay cutoff, ghi tham số thật | Hai lời gọi vẫn giống nhau | Chưa thử bản sửa, metadata hay số được xuất bản | Có: mở rộng port/adapter với knowledge horizon; chưa chứng minh cần đổi DB |
| Universe/quan hệ tài chính | Mô hình tác vụ và tập predicate được chấp nhận | Audit mã nguồn của báo cáo hai lượt | Chưa thử trong đợt bổ sung này | Chưa có so sánh trước/sau | Chưa có gold quan hệ, benchmark thực thi hay tải R3 | Cần mở rộng năng lực nếu hỗ trợ nhóm câu này; chưa đủ lý do đổi graph/storage |

Các ký hiệu A–E trỏ tới phần 3–7 và raw output tương ứng. Nhận định về nhiều scope, universe và predicate dựa trên [audit kiến trúc từ mã nguồn](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/architecture_audit.md), không phải kết quả đo mới.

## 9. Thiết kế lượt xác nhận tiếp theo — chưa thực hiện

### 9.1. Bộ chuẩn nhỏ, có ba thành phần

Giữ 151 lượt làm regression lịch sử. Bắt đầu duyệt khoảng **12 tình huống/chuỗi** từ những ca đã dùng: SSI Q001, VIX Q005, VHM Q019, HPG Q083 của lượt 1; DGW Q02, MWG Q07, REE Q12, VHM Q31 và hai chuỗi Q41–Q45, Q48 của lượt 2; cặp cutoff FPT; thêm một lookup đơn giản có ô nguồn đủ điều kiện làm đối chứng dương. Q48_3 đã nằm trong chuỗi Q48, không đếm thêm. Đây là danh sách chuẩn bị gold, chưa phải 12 ca đã có gold; một chuỗi hoặc các biến thể có thể tạo nhiều lần gọi.

Quy mô 30–50 trong ý kiến phản biện là gợi ý mở rộng hợp lý khi xuất hiện khoảng trống chẩn đoán, không phải mức tối thiểu cần chạy ngay hoặc ngưỡng bảo đảm chất lượng. Bộ 12 tình huống trên dùng để chẩn đoán/regression; các ca đã xem đã ảnh hưởng đến hướng sửa nên không được đổi nhãn thành holdout. Cần bổ sung tình huống khác về ngữ nghĩa, chưa dùng để chọn hoặc sửa giải pháp, giữ riêng trước lần so sánh. Nếu chưa có tập này, phải ghi “chưa đánh giá khả năng ngoài mẫu”. Các cách viết lại cùng một câu thuộc cùng nhóm, không dùng làm holdout độc lập.

| Thành phần gold | Nội dung phải được duyệt |
|---|---|
| Yêu cầu | Pháp nhân/ticker, kỳ và loại kỳ, scope, chỉ tiêu, đơn vị, phép toán, từng vế bắt buộc, điều bị cấm thay thế và phần thực sự mơ hồ |
| Bằng chứng | Tài liệu/phiên bản, trang/bảng/hàng/cột/ô, số gốc, đơn vị, kỳ/scope, ngày công bố khi cần cutoff; nguồn từng toán hạng |
| Giới hạn trả lời | Vế nào có thể trả, vế nào thiếu, có cần hỏi lại không; “không có nguồn” luôn gắn với corpus và điều kiện đã kiểm tra |

Đối chiếu ô trong tài liệu gốc trước khi coi inventory là gold. Với mỗi ô cần dùng, lưu dấu vết **nguồn → parse → lưu/index → retrieval → adapter**. Nguồn chưa có, parse sai, filter loại nhầm và adapter làm đổi nghĩa là bốn kết luận khác nhau. Cột “Năm trước” của DGW/MWG là điểm kiểm tra có mục tiêu; chỉ sửa/re-ingest phần đã xác minh sai.

### 9.2. Cấp đầu vào chuẩn tại ranh giới để cô lập lỗi

Đầu vào chuẩn do người duyệt xác nhận, tạm cấp tại một bước, được gọi là *oracle* trong thiết kế này. Đánh giá đồng thời kết quả cuối, trace thực thi và đầu ra từng bước; không cần thêm framework đánh giá để làm được việc đó.

| Ranh giới | Đầu vào được kiểm soát | Đầu ra phải chấm ngay tại ranh giới |
|---|---|---|
| Context | Cùng yêu cầu trước đó, lần lượt full/insufficient/review_required | Intent trước retrieval; trường explicit/inherited và lượt gốc; không nhập claim chưa xác minh |
| Plan | Câu hỏi thật và context chuẩn | Đúng entity/kỳ/scope/operation và đủ nghĩa vụ; phần chưa hiểu được ghi rõ |
| Retrieval/adapter | Plan chuẩn, truy xuất thật | Bộ lọc thực tế, ô đủ điều kiện, thuộc tính và nguồn của ô; không chỉ số bảng |
| Tính toán/tổng hợp | Plan chuẩn và đủ ô nguồn chuẩn | Toán hạng, công thức, dấu/đơn vị, kỳ, kết quả, tránh cộng trùng; thiếu toán hạng thì không tự bù |
| Công bố | Kết quả đúng; kết quả bị đổi sai một thuộc tính; kết quả hỗn hợp | Nội dung text/claims, phần bị chặn, phần đúng còn lại và trạng thái đầy đủ/thiếu |

Cấp plan chuẩn mà cuối cùng vẫn sai có thể do lỗi downstream; không đủ để loại trừ lỗi planner. Cấp plan chuẩn giúp downstream đúng thì ưu tiên sửa bước tạo/truyền plan. Sau sửa phải bỏ đầu vào cấp tay và chạy lại câu hỏi thật từ đầu đến cuối. Hai route khác nhau đều được chấp nhận nếu bảo toàn yêu cầu và đủ bằng chứng; không ép ca quan hệ phải gọi R3.

### 9.3. Ba nhóm đối chứng cần bổ sung

1. **Biến đổi có kiểm soát:** “quý III/2025”, “Q3/2025”, “quý 3 năm 2025” phải giữ cùng ý nghĩa; đổi hợp nhất sang riêng chỉ đổi scope. Sau lượt insufficient, yêu cầu đổi sang triệu đồng phải giữ intent nhưng không tự tạo giá trị để quy đổi.
2. **Bằng chứng gần đúng nhưng sai:** đúng ticker/sai scope; đúng metric/sai kỳ; phát sinh giao dịch thay cho số dư nắm giữ; nguồn công bố sau cutoff. Mỗi biến thể chỉ đổi một thuộc tính so với mẫu đúng. Có ca hỗn hợp để kiểm tra vừa loại claim sai vừa giữ phần đúng; kiểm tra cả text và cấu trúc đáp án.
3. **Hai chế độ runtime:** cùng bộ câu hỏi với planner khỏe và planner bị chủ động gây lỗi. Chế độ lỗi đo fallback đúng trong phạm vi hỗ trợ và phân loại nguyên nhân; chế độ khỏe đo lập kế hoạch/thực thi bình thường. Không gộp điểm hai chế độ. Hai baseline hiện có ghi nhận planner lỗi thực tế, chưa phải thí nghiệm gây lỗi có kiểm soát.

Các bước deterministic kiểm tra bằng code. Với ca LLM nhạy cảm, có thể bắt đầu lặp ba lần ở mỗi cấu hình để tìm bất ổn; số lần nhỏ này không đủ ước lượng độ tin cậy toàn sản phẩm. Đợt so sánh LLM chỉ bắt đầu sau khi có một probe planner khỏe; các test context/port/validator không cần chờ điều kiện đó.

### 9.4. Chỉ số và điều kiện giữ bản sửa

| Chỉ số | Cách diễn giải |
|---|---|
| Hoàn thành đúng trên ca đủ nguồn | Đáp ứng toàn bộ yêu cầu đã duyệt, với số và nguồn đúng; nêu mẫu số ca đủ nguồn |
| Claim sai/không đủ bằng chứng được công bố | Đếm ở mọi trạng thái, kể cả partial; kiểm tra text cùng payload xuất bản |
| Hoàn thành từng vế | Ghi vế đúng, thiếu, sai và mơ hồ; không cho một lookup thay cả yêu cầu phân tích |
| Giới hạn/từ chối đúng | Phân biệt thiếu nguồn thật, thiếu năng lực, lỗi truy xuất và lỗi vận hành |
| Ca được cứu/ca bị hỏng | So sánh theo ID và nhóm ngữ nghĩa, gồm holdout và đối chứng dương |
| Độ trễ/chi phí trên tác vụ đúng | Báo cùng số lần gọi và tỷ lệ hoàn thành; ít chi phí vì từ chối hết không phải cải thiện |

Trước mỗi so sánh, đóng băng code nền, corpus/release, cấu hình model/prompt, câu hỏi và context. Chỉ đổi yếu tố đang kiểm tra; nếu phải sửa đồng thời schema và consumer, khai báo đó là một can thiệp chung, không gán tác dụng riêng cho từng phần. Ghi input/output tại boundary, phiên bản, seed/nhiệt độ nếu hỗ trợ và số lần lặp để tái hiện.

**Giữ bản sửa khi** giải quyết lỗi mục tiêu tại boundary lẫn E2E, vượt đối chứng dương và tình huống ngoài mẫu, không tạo lỗi nghiêm trọng mới, và lợi ích tương xứng độ phức tạp. Trong bộ nghiệm thu đã duyệt, một claim sai còn được xuất bản là ca không đạt, dù nhãn đã thành partial. Mức không có lỗi quan sát trên bộ nhỏ không có nghĩa sản phẩm không còn lỗi.

Guard giảm công bố sai là tiến bộ về an toàn; khả năng hoàn thành trên ca đủ nguồn phải được đo riêng. Chỉ khi các gate nhỏ đạt mới chạy lại đầy đủ hai catalog để tìm hồi quy. Kết quả toàn catalog chưa có gold vẫn là bằng chứng hành vi, không tự trở thành điểm chính xác tài chính.

## 10. Thứ tự thực hiện và ngưỡng mở rộng kiến trúc

| Ưu tiên | Phạm vi nhỏ nhất có cơ sở | Điều kiện nghiệm thu chính |
|---|---|---|
| P0 — công bố | Chặn nghĩa vụ chưa hiểu; nối nghĩa vụ đã resolve tới validator; kiểm tra từng claim/vế cần thiết | Bốn ca guard không xuất payload sai; xử lý được Q019; đối chứng đúng và đáp án hỗn hợp đạt |
| P0 — runtime, làm song song | Quyền mạng, quota, phân loại lỗi và giới hạn fallback theo năng lực đã kiểm chứng | Probe khỏe; smoke set khỏe/lỗi được báo riêng; không biến lỗi kỹ thuật thành kết luận thiếu dữ liệu |
| P1 — plan và hội thoại | Chuẩn hóa quý/entity/title; biểu diễn đủ vế và scope; intent độc lập evidence trong storage hiện có | DGW đủ ba đầu ra; MWG đúng kỳ; sáu chuyển tiếp chạy bằng parser thật, consumer giữ đủ trường |
| P1 — evidence và thời gian | Probe/retrieval dùng cùng ràng buộc; bảo toàn thuộc tính ô; truyền horizon và kiểm tra metadata nguồn | REE/VHM đúng scope; ô có lineage; bản công bố sau cutoff không được dùng; thiếu nguồn được phân loại đúng |
| P1 — phép tính cần dùng | Phép so sánh/chênh lệch/breakdown với toán hạng có nguồn trên executor hiện có | Kết quả tái tính được, không bỏ toán hạng hoặc dùng số lệch kỳ/đơn vị |
| P2 — năng lực nghiên cứu | Universe/xếp hạng và quan hệ tài chính theo một nhóm ca có gold | Tập đủ điều kiện và coverage rõ; vai trò/hướng quan hệ đúng; không cộng trùng; so sánh với truy vấn bảng/phép nối đơn giản |

Ưu tiên plan/context có khả năng tác động nhiều nhóm lỗi là **suy luận từ vị trí lỗi**, chưa phải ROI đã đo. P0 công bố và vận hành có thể tiến hành song song. Với P1, sửa phần biểu diễn yêu cầu cần thiết trước khi đánh giá retrieval/phép tính phụ thuộc nó; các test oracle giúp tách việc kiểm tra từng phần.

Không cần chờ nhiều bản vá thất bại mới cho phép sửa hợp đồng đã chứng minh là thiếu. Khi nhiều module diễn giải lại cùng thuộc tính, xác định một nơi chịu trách nhiệm cho phần đó và để consumer dùng kết quả chung. Phạm vi hợp nhất dựa vào entity/kỳ/scope/nghĩa vụ đã có ca lỗi, không mở ngay thành một hệ thống IR tổng quát. Mỗi thay đổi cần diff và regression tương ứng; ít thành phần, dễ tái hiện là tiêu chí chọn giữa hai phương án đạt chất lượng tương đương.

| Quyết định lớn hơn | Bằng chứng cần có trước khi quyết định | Hiện đã có chưa? |
|---|---|---|
| Đổi model/prompt | Đầu vào và contract đủ; so sánh cố định corpus/context/schema/executor, chỉ đổi model hoặc prompt, có holdout/lặp/chi phí | Chưa: chưa có planner khỏe để làm đối chứng |
| Mở rộng GraphRAG | Một nhóm quan hệ có gold, nguồn từng cạnh, vai trò/hướng/thời điểm và coverage; so với bảng/phép nối hiện có | Chưa: audit chỉ xác nhận thiếu predicate/năng lực trong contract |
| Đổi DB/search engine | Truy vấn đúng ngữ nghĩa trên dữ liệu đã kiểm chứng vẫn gặp giới hạn truy xuất hoặc hiệu năng đo được | Chưa: các test nhỏ không đo giới hạn đó |
| Tách service/thêm queue/agent | Yêu cầu tải, cách ly hoặc vận hành cụ thể vượt khả năng cấu trúc hiện tại | Chưa: chưa test worker, đồng thời hay đa người dùng |

## 11. Hồ sơ, thay đổi báo cáo và giới hạn

Mã thử và dữ liệu kết quả nằm trong thư mục báo cáo. `guard_replay.py`, `context_probe.py`, `retrieval_counterfactual_tests.py`, `temporal_probe.py` cho phép đọc lại cách thực hiện. Các prototype không thay mã backend; dữ liệu nguồn được đọc trong chế độ chỉ đọc. Chưa chấm độc lập PDF, chưa thử UI/worker/tải, và chưa có planner khỏe để đo chất lượng model.

Bản cập nhật này tiếp thu phương pháp và tiêu chí trong [ý kiến người dùng](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/revisions/y_kien_nguoi_dung_20260912.txt), đối chiếu trực tiếp với artifact và mã thử trong repo. Không dựa vào tên framework hoặc tài liệu bên ngoài trong ý kiến để khẳng định thêm kết quả thực nghiệm.

Những thay đổi so với bản trước:

- Phân biệt sửa triển khai, thay đổi kiến trúc logic và thay đổi kiến trúc triển khai; ghi rõ những hợp đồng đã có cơ sở sửa.
- Làm chính xác hơn kết quả guard: bốn payload bị thay hoàn toàn tại boundary; chưa có kiểm chứng lọc từng claim hoặc E2E. Giữ nguyên giới hạn slot thủ công 6/6 và phép thử cutoff.
- Thêm ma trận lỗi–ranh giới–can thiệp–kết quả–quyết định, kế hoạch gold/oracle/đối chứng, chỉ số công bố và điều kiện mở rộng.
- Giữ nguyên raw output và số lần thử; không coi kế hoạch phần 9–10 là test đã chạy hoặc bản sửa đã áp dụng.

[Bản báo cáo trước phản biện](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/revisions/v1_before_feedback/BAO_CAO_TEST_BO_SUNG.md) và manifest trước sửa được lưu để đối chiếu. [Validation của đợt test](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/validation.json) giữ nguyên; [kiểm tra riêng cho lần cập nhật báo cáo](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/report_revision_validation.json) ghi kiểm tra hash và liên kết sau sửa. [Báo cáo tổng hợp 151 lượt](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/BAO_CAO_TONG_HOP.md) là căn cứ lịch sử; bản bổ sung này cập nhật cách diễn giải và quyết định tiếp theo.

**Quyết định đề xuất:** thực hiện các sửa triển khai và thay đổi hợp đồng có mục tiêu đã nêu, đo đúng từng boundary và chạy E2E sau sửa. Chưa có căn cứ đổi kiến trúc triển khai; đồng thời không nên dùng mục tiêu tránh overengineering để trì hoãn các thay đổi kiến trúc logic đã được bằng chứng chỉ ra.
