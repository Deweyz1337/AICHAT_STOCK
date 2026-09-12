# Báo cáo tổng hợp hai đợt kiểm thử AICHAT_STOCK

**Ngày phân tích:** 12/09/2026  
**Phạm vi:** 148 ca kiểm thử, 151 lượt hỏi; backend Chat API v2 local  
**Mục đích:** xác định vấn đề sản phẩm, nguyên nhân kiến trúc và lộ trình hoàn thiện dựa trên bằng chứng.

## 1. Nhận định chính

**Hệ thống đã có nền tảng truy xuất và lưu bằng chứng, nhưng chưa đủ tin cậy để coi câu trả lời tự gắn `full` là đã đáp ứng yêu cầu của nhà đầu tư.** Vấn đề trọng tâm là bảo toàn ý nghĩa câu hỏi từ đầu vào đến kết quả: doanh nghiệp, chỉ tiêu, kỳ, phạm vi báo cáo, loại quan hệ và từng phép tính thường bị mất hoặc đổi giữa các tầng xử lý.

Ba phát hiện quyết định thứ tự cải thiện:

1. **151/151 lượt đều lỗi semantic planner.** Đợt 2 xác nhận nguyên nhân ngoại lệ bên dưới là `ConnectionError` ở cả 53 lượt. Hai bộ đo chủ yếu phản ánh hệ thống trong chế độ fallback; chưa đánh giá được năng lực khi planner hoạt động bình thường.
2. **Cả 9 lượt `full` đều có vấn đề về độ liên quan hoặc độ đầy đủ khi đối chiếu yêu cầu với output/bằng chứng.** Có citation chứng minh hệ thống tìm được một số trong nguồn; không chứng minh số đó trả lời đúng câu hỏi. Đây là lỗi cần ưu tiên chặn trước khi mở rộng tính năng.
3. **Một số thông báo thiếu dữ liệu thực chất đi sau truy vấn sai.** Đợt 2 có trace truy xuất mã `III`/`II` do nhận nhầm số La Mã chỉ quý thành ticker; các chuỗi hội thoại gửi đúng conversation nhưng backend lấy ngữ cảnh rỗng.

Hướng phù hợp nhất là **củng cố luồng hiện có theo một hợp đồng yêu cầu và bằng chứng thống nhất**, tận dụng R1, R2, R3 và các lớp kiểm chứng đã có. Việc đổi model, bổ sung dữ liệu hoặc thay cơ sở dữ liệu đồ thị riêng lẻ chưa giải quyết được những lỗi đã thấy.

## 2. Phạm vi bằng chứng và giới hạn kết luận

| Thuộc tính | Đợt 1 — D1 | Đợt 2 — D2 |
|---|---|---|
| Bộ câu hỏi | 98 câu hỏi nhà đầu tư, nhiều xếp hạng và quan hệ | Precision 50: chỉ tiêu, kỳ, pháp nhân, nguồn, phép tính, ngữ cảnh |
| Số ca / lượt | 98 / 98 | 50 / 53 |
| Cách chạy | Mỗi câu một conversation | Giữ đúng chuỗi Q41–45, Q46, Q48, Q49–50 |
| Mốc thông tin | 12/09/2026 | 12/09/2026; Q22 là 31/03/2026 |
| Cấu hình | E2E local, R1 từ dữ liệu local và R2 đã publish; không fixture | Cùng profile; bổ sung wrapper ghi tham số/return/exception |
| Bằng chứng | HTTP, SSE, snapshot, claims, evidence, routing | Các loại bên trái và 53 trace adapter |

Đợt 2 đã kiểm tra đủ **53 turn ID khác nhau, 45 conversation và các nhóm không bị trộn**. Lỗi mất ngữ cảnh được phân biệt với lỗi bộ chạy tạo nhầm phiên. Không tính lượt smoke test một câu của đợt đầu vào tổng 151.

Đã rà nội dung của toàn bộ 151 lượt và đối chiếu trace/mã nguồn cho các nhóm nguyên nhân. Tuy nhiên:

- Chưa đối chiếu độc lập mọi số với PDF và chưa có bộ đáp án chuẩn được duyệt. Đây là đánh giá vận hành, ngữ nghĩa và kiến trúc; **không phải tỷ lệ chính xác tài chính của toàn sản phẩm**.
- `completed` chỉ là trạng thái hoàn tất luồng. `full`, `partial` là nhãn do chính hệ thống tạo.
- Không có lượt đối chứng provider khỏe. Không thể quy toàn bộ lỗi cho model hoặc kết luận chỉ sửa provider là đủ.
- Hai bộ khác nhau; không diễn giải chênh lệch số `full` là mức cải thiện hay suy giảm qua phiên bản.
- Backend chạy inline local; chưa đo worker/Celery, Redis, đăng nhập, phân quyền đa người dùng, tải đồng thời hoặc trải nghiệm frontend. Độ trễ dưới vài giây trong các lượt lỗi kết nối không phải benchmark hiệu năng khi trả lời đầy đủ.
- Working tree có thay đổi trước khi kiểm thử. Manifest ghi commit và trạng thái file; đợt 1 chưa có snapshot hash đầy đủ để chứng minh tái lập chính xác mọi file chưa commit. Không sửa logic nghiệp vụ trong đợt phân tích này.

