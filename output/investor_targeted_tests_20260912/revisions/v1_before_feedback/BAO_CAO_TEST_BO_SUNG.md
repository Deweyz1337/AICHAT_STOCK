# Báo cáo test bổ sung để chọn phạm vi sửa nhỏ

**Ngày:** 12/09/2026. **Commit kiểm tra:** `20ab76b4c578037f820f9948a7f2a3e531111f2f`.

## 1. Kết luận và điều chỉnh hướng thực hiện

**Chưa có căn cứ để tái kiến trúc lớn.** Các thử nghiệm ủng hộ sửa từng điểm trong pipeline hiện có: điều kiện công bố `full`, nhận diện kỳ/ticker/phạm vi, trạng thái yêu cầu trong hội thoại và truyền ngày giới hạn nguồn. Đồng thời cần bổ sung đúng những tài liệu còn thiếu, thay vì coi mọi `insufficient` là lỗi thuật toán.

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

Thử một thay đổi duy nhất trong bộ nhớ: với câu trả lời tài chính `full`, nếu compiler hiện tại không tạo được nghĩa vụ kiểm chứng áp dụng, chuyển sang `review_required` (cần rà soát) thay vì cho qua nguyên trạng.

| Ca replay | Validator hiện tại | Có guard thử nghiệm |
|---|---|---|
| D1-Q001 — tiền gửi nhà đầu tư SSI | `full` | Chặn `full` |
| D1-Q005 — danh mục VIX, giá trị và lời/lỗ | `full` | Chặn `full` |
| D1-Q019 — đối tác và chất lượng phải thu VHM | `full` | **Vẫn lọt** |
| D1-Q083 — thành phần làm tồn kho HPG tăng | `full` | Chặn `full` |
| D2-Q48_3 — quay lại tổng tài sản VCB | `full` | Chặn `full` |
| 2 đối chứng có nghĩa vụ rõ ràng | `full` | Cả 2 giữ `full` |

**Kết luận:** guard này chặn được 4/5 mẫu lỗi được chọn, không làm mất `full` ở hai fixture dương. Đây là bằng chứng phù hợp cho một bản sửa hẹp ở validator, không phải “tăng độ chính xác 80%”. Nó không tạo thêm câu trả lời đúng; chỉ giảm khẳng định không được kiểm chứng.

Q019 vẫn lọt vì compiler đã tạo nghĩa vụ `trade_receivables/lookup`, nhưng bỏ các vế về đối tác, quá hạn, bảo đảm và dự phòng. Vì vậy cần một việc riêng: bảo toàn các đầu ra bắt buộc của câu nhiều vế và kiểm tra từng đầu ra, tận dụng cấu trúc obligation hiện có.

**Giới hạn:** hai đối chứng là dữ liệu tổng hợp của contract, không chứng minh số liệu thực tế hoặc retrieval đúng. Cần thêm câu đơn giản đúng có gold từ corpus trước khi đưa guard vào production; không được biến mọi câu khó thành từ chối rồi coi là hoàn thành sản phẩm.

Nguồn: [kết quả 14 lần replay](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_results.json).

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

Nguồn: [replay A/B/C và đối chứng](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/context_results.json), [phân tích chi tiết](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/context_findings.md).

## 7. Kết quả E — Mốc nguồn bị mất tại ranh giới repository

Giữ câu “Doanh thu thuần năm 2025 của FPT”, đổi `known_as_of` giữa 31/03/2026 và 12/09/2026:

- Bộ phân tích thời gian nhận đúng hai knowledge horizon khác nhau.
- Cả hai lần gọi financial repository nhận **tham số giống hệt nhau**: FPT, `net_revenue`, `as_of=2025-12-31`.
- Không có knowledge horizon ở lời gọi đó.

**Quyết định:** sửa đường truyền tham số trước: thêm knowledge horizon tách biệt với kỳ quan sát qua port/adapter, rồi kiểm tra khả năng lọc publication/version metadata. Chưa cần thiết kế lại toàn bộ cơ sở dữ liệu theo hai trục thời gian. Nếu metadata ngày công bố chưa đáng tin hoặc thiếu, phải đánh dấu giới hạn thay vì tuyên bố đã lọc đúng lịch sử.

