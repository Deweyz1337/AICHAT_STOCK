# R3 — Hợp đồng câu hỏi và phép nối v0.2

Trạng thái: đặc tả thiết kế, chưa chạy/triển khai. Phụ thuộc [registry](R3_SEMANTIC_REGISTRY_20260909.md), [proof/trace](R3_ANSWER_TRACE_SPEC_20260909.md) và [fixture spec](R3_FIXTURE_SPEC_20260909.md). Mỗi capability có gate riêng; thiếu G06 không chặn G05.

## 1. Envelope chung

Mỗi QuestionContract xác định contract_id/version, input entity/context, target population, time_mode, requested measure, required properties (không chỉ một mức granularity), permitted motifs, evidence slots, time-join rule, allowed arithmetic, coverage obligations, output scope và refusal/partial policy.

Các bước: resolve context → kiểm tra quyền/release → chọn proof bundles đủ → type-check path → xác minh binding/time/population → kiểm phép tính → đánh giá answer completeness → render. Đúng từng claim không bỏ qua bước kiểm đường đi. Fallback R2 dùng cùng obligations cho kết luận tương ứng, không là đường né gate.

Output decision: `answered_full`, `answered_partial`, `answered_scoped`, `needs_clarification`, `insufficient_evidence`, `unsupported`, `denied`. `answered_full` chỉ đầy đủ trong target universe/time/scope đã ghi, không đại diện tất cả sự thật ngoài corpus. `answered_scoped` phải ghi cả requested_scope và answered_scope cùng giới hạn, không âm thầm đổi câu hỏi.

Thiếu kỳ/scope/metric definition có thể lấy từ lựa chọn tài liệu hoặc context người dùng đã xác định rõ. Nếu còn nhiều cách hiểu làm thay đổi kết quả thì needs_clarification; không âm thầm chọn hợp nhất thay riêng, latest thay point-in-time, hoặc metric gần tên.

## 2. Những hợp đồng được chốt cho lát cắt đầu tiên

| ID | Input và target | Proof/properties tối thiểu | Join/phép tính | Hành vi thiếu dữ liệu |
|---|---|---|---|---|
| Q01 `debt_by_disclosed_counterparty` | ReportContext + ngày T + debt category; dư nợ công bố theo đối tác | DisclosedDebtPosition hoặc loan-row, counterparty, outstanding measure, kỳ, đơn vị, scope; bộ bảng đủ context | Context→position→counterparty; grouping chỉ khi mapping/aggregation proof đủ | Unknown legal debtor không chặn; ghi “BCTC hợp nhất của A công bố…”, không tạo collective debtor. Thiếu coverage → partial |
| Q02 `debt_of_legal_obligor` | Pháp nhân + T; nghĩa vụ pháp nhân đó chịu | Assertion legal debtor và scope, không chỉ tên issuer của BCTC hợp nhất | Chỉ motifs có legal role proof; đúng temporal mode | Không nâng reporting scope thành pháp nhân; có thể đề nghị/ghi riêng kết quả cấp hợp nhất |
| Q03 `debt_total_or_ratio` | Tập mục tiêu + T/kỳ + metric definition | Compatible observations, population/partition/overlap proof; tử/mẫu có định nghĩa riêng | Executor R1/R2 với aggregation_proof ở mục 4 | Unknown overlap hoặc denominator → không tính; có thể trả các ô riêng kèm giới hạn |
| Q04 `related_party_balance_at` | Scope + counterparty + ngày T + balance measure | Assessment chứng minh relation tại T; balance instant tại T; đúng scope/counterparty | Join qua identity và điểm T với precision đủ | Quan hệ chỉ biết snapshot khác T → không kéo dài. Giữ balance disclosure riêng nếu có |
| Q05 `transactions_during_relationship` | Scope + counterparty + interval J; phát sinh trong thời gian quan hệ | Population của transaction disclosure phải chứng minh thuộc giai đoạn được hỏi, hoặc đủ giao dịch riêng có ngày | Áp dụng time rule motif ở mục 3; không prorate theo ngày | Annual aggregate + relation midyear chưa rõ semantics → không gán toàn số cho giai đoạn sau; trả phát biểu nguyên phạm vi nguồn nếu thích hợp |
| Q06 `collateral_for_obligation` | Obligation/loan-row/group + T; tài sản/nhóm bảo đảm | Arrangement và binding witness đúng cặp/tập, roles cần thiết, time/scope, proof của điều khoản | explicit_pair/explicit_subsets/collective_pool theo kết luận được phép | unresolved_pairing → không kết luận cặp; có thể mô tả nhóm. Không chặn Q01 |
| Q07 `largest_disclosed_counterparty` | Target population + T + comparable outstanding measure | Population definition, named vs grouped members, residual groups, overlap/mapping proof | Ranking sau dedup và aggregation admission | Đầy đủ bảng chưa đủ largest toàn bộ; scoped named-only hoặc insufficient. Xử lý ties minh bạch |
| Q08 `relationship_exists_or_list` | Predicate/motif + universe + T; exists/list/all/none/unique | Proof phù hợp quantifier và mục tiêu | Theo mục 5; một witness đủ cho exists, không đủ cho all/none | Missing edges không thành false; partial/scoped hoặc insufficient |
| Q09 `compare_disclosures` | Hai observation/context với kỳ có thứ tự | metric/measure/scope/currency/basis, versions và mapping/bridge | comparable / requires_bridge / not_comparable; không yêu cầu hai kỳ giao nhau | Thiếu bridge → trình bày riêng, không kết luận tăng/giảm đồng nhất hay nguyên nhân |
| Q10 `simultaneous_roles` | Hai organization + role motif + interval | Identity person đủ và role episodes/snapshots có độ chính xác | Giao thời gian **được chứng minh**, không dùng khoảng bao bất định như khoảng hiệu lực chắc chắn | Chưa đủ precision → chỉ nêu chức vụ được ghi tại các thời điểm, không khẳng định đồng thời |