## 3. Kết quả định lượng

| Nhãn trả lời | D1: 98 lượt | D2: 53 lượt | Tổng | Tỷ trọng trên 151 lượt |
|---|---:|---:|---:|---:|
| `full` | 8 | 1 | 9 | 6,0% |
| `partial` | 10 | 2 | 12 | 7,9% |
| `insufficient` | 28 | 40 | 68 | 45,0% |
| `clarify` | 20 | 1 | 21 | 13,9% |
| `out_of_scope` | 22 | 5 | 27 | 17,9% |
| `review_required` | 10 | 4 | 14 | 9,3% |
| **Tổng** | **98** | **53** | **151** | **100%** |

Tỷ lệ làm tròn có thể không cộng đúng 100% ở mọi cách hiển thị. Các số đếm được tính lại từ từng tệp Q, không chỉ sao chép báo cáo cũ.

Các chỉ báo bổ sung:

- **151/151 completed; 151/151 semantic planner `request_error`.** D2 có 53/53 trace cause `ConnectionError`.
- **21/21 lượt `full` hoặc `partial` có evidence**, nhưng cả 9 `full` có vấn đề khi rà soát. Điều này chứng minh kiểm tra “có bằng chứng” chưa đủ mạnh.
- **8/9 lượt `full` không có `coverage_qualified_routes`.** Đây là điểm cần làm rõ giữa hợp đồng coverage và hợp đồng publication; trường rỗng tự nó chưa chứng minh không có nguồn.
- Có **23 `missing_entity`**, **21 `multiple_material_coordinates`**, **14 `dash_is_ambiguous_zero_or_missing`**. Chúng là mã triệu chứng, không phải 58 nguyên nhân độc lập.
- Attempted routes: **R2 đơn lẻ 84**, **R1 đơn lẻ 32**, **R1+R2 35**. Không có R3 trong attempted routes công khai. D2 vẫn có một lần probe R3 nhưng không có lần gọi R3 `answer`; bật cờ R3 chưa đồng nghĩa truy vấn quan hệ đã được thực thi bằng R3.

Nguồn tính: [combined_census.json](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/combined_census.json).

## 4. Các vấn đề đã xác nhận

### 4.1. P0 — Nhãn đầy đủ và câu “đã xác minh” tạo mức tin cậy cao hơn bằng chứng thực tế

| Ca | Yêu cầu | Output/bằng chứng được dùng | Vấn đề |
|---|---|---|---|
| D1-Q001 | Tiền gửi của nhà đầu tư tại SSI | Một dòng “Tiền” | Chưa chứng minh đúng loại tiền và chủ thể sở hữu |
| D1-Q002 | Khối lượng giao dịch khách hàng SSI | Dòng “Khác” với đơn vị VND | Sai loại chỉ tiêu cần trả lời |
| D1-Q005 | Cổ phiếu VIX nắm giữ, giá trị, lời/lỗ | Ô “Cổ phiếu” từ bảng giá trị/khối lượng giao dịch thực hiện trong kỳ | Nhầm giao dịch trong kỳ với danh mục nắm giữ, thiếu lời/lỗ |
| D1-Q009 | Công ty BĐS nào vay tại MBB | Một số dư cho vay chiết khấu | Không trả tên đối tác hoặc đúng quan hệ |
| D1-Q019 | Đối tác phải thu VHM và tình trạng khoản phải thu | Tổng phải thu khách hàng | Bỏ các vế đối tác, quá hạn, bảo đảm, gia hạn và dự phòng |
| D1-Q083 | Thành phần nào làm tồn kho HPG tăng | Hai số dư dở dang/thành phẩm của một kỳ | Thiếu nguyên vật liệu, thiếu mức tăng và phép so sánh |
| D1-Q086 | Lợi thế thương mại MSN hiện tại và theo thương vụ | Một số dư đầu kỳ | Thiếu phân bổ theo thương vụ và chưa đáp ứng thời điểm |
| D1-Q098 | Đối tác VIC xuất hiện trong ít nhất hai loại quan hệ | Tổng phải thu chuyển nhượng BĐS | Không có đối tác, không giao tập quan hệ, kỳ hiển thị rỗng |
| D2-Q48_3 | Quay lại tổng tài sản VCB ngày 31/12/2025, hợp nhất | Thu nhập lãi thuần kỳ 31/03/2026 | Sai chỉ tiêu và kỳ sau khi mất ngữ cảnh |