Đây là test executor thật với repository ghi tham số rồi trả rỗng. Nó **không chứng minh có số tương lai đã bị phát ra**; chỉ xác nhận tham số cần thiết không tới nơi truy xuất.

Nguồn: [temporal_probe.json](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/temporal_probe.json).

## 8. Phạm vi thực hiện đề xuất sau các test này

| Thứ tự | Việc nên làm | Điều kiện dừng/hoàn thành để giữ phạm vi nhỏ |
|---|---|---|
| 0 — cấu hình | Quyền mạng hợp lệ và quota cho provider hiện tại | Một probe lập kế hoạch thành công; chưa đổi model trước khi có đối chứng |
| 1 — guard | Chặn financial `full` khi nghĩa vụ chưa được nhận diện; giữ các chốt metric/source hiện có | 4 mẫu đã chặn tiếp tục bị chặn, các câu đúng có nguồn không bị hạ vô cớ; Q019 thành regression riêng |
| 2 — query và scope | Chuẩn hóa ticker/quý; xử lý title giả; scope thống nhất giữa probe và retrieval; giữ đủ output bắt buộc | DGW lấy đúng ba dòng, loại ô không liên quan; MWG đúng kỳ; REE/VHM không dùng nguồn sai scope |
| 3 — hội thoại | Query intent trong JSON hiện có và nối các consumer | Chạy lại sáu chuyển tiếp bằng parser runtime, không dùng slot thủ công; không truyền claim chưa xác minh |
| 4 — horizon và nguồn | Truyền mốc nguồn riêng, kiểm tra metadata và bổ sung đúng tài liệu thiếu | Hai horizon tới adapter khác nhau; test bản công bố trước/sau mốc; xác minh được nguồn Q3/riêng cần dùng |

Việc cấu hình có thể làm song song các sửa deterministic. Chưa triển khai đồng thời một đợt refactor lớn; mỗi phần cần một diff độc lập và một tập regression nhỏ. Nếu sửa cục bộ bắt đầu lặp lại cùng thông tin giữa nhiều nơi, lúc đó mới đánh giá việc hợp nhất contract sâu hơn bằng số liệu sau sửa.

### Những việc nên hoãn

Chưa có bằng chứng cần thay R1/R2/R3, đổi database/search engine, dựng graph mới, thêm nhiều agent hoặc xây hệ thống memory độc lập. Cũng chưa cần tăng khối lượng test hàng loạt khi provider vẫn không có quota. Xếp hạng toàn ngành và quan hệ tài chính nhiều bước vẫn là yêu cầu cần phát triển riêng sau khi những phần cơ bản được kiểm chứng; các test hiện tại không khẳng định chúng đã được giải quyết.

### Lượt xác nhận tiếp theo, sau khi có sửa

Chạy trước một tập nhỏ gồm: các mẫu guard và câu dương có nguồn; DGW ba dòng; MWG đúng quý; REE/VHM đúng scope; sáu chuyển tiếp hội thoại; cặp nguồn trước/sau cutoff. Chỉ khi các phép thử này qua mới chạy lại đầy đủ hai catalog để kiểm tra hồi quy. Không coi tăng số `full`, tăng số bảng lấy được hoặc từ chối mọi câu là tiêu chí thành công.

## 9. Hồ sơ và giới hạn

Mã thử và dữ liệu kết quả nằm trong thư mục báo cáo. `guard_replay.py`, `context_probe.py`, `retrieval_counterfactual_tests.py`, `temporal_probe.py` cho phép đọc lại cách thực hiện. Các prototype không thay mã backend; dữ liệu nguồn được đọc trong chế độ chỉ đọc. Chưa chấm độc lập PDF, chưa thử UI/worker/tải, và chưa có planner khỏe để đo chất lượng model.

**Kết luận triển khai:** có đủ bằng chứng để chọn các bản sửa hẹp nêu trên; chưa đủ bằng chứng để biện minh cho một đợt thay đổi kiến trúc lớn. Điểm cần sửa trong cách đọc báo cáo trước là tách lỗi sandbox, quota provider và lỗi nghiệp vụ thay vì gộp chúng thành “planner bị hỏng”.