Q01 một hàng nguồn không phải Agreement; phải đi theo projections của registry. Loan-row nhiều lender dùng một DisclosedPartyGroup và chưa phân bổ amount, không nhân toàn dư nợ cho từng member. Q06 có thể trả cấp nhóm ngay cả khi không có từng asset ID, nhưng câu chữ không được chuyển thành bảo đảm từng cặp. Với kết luận có participant roles, witness phải bao phủ cả tuple asset/obligation/role-party trong cùng binding/assertion group; role cấp arrangement không đủ. Bảo lãnh dùng cùng yêu cầu binding/roles nếu có nhiều nghĩa vụ–nhiều bên, không đồng nhất security với guarantee.

## 3. Thời gian theo loại câu hỏi và motif

### 3.1 Ba time modes

| Mode | Được hỏi gì | Điều kiện |
|---|---|---|
| `document_scoped` | Báo cáo phiên bản D ghi gì tại kỳ T? | Nguồn, nội dung, kỳ, scope, quyền và acceptance phù hợp; không khẳng định công chúng đã biết tại K hoặc còn đúng hôm nay |
| `public_knowledge_as_of` | Theo dữ liệu đã công khai không muộn hơn K, quan hệ/số liệu tại T là gì? | Proof set đủ có mốc công bố xác minh và không chứa thông tin tương lai; hiệu lực tại T là điều kiện riêng |
| `current_relationship` | Quan hệ còn tồn tại tại thời điểm hỏi? | Đủ bằng chứng hiệu lực/freshness; snapshot cũ không thành interval vô hạn |

Gate hiện hành của graph vẫn yêu cầu official known_as_of. Trong khi chưa có ADR migration được duyệt, `document_scoped` thiếu ngày công bố chỉ có thể dùng đường R2 đã đủ điều kiện; không tự publish một undated R3 edge. Quy tắc mới là thiết kế route-specific, không phải bỏ kiểm soát thời gian/quyền.

Phân biệt effective time, period, signature/audit date, public disclosure time và system recorded_at. Với ngày có precision thấp, chỉ công nhận quan hệ/thông tin đủ điều kiện khi bounds cần thiết được chứng minh; không dùng ngày ingest hay tự chọn đầu tháng để lọt cutoff.

### 3.2 Motif-specific joins

- Simultaneous roles: có thời điểm chung được chứng minh thuộc cả hai role episodes; hai khoảng ước lượng có thể giao nhau chưa đủ.
- Balance-at-T: balance đo tại T; relationship được chứng minh tại T và report/counterparty scope phù hợp. Cùng reporting year không đủ.
- Flow-during-relationship: cần exact transactions có ngày hoặc nguồn xác nhận population là giao dịch trong thời gian liên quan. Giao giữa annual duration và relationship duration là điều kiện cần trong một số trường hợp, **không đủ**.
- Nếu quan hệ thực sự được chứng minh bao phủ toàn duration của aggregate và cùng counterparty/scope, có thể dùng aggregate cho câu hỏi đúng duration ấy. Không tự phân bổ xuống subinterval.
- Nếu nguồn gọi X là “giao dịch với bên liên quan trong năm” nhưng quan hệ bắt đầu giữa năm và không rõ định nghĩa tập, có thể quy thuộc X theo đúng mô tả nguồn; không đổi thành “phát sinh sau ngày bắt đầu” hoặc khẳng định không có giao dịch trước đó.
- Compare-two-periods: kiểm tra khả năng so sánh, không temporal intersection. Restatement và thay đổi hợp nhất cần bridge hoặc separate presentation.
- Collateral: effective binding cần bao phủ thời điểm được hỏi; purpose-of-funding, ownership và collateral là các relations riêng, không tự ghép vì đồng thời.