Đây là kết luận về đáp ứng câu hỏi, không phải khẳng định mọi con số trong bảng nguồn đều sai. Riêng D1-Q005, rà evidence cho thấy cần sửa cách diễn giải sơ bộ của báo cáo trước: ô lấy ra thuộc **bảng giao dịch**, không chỉ là “tổng cổ phiếu nắm giữ”.

**Cơ chế đã thấy:** `compile_answer_obligation` không tạo được nghĩa vụ áp dụng cho D1-Q001/Q002/Q005/Q009; validator trả nguyên answer khi `applicable=false`. D1-Q019 chỉ còn một metric `trade_receivables`, operation `lookup`; vì vậy kiểm tra tổng phải thu không bao phủ các vế còn lại.

**Giải pháp:** mỗi vế bắt buộc phải có nghĩa vụ rõ ràng. Chỉ công bố `full` khi mọi nghĩa vụ được đáp ứng bằng nguồn đủ điều kiện và phép tính phù hợp. Một nghĩa vụ chưa hiểu phải trở thành lý do làm rõ/giới hạn, không biến mất khỏi checklist. Tách “đã đối chiếu ô nguồn” với “đã trả lời đầy đủ yêu cầu”.

### 4.2. P0 — Fallback đang gánh toàn bộ lưu lượng khi planner lỗi

Đợt 2 cho thấy `OpenAICompatibleSemanticPlanner.plan` ném `SemanticPlannerUnavailable` với cause `ConnectionError`. Chưa có bằng chứng xác định DNS, proxy, TLS, giới hạn mạng hay endpoint cụ thể là nguyên nhân cuối cùng.

**Giải pháp:** health check từ đúng môi trường backend/worker, phân loại ngoại lệ, một lượt probe tối thiểu và lưu kết quả không chứa secret. Khi provider lỗi, luồng đơn giản đã được kiểm chứng có thể tiếp tục; truy vấn vượt khả năng fallback phải phản ánh giới hạn. Đặt retry hữu hạn và cơ chế tạm ngừng gọi endpoint đang lỗi để tránh lặp vô ích. Đo riêng quality ở chế độ planner khỏe và fallback.

Khôi phục provider là điều kiện để đo công bằng, nhưng hàng rào chống trả lời sai vẫn phải hoạt động độc lập với model.

### 4.3. P1 — Nhận diện doanh nghiệp, kỳ và phủ định bằng từ khóa chưa đủ chính xác

**Bằng chứng trực tiếp từ D2:** tám lượt chọn số La Mã làm ticker chính (Q07/Q08/Q09/Q10/Q29/Q30/Q36/Q41). Q07 truy xuất `ticker=III` thay vì MWG; Q09 gọi R1 cho cả `III` và GMD; Q10 có ticker `II`; Q36 dùng `IV` và đưa ngày mốc 12/09/2026 vào kỳ truy vấn. Q10 còn đưa `financial_expenses` vào tập metric dù câu hỏi yêu cầu không dùng nó thay cho chi phí lãi vay. Tập ticker gửi semantic planner còn có `TRA` tại Q27/Q28/Q35/Q49 dù câu hỏi không yêu cầu doanh nghiệp TRA; đây là tín hiệu nhiễu entity, chưa đồng nghĩa mọi nhánh đều thực sự fetch TRA.

**Giải pháp:** phân tích entity theo ngữ cảnh và danh mục pháp nhân được quản lý; phân biệt số La Mã sau “quý” với ticker mà không cấm toàn bộ chuỗi có thể là mã hợp lệ. Tách rõ yêu cầu khẳng định, phủ định, phép so sánh và các đối tượng được nhắc để loại trừ. Lưu vị trí câu chữ làm căn cứ giải thích từng slot; không biến mọi từ khóa tìm thấy thành chỉ tiêu cần lấy.

### 4.4. P1 — Mất ngữ cảnh là lỗi mô hình trạng thái hội thoại

**8/8 lượt tiếp nối ở D2 nhận context `{}`.** Q42/Q44/Q45 vì vậy hỏi lại ticker; Q48_3 chọn sai chỉ tiêu/kỳ. Bộ chạy đã giữ đúng conversation. Cùng conversation đã được kiểm tra ở cấp giao thức nhưng không được khai thác đầy đủ ở tầng nghiệp vụ.

Mã `conversation_context` chỉ xem các lượt trước có state `full/conditional/partial`; lượt `insufficient` hoặc `review_required` bị bỏ. Nó chủ yếu khôi phục ticker/claims/evidence, chưa bảo toàn đầy đủ chỉ tiêu, khoảng kỳ, phạm vi và phép biến đổi từ yêu cầu.

