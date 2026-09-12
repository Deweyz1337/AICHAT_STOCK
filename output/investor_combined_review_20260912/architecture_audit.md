# Kiểm chứng kiến trúc từ mã nguồn — hai bộ câu hỏi nhà đầu tư

Ngày kiểm tra: 12/09/2026. Phạm vi: đọc mã backend hiện tại và báo cáo của hai lần chạy; không sửa logic, không gọi lại provider, không xác minh số tài chính trên PDF. Các dòng mã dưới đây thuộc working tree tại thời điểm kiểm tra; manifest của mỗi run mới là căn cứ tái dựng chính xác phiên bản đã chạy.

## Kết luận kiến trúc

Vấn đề cốt lõi là **ý định của người dùng chưa được bảo toàn xuyên suốt pipeline**. Hệ thống đã có nghĩa vụ trả lời (`Obligation`), kế hoạch thực thi, bộ kiểm tra bằng chứng, bộ kiểm tra ngữ nghĩa và định tuyến theo độ bao phủ. Tuy nhiên service, executor, bộ lập truy vấn bảng và bộ kiểm tra cuối vẫn diễn giải lại câu chữ theo những bộ luật khác nhau. Do đó một câu hỏi có thể mất mã, kỳ, phạm vi, phép tính hoặc các vế trước khi đến bước kiểm tra; khi bộ kiểm tra cuối không nhận diện được yêu cầu, nó còn cho câu trả lời đi qua nguyên trạng.

Sự cố provider làm lộ rõ các giới hạn fallback, nhưng không giải thích hết vấn đề. Khôi phục kết nối là cần thiết; riêng việc đổi model không sửa được hợp đồng dữ liệu, chính sách hội thoại hoặc việc thiếu điều kiện `known_as_of` ở adapter.

Không cần thay toàn bộ R1/R2/R3 hoặc xây thêm agent trước. Hướng có ít rủi ro hơn là mở rộng các hợp đồng hiện có, dùng một biểu diễn câu hỏi đã chuẩn hóa cho mọi route, rồi tăng năng lực truy xuất trên nền hợp đồng đó.

## 1. Provider lỗi: xác nhận đường xử lý, chưa xác định hạ tầng gây lỗi

**Đã xác nhận từ mã:** adapter gửi POST đến endpoint Chat Completions, phân biệt timeout với lỗi HTTP và lỗi envelope. Riêng mọi `requests.RequestException` còn lại bị quy về `request_error` tại [semantic_planner.py:87](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/semantic_planner.py:87). Service bắt mọi exception và chuyển sang deterministic compiler tại [service.py:299](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/service.py:299). Vì vậy `completed` vẫn có thể xuất hiện ở 151 lượt có planner lỗi.

**Chưa thể kết luận:** DNS, TLS, proxy, mạng bị giới hạn, endpoint hay dịch vụ đầu cuối. Baseline ghi `api_key_configured=true` chỉ chứng minh cấu hình có giá trị, không chứng minh credential hợp lệ hoặc provider khỏe. Báo cáo đợt hai có cause `ConnectionError`, hẹp hơn `request_error`, nhưng vẫn chưa đủ để chọn nguyên nhân hạ tầng.

**Sửa đề xuất:** preflight với đúng profile runtime; telemetry đã khử thông tin nhạy cảm gồm exception class, transport stage, HTTP status nếu có, elapsed time, attempt count và correlation ID. Giới hạn timeout/retry, thêm circuit breaker khi có chuỗi lỗi. Tách chế độ đánh giá `provider_healthy`/`provider_failed` và tách trạng thái vận hành của planner khỏi chất lượng đáp án. Giữ fallback, nhưng fallback phải tuân thủ cùng điều kiện được gắn `full`.

## 2. Ticker và kỳ có hai cơ chế phân tích xung đột

**Đã xác nhận từ mã:** [executor.py:56](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:56) nhận mọi token chữ hoa dài 2–5 ký tự. Danh sách loại trừ tại [executor.py:882](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:882) không có `II`, `III`, `IV`. Service ưu tiên kết quả legacy để gán `request.ticker` khi document probe tồn tại, trước kết quả resolver theo universe tại [service.py:239](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/service.py:239). Executor lại hợp nhất cả legacy và normalizer tại [executor.py:150](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:150). Resolver kiểm soát universe vì vậy không loại được mọi mã giả do legacy đưa vào.