## 4. Hợp đồng phép tính: aggregation_proof trước numeric result

Executor receipt bắt buộc có hai kết quả khác nhau: `arithmetic_status` và `semantic_admission`. Chỉ có số học chính xác không đủ cho phép render kết luận.

`aggregation_proof` gồm: target population/definition; input observation/version/value refs; component_role; partition refs; tập rời/bao hàm/giao/unknown có witness; completeness; scope/time/measure/currency/unit/scale/basis compatibility; numerator/denominator definitions khi là tỷ lệ; mapping/dedup/allocation proof; formula/rule version; precision/rounding; exclusions và lý do; decision valid/invalid/unknown.

Các trường hợp:

- SUM: cần các tập phù hợp không đếm trùng, hoặc công thức xử lý giao đã chứng minh. Tổng một subset có thể hợp lệ nhưng phải gọi là subtotal, không total toàn population.
- Inclusion–exclusion: số giả lập short=300 gồm current portion=80, long-before-current=600 → 300+600−80=820 **chỉ khi** 80 được chứng minh là toàn phần giao và các basis phù hợp. Không tự trừ một số gần tên.
- Ratio: tử và mẫu phải đúng metric definition, cùng cơ sở cần thiết và population phù hợp. Không lấy tổng một bảng marginal làm mẫu số mặc định.
- Join hai marginal tables: ngành × chất lượng không có joint distribution → không tính subgroup intersection.
- Allocation: một khoản nợ tài trợ ba dự án không tạo ba số dư bằng toàn bộ khoản nợ; thiếu allocation proof thì chỉ trả quan hệ không phân bổ.
- Ranking: cần metric, target population, comparable basis, dedup và dữ liệu/bounds đủ loại trừ đối thủ. Chỉ source-complete là chưa đủ.
- Currency/measurement conversion: có conversion receipt và tỷ giá/basis đúng ngày; không cộng nguyên tệ với số đã quy đổi hoặc gộp fair value với gross cost.

`invalid/unknown` không được đưa numeric result vào factual answer; trace có thể lưu diagnostic có phân quyền, người dùng nhận lý do và các dữ kiện riêng được phép.

## 5. Completeness theo chính câu hỏi

AnswerCoverageDecision gồm requested_scope, answered_scope, target population, covered/unresolved/residual populations, source_coverage_refs, quantifier, rank/existence proof, truncation, answer_status và reasons. Phân quyền áp dụng cho cả lý do/metadata; không tiết lộ có nguồn riêng tư bị chặn.

| Quantifier | Đủ để kết luận | Khi chưa đủ |
|---|---|---|
| exists | Một witness hợp lệ cho đúng câu hỏi | Chưa thấy witness → unknown, không false |
| list-found | Tập witness hợp lệ, scope công khai | partial được phép |
| all | Toàn target population được chứng minh bao phủ và không bị cắt | partial/scoped, không nói “toàn bộ” |
| none | Phủ định có nguồn đúng phạm vi hoặc tập mục tiêu thật sự đầy đủ không có witness | unknown; phân biệt “nguồn không liệt kê” với “không tồn tại” |
| unique | Một witness và proof không có đối thủ trong target population | “một đối tác được ghi nhận”, không “duy nhất” |
| largest | Đã loại trừ mọi đối thủ còn có thể vượt; xử lý ties | named-only scoped hoặc insufficient |

Ví dụ giả lập A=300, B=200, Other=500: có thể nói A lớn nhất **trong các đối tác được nêu tên riêng**; không kết luận A là chủ nợ lớn nhất toàn bộ. Other không được coi là một pháp nhân. Với Other=150 và proof mọi thành phần không âm, toàn bộ population đã bao phủ, cùng measure/basis, upper bound 150 có thể giúp chứng minh A đứng đầu; nếu không có bound proof thì vẫn scoped.

## 6. Gate theo năng lực, không theo tất cả G01–G13

| Bật năng lực | Điều kiện phải hoàn thiện |
|---|---|
| Q01 G05 theo đối tác | Kiểu/roles aggregate, report context, proof bundles, answer scope |
| Q03/Q07 phép tính/xếp hạng | Thêm population/aggregation/ranking proof |
| Q04/Q05 G07 | Thêm time motif, transaction population và balance/flow separation |
| Q06 G06 | Thêm clause/pair bindings và allocation restriction |
| public_knowledge_as_of | Thêm sufficient-proof publication timing/version selection |
| Multi-release/rollback | Release membership, supersession và current revocation tách biệt |

Giữ phạm vi rộng G01–G13, nhưng hoàn thiện/bật theo contract. Các bộ dữ liệu mới chỉ được làm đầu vào candidate sau quyền và snapshot phù hợp. Không suy “đã có contract spec” thành “đã có code hoặc source support”.