**Giải pháp:** lưu riêng **trạng thái yêu cầu đã hiểu** và **trạng thái bằng chứng đã có**. Một lần tìm không ra số không được làm mất doanh nghiệp người dùng vừa chỉ định. Các lượt “đổi sang PNJ”, “dùng báo cáo riêng”, “quy đổi sang triệu đồng” là cập nhật một số trường trên kế hoạch trước. Khi không còn kết quả số hợp lệ, vẫn giữ ngữ cảnh và nói chưa thể quy đổi; không tự chọn số khác.

### 4.5. P1 — Phạm vi, pháp nhân và nguồn chưa được giữ xuyên suốt

D2-Q12 cần hai phạm vi riêng/hợp nhất nhưng một nhánh planner chỉ nhận `consolidated=true`. D2-Q31 yêu cầu riêng nhưng probe có `consolidated=null` và coi “BCTC riêng năm 2025” như điều kiện tiêu đề bảng. D2-Q32 hỏi BCTC riêng VIC nhưng evidence có scope hợp nhất, file `VIC_BCTC_HN_2025_KT.pdf`; đoạn trả về không giải quyết đúng đối tác VHM.

**Giải pháp:** định danh pháp nhân và phạm vi phải là ràng buộc bắt buộc trên mọi đầu vào và kết quả. Cho phép nhiều nhánh khi hỏi cả hai phạm vi; không nới ràng buộc chỉ để tìm ra một số. Cụm “riêng quý” phải tách khỏi “báo cáo riêng”. Đối chiếu cùng khoản tại nhiều thuyết minh phải dùng khóa khoản mục/nghĩa vụ và provenance, không cộng các trích dẫn trùng như các khoản mới.

### 4.6. P1 — Các phép tính và quan hệ thường bị thu về tra một ô

D2-Q02 yêu cầu ba chỉ tiêu nhưng planner tạo `point_lookup/scalar`. D1-Q083 cần biến động theo thành phần nhưng trả số dư một kỳ. Nhiều câu giao tập quan hệ, xếp hạng hoặc nối nhiều doanh nghiệp nhận tổng số dư/trích đoạn bảng.

**Giải pháp:** biểu diễn operation bằng kiểu riêng: lookup, breakdown, comparison, period difference, ranking, set intersection, relation traversal, source reconciliation. Mỗi phép toán cần đủ đầu vào trước khi chạy. Phải lưu công thức, số gốc, nguồn từng toán hạng, đơn vị và phạm vi; từ số dư đầu/cuối kỳ không suy ra tiền đã trả hoặc dòng nợ chuyển nhóm khi thiếu bảng biến động.

Một cờ `semantic_validation.passed=true` cũng chưa đủ nếu nghĩa vụ đầu vào bị thu hẹp. D1-Q066/Q067/Q093/Q096 vẫn có những yêu cầu giao quan hệ, tăng trên 50% hoặc tổng hợp nhiều doanh nghiệp chưa thực hiện, trong khi validation dùng `lookup`. Cần đo độ đúng của kế hoạch trước khi đo việc executor làm đúng kế hoạch đó.

### 4.7. P1 — Xếp hạng toàn ngành và R3 chưa thành luồng sản phẩm hoàn chỉnh trong các lượt đo

D1-Q011/Q025/Q029/Q038/Q040/Q042 và các ca khác hỏi ngân hàng/CTCK nào đứng đầu nhưng được yêu cầu một ticker. Đây là khác biệt giữa entity “một công ty” và universe “tập ngân hàng/HOSE”, không phải cùng một trường còn thiếu.

**Giải pháp:** kế hoạch phải có universe, ngày/kỳ, loại báo cáo, tập doanh nghiệp đủ nguồn, phép xếp hạng và số doanh nghiệp bị loại. Chỉ khẳng định “lớn nhất toàn HOSE” khi đủ coverage; nếu chưa đủ, trình bày “trong tập doanh nghiệp có dữ liệu đủ điều kiện”. Với quan hệ, mỗi cạnh cần hướng, loại số, ngày, chủ thể và nguồn; việc cùng đối tác xuất hiện nhiều lần cần kiểm tra định danh trước khi nối.

Mã hiện tại còn có giới hạn tác vụ rõ ràng: `Obligation` chưa biểu diễn universe ngành/sàn; schema semantic R3 mới chấp nhận bốn nhóm quan hệ tổ chức (board, executive, subsidiary, associate), chưa bao phủ quan hệ tài chính cho vay/phải thu/bảo lãnh. Vì thế phục hồi provider cũng chưa tự mở được toàn bộ chuỗi quan hệ nhà đầu tư yêu cầu.