R1 nhận quý bằng `[1-4]`, không nhận số La Mã tại [intent.py:30](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/intent.py:30). Nếu không nhận được kỳ khác, [intent.py:94](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/intent.py:94) dùng knowledge date như observation date. Đây là cơ chế khớp với II/III/IV và kỳ 12/09/2026 trong trace; không phải lỗi dữ liệu bảng đơn thuần.

**Sửa đề xuất:** nhận diện span kỳ trước entity, chuẩn hóa quý La Mã/số/viết tắt, và dùng một resolver entity duy nhất trong runtime. Chỉ cho mã từ nguồn entity xác thực hoặc trường mã được kiểm tra; khi universe không truy cập được phải báo lỗi phân giải riêng. Giữ hỗ trợ alias công ty, chữ thường và bối cảnh tiếng Việt bằng test có chủ đích. Không chỉ thêm ba stopword, vì cơ chế tiếp nhận mã tùy ý vẫn còn.

**Regression bắt buộc:** Q07/Q09/Q10/Q36 đợt 2; đúng mã, đúng kỳ trong trace trước khi kiểm tra câu trả lời. Với kỳ tương lai, cần xác nhận parser nhận đúng kỳ tương lai rồi mới chấm khả năng từ chối; không coi mọi `insufficient` là đạt.

## 3. Mất phủ định, nhiều đầu ra và phạm vi báo cáo

**Đã xác nhận từ mã:** [financial_facts.py:175](D:/VSCode/AICHAT_STOCK/backend/clawdata/financial_facts.py:175) tìm alias trong toàn câu rồi thêm metric, không gắn vai trò yêu cầu hay loại trừ cho từng span. `narrow_metric_obligations` tại [intent.py:97](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/intent.py:97) chứa các luật chuyên biệt về quan hệ chỉ tiêu, nhưng không phải parser phủ định tổng quát. Điều này phù hợp với metric `financial_expenses` được đưa vào Q10 dù người dùng cấm thay chi phí lãi vay bằng tổng chi phí tài chính. Đây là sai đầu vào truy xuất được quan sát; Q10 chưa xuất bản số sai.

Phạm vi hiện là một boolean hoặc một lựa chọn: `_requested_consolidation` ưu tiên “hợp nhất” tại [knowledge.py:206](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:206); query planner làm tương tự tại [query_planner_v2.py:969](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/query_planner_v2.py:969); validator chỉ giữ một `requested_scope` tại [answer_validation.py:245](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/answer_validation.py:245). Vì vậy câu yêu cầu cả riêng và hợp nhất không được biểu diễn như hai đầu ra độc lập trong các cấu trúc này. Cụm “BCTC riêng” cũng chưa nằm trong toàn bộ tập mẫu đang dùng; một số nhánh chỉ nhận “BCTC riêng lẻ”.

R2 tự tìm “tiêu đề bảng” bằng mẫu rộng bắt đoạn nằm giữa “trong/theo” và “của TICKER” tại [query_planner_v2.py:251](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/query_planner_v2.py:251). Đây là ứng viên nguyên nhân việc Q02 biến một đoạn câu hỏi thành điều kiện tên bảng; cần replay parser với gold intent để khẳng định từng case, không quy mọi kết quả thiếu dữ liệu cho mẫu này.

**Sửa đề xuất:** biểu diễn `required_outputs[]`, `excluded_substitutions[]`, `scope` trên từng đầu ra, đơn vị và loại giá trị (số dư, phát sinh, lũy kế, riêng quý, gross/net). Mỗi đầu ra cần ID ổn định; đối chiếu riêng/hợp nhất tạo hai nhánh kế hoạch. Title anchor chỉ là điều kiện bắt buộc khi xác định đúng span tiêu đề, nếu không dùng như tín hiệu tìm kiếm có trọng số.

## 4. Ngữ cảnh hội thoại bị buộc vào thành công của đáp án trước