Chưa có đủ dữ liệu để kết luận storage R3 bị hỏng hay cần đổi graph database. Ưu tiên mở rộng hợp đồng predicate có hướng rồi xác minh từ intent → route → coverage → execute trên một tập quan hệ nhỏ có gold.

### 4.8. P1/P2 — Thông báo thiếu dữ liệu gộp nhiều loại thất bại

`insufficient_data` xuất hiện 35 lượt nhưng có thể do sai ticker, sai điều kiện bảng, thiếu period/scope, nguồn chưa eligible hoặc thiếu tài liệu thật. D1 có 21 ca `multiple_material_coordinates`; cần kiểm tra đó là mơ hồ thật hay các ràng buộc đã có trong câu hỏi bị bỏ.

**Giải pháp:** ghi rõ bước bị chặn trong trace: hiểu yêu cầu, tìm nguồn, điều kiện nguồn, tìm ô, đủ toán hạng, kiểm chứng. Phía người dùng chỉ hiển thị lý do có thể hành động: thiếu báo cáo kỳ nào, thiếu loại dữ liệu nào, cần chọn phạm vi nào. Không dùng một câu “chưa có corpus” để che mọi lỗi upstream.

Audit mã còn thấy probe R2 chỉ cần tìm được một bảng (`limit=1`) rồi trả boolean; router có thể đổi `True` thành coverage `exact`. **Có bảng ứng viên không đồng nghĩa đủ ô, toán hạng hoặc toàn bộ tập đối tác.** Nên tách coverage theo mức tài liệu → bảng → tọa độ → toán hạng → tập đầy đủ, có lý do và số lượng tương ứng.

### 4.9. P1 — Hai trục thời gian và tọa độ cột cần được kiểm chứng riêng

Có hai loại bằng chứng khác nhau:

- **Sai lệch truy vấn đã quan sát:** D2-Q22 gửi đúng `known_as_of=2026-03-31`, nhưng probe lấy `period=31/03/2026` thay kỳ năm 2025. D2-Q23 planner tạo các kỳ 31/12/2024 và 01/01/2024, không bảo toàn cặp số cuối 2024/đầu 2025 từ hai báo cáo được yêu cầu.
- **Khoảng trống hợp đồng đã xác nhận bằng mã:** đường financial R1 chỉ nhận một `as_of`; port document R2 và `RetrievalFilter` không truyền đầy đủ knowledge horizon. Như vậy gửi đúng mốc ở HTTP chưa chứng minh tầng chọn nguồn đã áp dụng mốc đó. Chưa có bằng chứng Q22 phát ra số từ tài liệu sau mốc; ca này bị chặn ở validator.

Trace còn có dấu hiệu sai metadata tọa độ: ở D2-Q27, cột mang nhãn năm 2024 nhưng cell mang kỳ 31/12/2025; Q46_2 có cột khoảng 01/01–31/03/2026 bị biểu diễn bằng ngày đầu kỳ/position opening. Đây là bất nhất nội tại cần đối chiếu bảng gốc, chưa phải kết luận mọi giá trị trên PDF sai.

**Giải pháp:** xử lý riêng ngày số dư, khoảng phát sinh, quý riêng/lũy kế, ngày công bố và phiên bản; kiểm chứng các thuộc tính ở từng cell sau parse. Đừng suy toàn bộ kỳ ô từ kỳ tài liệu. Kết quả chọn ô phải có ràng buộc cứng về loại chỉ tiêu/cột/phạm vi, không chỉ có điểm xếp hạng cao. D2-Q48_3 là ví dụ rõ: chọn ô “Thu nhập lãi thuần”, cột “Loại trừ”, không giải được nghĩa vụ ban đầu mà vẫn được công bố full.

## 5. Những cơ chế nên giữ và phát triển

- HTTP/SSE, turn ID và lưu snapshot giúp tái hiện; đợt 2 thêm trace đã chỉ ra lỗi mà văn bản cuối không thể giải thích.
- Bằng chứng và claim có liên kết tới nguồn; đây là nền tảng cần giữ để nâng kiểm chứng lên đúng ngữ nghĩa.
- D2 có sáu `semantic_validation_failed`: một số số không khớp yêu cầu đã bị chặn. Có hai `metric_mismatch`, và tổng hai đợt có 14 `dash_is_ambiguous_zero_or_missing`; không nên bỏ các chốt này để tăng tỷ lệ trả lời.
- Một số partial có ích: D1-Q076 chứa bảng kết quả đầu tư liên kết MSN liên quan đến câu hỏi. Cần hoàn thiện tổng hợp và độ đầy đủ, thay vì coi mọi partial đều vô giá trị.
- Q49 đợt 2 không xác nhận số người dùng cố tình đưa sai. Tuy nhiên Q49/Q50 đều chưa có kết quả nguồn đầy đủ nên chưa chứng minh được năng lực xác minh và tự sửa số.