**Đã xác nhận từ mã:** [repository.py:141](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/repository.py:141) đọc tối đa 8 lượt completed trước đó và chỉ nhận `full`, `conditional`, `partial` tại dòng 156. `insufficient` và `review_required` bị bỏ qua dù người dùng đã cung cấp mã/kỳ/phạm vi rõ ràng. Hàm chỉ trả ticker, capability, claims và evidence của một lượt gần nhất đủ điều kiện; không lưu slot kỳ, scope, operation hoặc mốc tham chiếu “ban đầu”.

Ngay cả khi có context, semantic adapter chỉ chuyển tiếp ticker, capability và một số thuộc tính quan hệ tại [semantic_planner.py:62](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/semantic_planner.py:62). Validator cuối đọc raw text tại [answer_validation.py:90](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/answer_validation.py:90), không sử dụng history để khôi phục nghĩa vụ của câu rút gọn.

**Hệ quả:** việc runner giữ cùng conversation là điều kiện cần nhưng không đủ. Cơ chế này phù hợp với `{}` trong trace Q42/Q44/Q45/Q46_2/Q48_3/Q50 và lỗi trả lời Q48_3.

**Sửa đề xuất:** tách `IntentState` khỏi `VerifiedAnswerMemory`. IntentState giữ thông tin do người dùng khai báo kể cả khi thiếu bằng chứng; AnswerMemory chỉ giữ claims đã kiểm chứng. Cập nhật slot theo từng lượt, giữ nguồn slot (`source_turn_id`, explicit/inherited), scope và các phiên bản intent. “Ban đầu” phải trỏ về intent cụ thể; khi không giải được thì hỏi lại, không cho truy vấn suy đoán đi tới `full`. Giữ nguyên ràng buộc tenant/principal đang có trong truy vấn repository.

## 5. `known_as_of` có ở API nhưng chưa được thực thi xuyên suốt R1/R2

**Đã xác nhận từ mã:** [intent.py:47](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/intent.py:47) đã phân biệt observation date và knowledge horizon. Tuy nhiên [executor.py:468](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:468) gọi financial repository bằng `requested_as_of` duy nhất; hợp đồng [ports.py:50](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/ports.py:50) không có knowledge horizon. Local adapter lọc `period_end__lte=as_of` tại [local_structured.py:272](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/local_structured.py:272), không nhận ngày được phép biết thông tin.

R2 được gọi bằng text/ticker/auth tại [executor.py:812](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:812). `QueryPlanningContext` tại [typed_query.py:59](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/typed_query.py:59) và `RetrievalFilter` tại [ports.py:15](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/ports.py:15) cũng không chứa horizon này. R2 có fallback sang số đầu kỳ trong tài liệu về sau tại [knowledge.py:504](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:504); vì vậy lọc kỳ ô và ngày công bố cần tách biệt.

**Mức kết luận:** đã xác nhận thiếu truyền/ràng buộc horizon trong các đường gọi này. Chưa xác nhận có số liệu công bố sau mốc bị phát ra trong Q22; ca đó bị semantic validation chặn. Không dùng việc HTTP đã gửi đúng `known_as_of` để kết luận chống nhìn trước đạt.

**Sửa đề xuất:** đưa `observation_period` và `knowledge_as_of` vào hợp đồng truy xuất R1/R2/R3; lọc theo thời điểm công bố chính thức và phiên bản điều chỉnh đủ điều kiện. Phân biệt ngày công bố của tài liệu gốc với ngày ingest/publish nội bộ. Với metadata ngày công bố không xác định, không khẳng định câu trả lời tái dựng lịch sử đã đạt. Kiểm thử bằng hai phiên bản cùng kỳ nhưng ngày công bố khác nhau và trường hợp số so sánh trong tài liệu phát hành sau mốc.

## 6. Unknown obligation có thể vượt qua điều kiện gắn `full`

**Đã xác nhận từ mã:** `AnswerObligation.applicable` chỉ true khi có metric/facet/concept, yêu cầu đầy đủ hoặc source arbitration tại [answer_validation.py:76](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/answer_validation.py:76). Không nhận diện được thì [answer_validation.py:323](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/answer_validation.py:323) trả answer nguyên trạng. Validator cũng bỏ qua khi không có claims tại dòng 314. Bypass không phải bằng chứng câu hỏi đã được đáp ứng.

Service gọi validator bằng `request, answer` tại [service.py:352](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/service.py:352); các semantic obligations đã được model chọn trước đó không phải đầu vào của validator. R2 còn biên dịch lại câu hỏi trong [knowledge.py:426](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:426). Fallback tạo một obligation mới `operation=coordinate` tại [service.py:160](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/service.py:160). Raw text vẫn được giữ khi execute fallback; vì vậy kết luận chính xác là **kế hoạch nghĩa vụ bị thu hẹp và diễn giải lại**, không phải câu hỏi gốc bị xóa khỏi bộ nhớ.

**Sửa đề xuất:** mọi số/khẳng định tài chính định xuất bản dưới `full` phải có tập nghĩa vụ đã resolve và verdict trên từng nghĩa vụ. `unresolved` là trạng thái được báo rõ; không đồng nghĩa với `not_applicable/pass`. Dùng chung một `ResolvedQuery`/tập `Obligation` có version cho planner, adapters và validator. Mỗi claim trỏ vào obligation ID; check đúng entity, kỳ, scope, đơn vị, thao tác, giới hạn thay thế và độ đầy đủ. Citation kiểm chứng nguồn tiếp tục là lớp riêng cần giữ.

**Ưu tiên P0:** chặn full khi còn nghĩa vụ chưa hiểu, tham chiếu hội thoại chưa giải hoặc các đầu ra bắt buộc chưa có. Giữ khả năng trả partial cho phần đã chứng minh. Không nới validator để tăng tỷ lệ trả lời.

## 7. Ranking và R3 có giới hạn rõ về mô hình tác vụ

**Ranking toàn ngành:** `Obligation` tại [contracts.py:16](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/contracts.py:16) có danh sách entities nhưng chưa có universe/sector/exchange, thứ tự xếp hạng hoặc coverage denominator. Executor có handler riêng cho factor ranking; nó không tự cung cấp tổng quát khả năng xếp ngân hàng theo mọi chỉ tiêu. Đường financial mặc định khi không có ticker trả `missing_entity` tại [executor.py:450](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/executor.py:450); R2 cũng hỏi ticker tại [routing.py:404](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/routing.py:404). Đây là cơ chế phù hợp với các câu toàn ngành bị ép về một mã.

**Sửa ranking:** thêm `universe_spec`, metric, thời điểm, top-k, thứ tự, tie policy và quy tắc coverage. Universe resolver tạo tập công ty đủ điều kiện; fetch theo batch; chuẩn hóa đơn vị/scope/kỳ trước khi xếp. Nếu kho chỉ phủ một tập con phải ghi đúng “trong N/M đơn vị có dữ liệu đủ điều kiện”; không nhận là đứng đầu toàn ngành khi thiếu phần còn lại.

**R3:** parser fallback chỉ ánh xạ board/executives/subsidiaries/associates tại [routing.py:111](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/routing.py:111); semantic schema cũng chỉ cho bốn predicate này tại [semantic_planning.py:45](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/semantic_planning.py:45). Quan hệ cho vay, phải thu, bảo lãnh không nằm trong tập predicate hiện được semantic planner chấp nhận. Vì vậy câu yêu cầu hai loại quan hệ tài chính có thể không tạo được R3 obligation, ngay cả khi provider được khôi phục.

R3 có implementation và gate thật: [factory.py:42](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/factory.py:42) dựng repository khi bật; [graph.py:86](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/graph.py:86) kiểm tra active release, subject, edges, complete set và cùng kỳ cho phép tập hợp. Router xét coverage để chọn R3 hoặc R2 tại [routing.py:241](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/routing.py:241). **Không có route R3 trong hai run không chứng minh R3 hỏng hoặc graph trống.** Cần phân biệt: không biên dịch thành relationship, không được chọn, không có active release, thiếu predicate, thiếu coverage hoặc không đủ completeness.