## 6. Kiến trúc đích đề xuất

Giữ các adapter và lớp domain hiện có; chuẩn hóa hợp đồng giữa chúng để tránh mỗi tầng tự diễn giải lại toàn bộ câu hỏi.

```mermaid
flowchart TD
    A[Câu hỏi và trạng thái hội thoại] --> B[Kế hoạch yêu cầu có kiểu]
    B --> C[Kiểm tra entity, kỳ, scope và các vế bắt buộc]
    C --> D[Kiểm tra nguồn đủ điều kiện và coverage]
    D --> R1[R1: số liệu chuẩn hóa]
    D --> R2[R2: bảng, ô và thuyết minh]
    D --> R3[R3: quan hệ có nguồn]
    R1 --> E[Phép tính và nối kết quả]
    R2 --> E
    R3 --> E
    E --> F[Kiểm chứng từng vế với nguồn và công thức]
    F --> G[Trả lời kèm trạng thái từng phần]
    B --> H[Lưu trạng thái yêu cầu]
    G --> I[Lưu kết quả và trace]
```

### 6.1. Hợp đồng yêu cầu chung

Mở rộng và hợp nhất các cấu trúc plan/obligation đang có, thay vì thêm một parser thứ ba song song. Các trường tối thiểu:

| Nhóm | Trường cần bảo toàn |
|---|---|
| Đối tượng | Pháp nhân, ticker/alias đã xác nhận, đối tác, hướng quan hệ hoặc universe |
| Thời gian | Kỳ cần hỏi, khoảng kỳ, riêng quý/lũy kế, ngày biết đến và giới hạn phiên bản tài liệu |
| Phạm vi | Riêng/hợp nhất, chuẩn báo cáo, bản kiểm toán/chưa kiểm toán, bản điều chỉnh |
| Chỉ tiêu | Metric/concept chuẩn, thành phần bắt buộc, những chỉ tiêu không được thay thế |
| Phép toán | Các toán hạng, công thức, loại tổng hợp/nối, điều kiện so sánh |
| Đầu ra | Đơn vị, độ chính xác, danh sách hay scalar, yêu cầu nguồn từng ô |
| Hội thoại | Trường kế thừa từ lượt nào và trường được người dùng thay đổi |

Ví dụ Q41 → Q45 phải giữ được chuỗi: DGW → PNJ; quý III → lũy kế 9 tháng 2025; hợp nhất → riêng; thêm yêu cầu quy đổi triệu đồng. Nếu không có số, kế hoạch vẫn đúng và hệ thống giải thích đúng chỗ thiếu.

### 6.2. Hợp đồng dữ liệu và phép tính

Mỗi số cần giữ: giá trị gốc dạng chính xác, chuỗi hiển thị gốc, đơn vị/hệ số, loại giá trị (số/0/gạch ngang/không có dòng), row/column, ngày/khoảng kỳ, pháp nhân/scope, document version, trang/ô, ngày công bố và phép quy đổi.

Ngày có hiệu lực của số liệu phải khác ngày tài liệu được công bố và ngày hệ thống biết được tài liệu. Một báo cáo đúng kỳ 2025 vẫn có thể không được phép dùng tại mốc 31/03/2026 nếu bản đó công bố sau mốc. Cần kiểm tra điều kiện này tại truy xuất và trước khi công bố kết quả.

Với Q29, chỉ tính quý IV = cả năm − 9 tháng khi hai đầu vào tương thích; ghi đây là số tính toán. Với Q40, quy đổi số trình bày theo triệu sang đồng không tạo độ chính xác “đến từng đồng” mà nguồn không có. Với Q25, R1 là projection từ R2 trong profile này: hai route trùng số chưa đủ chứng minh đối chiếu độc lập với PDF.

### 6.3. Trạng thái câu trả lời theo từng vế

Một câu nhiều vế nên cho biết rõ phần nào trả được và phần nào chưa đủ nguồn. Không đánh đồng kết quả có bằng chứng với kết quả đầy đủ. Có thể giữ state API hiện có nhưng bổ sung trạng thái từng nghĩa vụ và lý do chưa hoàn thành; frontend trình bày ngôn ngữ rõ ràng, không đưa mã lỗi nội bộ vào luồng chính.

Một ví dụ khi thiếu dữ liệu: “Đã xác định được số tổng theo báo cáo hợp nhất; chưa có bảng chi tiết đối tác đủ điều kiện để trả lời phần còn lại.” Chỉ dùng câu này khi trace thực sự chứng minh cả hai vế; không tạo lời giải thích suy đoán.

### 6.4. Quan sát vận hành lâu dài