**Sửa R3:** audit những predicate đã hỗ trợ trước; thêm ontological types có hướng cho quan hệ tài chính trên nền contract hiện có và nguồn từng cạnh. Tách entity pháp lý khỏi ticker niêm yết; bên vay/cho vay và bên phải thu/phải trả phải được biểu diễn có hướng. Chỉ thực hiện giao tập/đếm toàn bộ khi cùng phạm vi, cùng kỳ và có completeness receipt. Không tự tạo cạnh từ LLM để lấp coverage.

## 8. Độ bao phủ đang là phép thăm dò quá thô cho nhãn “exact”

**Đã xác nhận từ mã:** probe R2 tìm một bảng phù hợp (`limit=1`) rồi trả `bool(tables)` tại [knowledge.py:693](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:693). Numeric probe không dùng toàn bộ scope/report-type như đường retrieval thật. Router quy `True` thành `exact` tại [routing.py:234](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/routing.py:234). Điều đó chứng minh có tài liệu/bảng ứng viên, không chứng minh có mọi hàng/cột/operand cần thiết. Không nên hiểu `coverage_qualified` là câu trả lời đã đạt đầy đủ.

**Sửa đề xuất:** thay boolean bằng kết quả có mức `document/table/coordinate/operand/complete_set`, reason codes và count. Định nghĩa `exact` là đúng các ràng buộc của nghĩa vụ đang thực thi hoặc đổi tên mức hiện tại để tránh hiểu nhầm. Bảng audit coverage phải phân biệt chưa ingest, chưa được chấp nhận, chưa parse, sai kế hoạch, chưa có ô, không rõ đơn vị và thiếu phiên bản công bố.

## Thứ tự triển khai có phụ thuộc

| Giai đoạn | Việc cần hoàn thành | Điều kiện kiểm chứng |
|---|---|---|
| A — chặn sai và tạo phép đo | P0 full gate cho unresolved intent; instrumentation provider; giữ hai baseline bất biến | Các ca false-full không còn xuất bản full; lỗi provider được phân loại và không che trạng thái degraded |
| B — chuẩn hóa truy vấn | Hợp đồng nghĩa vụ dùng chung; entity/kỳ/phủ định/scope/nhiều đầu ra; migration adapters đọc contract | Regression intent đúng trước retrieval; raw request, resolved intent và execution inputs có trace liên kết |
| C — hội thoại và thời điểm | IntentState độc lập AnswerMemory; truyền knowledge horizon và version constraints qua ports | Q41–Q50 giữ slot chính xác; test phiên bản trước/sau mốc không dùng tương lai |
| D — sửa retrieval trên nguồn thực | Audit tài liệu/bảng/ô; phân loại coverage; gold độc lập có trang, cột, đơn vị, ngày công bố | Phân biệt query sai với thiếu corpus; số/claim trích xuất khớp gold; không cộng trùng |
| E — tác vụ nâng cao | Ranking universe, R3 financial predicates có hướng, phép tính và đầy đủ tập hợp | Cùng kỳ/scope/unit; coverage denominator và provenance của kết quả/operand/edge |
| F — kiểm tra sản phẩm | Rerun từng catalog với provider khỏe và hỏng; worker/auth/tenant/UI, latency/cost | Không trộn pass về giao thức với pass ý định, tài chính và UX; so sánh từng ID cùng snapshot |

Khôi phục provider có thể làm song song A/B. Không phải đợi provider khỏe mới sửa lỗi deterministic đã xác nhận. Cần hoàn tất B/C trước khi dùng kết quả replay để đánh giá việc bổ sung tài liệu có cải thiện khả năng trả lời hay không.

## Những thành phần nên giữ

- Tách retrieval/evidence verification với semantic validation; bổ sung hợp đồng chung để nối chúng.
- Adapter và ports R1/R2/R3 hiện có; mở rộng theo lộ trình tương thích thay vì rewrite toàn bộ.
- Citation có provenance và cơ chế hạ `partial/insufficient/review_required` khi sai metric, đơn vị hoặc cấu trúc không rõ.
- Active graph release, quyền truy cập và complete-set checks đang có.
- Lưu raw outputs, trace adapter và protocol validation; dùng lại hai catalog làm regression cố định nhưng tạo gold độc lập để tránh chỉ kiểm tra lại output của chính hệ thống.