Chuyển wrapper chẩn đoán hiện tại thành tracing có chủ đích tại các ranh giới service/adapter: mỗi turn có trace, mỗi bước có span, lưu input plan, bộ lọc, source IDs, số kết quả, phép tính, verdict và loại lỗi. Correlate các bước khi chuyển sang worker. OpenTelemetry mô tả mô hình trace/span, attributes và events phù hợp với việc theo dõi một request qua nhiều bước; đề xuất ở đây không yêu cầu đổi hệ thống lưu dữ liệu tài chính. [OpenTelemetry — Traces](https://opentelemetry.io/docs/concepts/signals/traces/).

Không mặc định ghi mọi bảng đầy đủ trong production: lưu tham chiếu/hash và nội dung đủ để audit theo chính sách truy cập. Bộ trace đầy đủ hiện tại phục vụ môi trường kiểm thử local.

## 7. Lộ trình thực hiện theo điều kiện hoàn thành

Đây là thứ tự ưu tiên đề xuất, chưa phải cam kết lịch hoặc khối lượng nhân sự.

| Giai đoạn | Việc chính | Kết quả phải kiểm tra được | Vai trò chủ trì |
|---|---|---|---|
| A — Chặn khẳng định sai | Chốt điều kiện `full`; xử lý unknown obligation; ghi rõ trạng thái provider | Chín ca full sai hiện tại không còn được công bố full nếu chưa đáp ứng; các chốt từ chối đúng vẫn giữ | Backend + domain tài chính |
| B — Khôi phục phép đo | Xác minh kết nối planner đúng môi trường; freeze code/config/corpus; chạy lại hai chế độ khỏe/lỗi | Có baseline provider khỏe và fallback riêng; trace đủ phân biệt lỗi kết nối và lỗi plan | Backend/runtime + QA |
| C — Giữ đúng yêu cầu | Ticker/quý, phủ định, time/scope, nhiều vế; state hội thoại độc lập kết quả | Q07–10, Q12, Q31, Q36, Q41–50 đúng slot và giao thức; chưa có dữ liệu vẫn giải thích đúng | Domain/planner + backend |
| D — Trả đúng số và phép tính | Audit coverage, row/column/units, version; tính toán có toán hạng | Golden cases Q01–30/Q40/Q47 đúng số gốc, scope và phép tính hoặc nêu thiếu hợp lệ | Data + domain + QA |
| E — Mở rộng phân tích | Universe/ranking, quan hệ có hướng, dedup, chuỗi nhiều bước | Bộ gold nhỏ cho CTCK/ngân hàng/BĐS trả đúng tập và coverage trước khi mở toàn thị trường | Data/graph + backend |
| F — Hoàn thiện sản phẩm | UI nguồn, trạng thái từng vế; worker/auth/đa người dùng; latency/cost khi provider khỏe | E2E đúng cả số liệu, quyền truy cập và trải nghiệm; có monitor và rollback theo phiên bản | Full stack + QA/runtime |

A và điều tra kết nối ở B có thể làm song song. D/E phụ thuộc vào kế hoạch yêu cầu đúng; nếu làm trước dễ mở rộng số lượng kết quả sai. Cần giữ thời gian cho rà nguồn và đánh giá, không chỉ viết code.

## 8. Bộ tiêu chí đánh giá để tránh sửa theo triệu chứng

### 8.1. Chấm riêng các lớp

1. **Protocol:** đúng thứ tự, conversation, idempotency, mốc nguồn.
2. **Understanding:** entity/universe, metric, negation, period, scope, operation và context đúng yêu cầu.
3. **Retrieval:** tài liệu đủ điều kiện, đúng phiên bản, đúng hàng/cột, đủ toán hạng.
4. **Computation:** số gốc, đơn vị, công thức, không cộng trùng, độ chính xác được bảo toàn.
5. **Answer:** liên quan, đầy đủ, citation gắn đúng claim, trạng thái phản ánh giới hạn.
6. **Product:** tốc độ/cost, phục hồi lỗi, hiển thị nguồn và quyền truy cập.

Việc tách chất lượng truy xuất khỏi groundedness, relevance và completeness cũng phù hợp với cách Microsoft mô tả đánh giá RAG; có nguồn hỗ trợ câu trả lời và trả đúng ý là hai chiều cần đo riêng. Đây là tham chiếu phương pháp, không phải đề xuất chuyển hệ thống sang Azure. [Microsoft — RAG evaluators](https://learn.microsoft.com/en-us/azure/foundry/concepts/evaluation-evaluators/rag-evaluators).

### 8.2. Điều kiện phát hành đề xuất

Các điều kiện sau là **mục tiêu cần áp dụng**, không phải thành tích hiện tại:

- Không còn false-full trong bộ regression đã xác nhận; chạy biến thể ngoài mẫu để tránh sửa bằng keyword riêng cho từng câu.
- Mọi con số được công bố có lineage về ô/bảng hoặc toán hạng có nguồn; mọi phép quy đổi tái tính được.
- Toàn bộ chuỗi Q41–45/Q46/Q48/Q49–50 giữ đúng slot, kể cả khi lượt trước thiếu dữ liệu.
- Không dùng sai pháp nhân/scope hoặc tài liệu sau mốc cho các ca temporal/source gold.
- Khi provider lỗi, các ca vượt khả năng fallback không tự xuất đáp án full chưa được kiểm chứng.
- Tách tỷ lệ hoàn thành thật trên **các ca có đủ nguồn được xác nhận** khỏi tỷ lệ từ chối đúng trên ca thiếu nguồn. Chỉ giảm trả lời sai bằng cách từ chối mọi câu không phải là cải thiện sản phẩm hoàn chỉnh.
- Chưa đặt SLA độ trễ/chi phí từ hai run này. Đo lại khi provider khỏe và có tải đại diện, rồi chọn ngưỡng theo nhu cầu sản phẩm.

### 8.3. Dữ liệu đánh giá cần bổ sung

Tạo gold theo từng ô, do người có chuyên môn kiểm tra: tài liệu và hash, trang, row/column, số/chuỗi gốc, đơn vị, kỳ, scope, phiên bản, công thức và mức độ trả lời được. Khóa cả bộ gốc và một holdout chưa dùng sửa lỗi.

Bổ sung test biến đổi: quý 3/III/Q3; thứ tự câu và cách diễn đạt; cùng kỳ khác scope; cùng số khác metric; đổi entity trong hội thoại; mất provider; thiếu một toán hạng; revision sau mốc. Với gold quan hệ, phải xác định trước universe và định danh đối tác, không lấy chính output hệ thống làm đáp án chuẩn.

## 9. Các kết luận cần giữ ở trạng thái chưa xác định

| Câu hỏi còn mở | Bằng chứng cần có để kết luận |
|---|---|
| Provider lỗi do đâu? | Probe từ backend/worker cùng môi trường, phân loại DNS/connect/TLS/proxy/HTTP; không suy đoán từ request_error |
| Kho thiếu bao nhiêu tài liệu/ô? | Inventory theo ticker, kỳ, scope, phiên bản, trạng thái eligibility; chạy lại sau khi sửa query |
| Có sai hệ số triệu/tỷ ở mọi số đáng nghi không? | Đối chiếu đơn vị header và ô PDF; độ lớn số bất thường chưa đủ kết luận |
| Có dùng tài liệu công bố sau mốc trong kết quả không? | Audit nguồn/version theo publication timestamp; source trace có điều kiện cutoff |
| R3 có dữ liệu đúng và có phục vụ được không? | Gold quan hệ nhỏ, trace route/coverage/answer khi planner khỏe, kiểm tra release đủ điều kiện |
| Sản phẩm chạy tốt qua UI và worker không? | E2E riêng cho async, reconnect, auth và đa người dùng; hai run local chưa trả lời điều này |

## 10. Hồ sơ đi kèm và cách truy cứu

Các ID trong báo cáo dùng tiền tố **D1/D2** để tránh nhầm Q giữa hai catalog. Những đề xuất kiến trúc là suy luận từ bằng chứng dự án; tài liệu công khai chỉ hỗ trợ phương pháp tracing/evaluation.

- [Thống kê tính lại](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/combined_census.json).
- [Phụ lục nhận định từng lượt, đủ 151/151](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/PHU_LUC_151_LUOT.md).
- [Audit kiến trúc: đường dẫn mã và số dòng](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/architecture_audit.md).
- [Review D1 chi tiết](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/run1_review.json) và [review D2 kèm trace/call ID](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/run2_review.json).
- [Chỉ mục toàn bộ 151 lượt và hash nguồn](D:/VSCode/AICHAT_STOCK/output/investor_combined_review_20260912/all_turns_index.json).
- [Đợt 1: output đầy đủ](D:/VSCode/AICHAT_STOCK/output/investor_diagnostics_20260912_full/answers.md).
- [Đợt 2: output đầy đủ](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/answers.md).
- [Đợt 2: tham số và trace](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/tool_parameters.md).
- [Đợt 2: xác minh giao thức](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/protocol_validation.json).

**Quyết định sản phẩm đề xuất:** ưu tiên độ đúng có thể kiểm chứng và giữ ngữ cảnh, đồng thời phục hồi planner để có phép đo công bằng. Sau khi các điều kiện đó ổn định, mở rộng độ bao phủ số liệu, xếp hạng và quan hệ theo từng nhóm có gold và cổng kiểm thử rõ ràng.
