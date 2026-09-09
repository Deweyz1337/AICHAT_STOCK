# R3 — Proof bundles và dấu vết trả lời v0.2

Trạng thái: đặc tả thiết kế, chưa chạy hoặc chứng nhận hệ thống. Cụ thể hóa [thiết kế tổng thể](R3_FINANCIAL_RELATIONSHIP_GRAPH_DESIGN_20260909.md), [registry](R3_SEMANTIC_REGISTRY_20260909.md) và [query contracts](R3_QUERY_CONTRACTS_20260909.md).

## 1. EvidenceAnchor, ProofBundle và ProofPlan

### 1.1 Ba tầng logic

1. `EvidenceAnchor`: vị trí nội dung bất biến. Trỏ source system/record snapshot/version/hash + logical table/row/column/chunk/line/page thực có; có access/revocation và publication metadata. Hash chứng minh nội dung không đổi, không chứng minh nội dung đúng.
2. `ProofBundle`: **AND** của những thành phần cần cùng nhau để chứng minh một claim/thuộc tính trong context cụ thể. Ví dụ cell + period header + currency/unit + group header + applicable footnote. Đánh dấu từng required slot, witness và contextual dependency; không yêu cầu một kiểu slot không có nghĩa với dạng nguồn đó.
3. `ProofPlan`: tập bundle tương thích đủ chứng minh **toàn bộ obligations của kết luận**, bao gồm join/binding và phép tính. Các ProofPlan đủ, tương đương và được policy chấp nhận có thể là **OR** thay thế nhau. Không phải bất kỳ các anchor rời rạc nào cũng ghép được thành plan đủ.

Ví dụ: amount được chứng minh bởi bundle B1=(value A + header B + unit C) HOẶC B2=(value D + header E). Không cho (A+E) nếu không có mapping được chứng minh. Một public bundle chỉ chứng minh tên ngân hàng không là phương án thay thế cho private amount bundle.

Bundle fields tối thiểu: bundle_id/version, asserted_claim_id/attribute_paths, context_signature, required_slots, witness_anchor_ids, mapping/binding proof refs, source_authority_decision, verification_status, coverage_of_assertion, dependency hashes. Thuộc tính optional không bị biến thành bắt buộc cho mọi query; required set do QuestionContract + semantics của source xác định.

Context signature gồm đúng observed/reporting subject, metric/measure, time/period, scope, currency/unit/basis, population và source-version compatibility. Nhiều nguồn chỉ là alternative khi thực sự chứng minh cùng assertion/version được phép; source B có số khác không phải alternate cho fact của source A. Nó tạo candidate/conflict hoặc superseding version riêng.

### 1.2 Quy tắc chọn proof

- Loại các anchors/bundles trái quyền, bị thu hồi, invalidated hoặc sai time_mode. Không đọc nội dung trái quyền rồi chỉ bỏ citation ở cuối.
- Kiểm tra required slots và semantic binding; đủ số lượng anchors không đủ.
- Tìm **một plan đủ và nhất quán** cho obligations của câu hỏi. Không cần thu thập mọi alternate để trả lời.
- Một anchor có thể dùng cho nhiều thuộc tính nếu nội dung thực chứng minh chúng. Metadata hoặc same-page tự nó không chứng minh mapping tới hàng.
- Serving manifest pin cả tập bundle/plan được phép cùng source/version hashes. Chỉ chọn alternate đã thuộc tập pin và còn admissible; proof mới ngoài manifest cần release/manifest mới được duyệt, không sửa support âm thầm trong release bất biến.
- Source-authority rules và conflict decisions có version. Không chọn bundle chỉ vì rẻ nhất, cũ nhất hoặc làm câu trả lời trông đầy đủ hơn.
- Quy tắc suy dẫn nằm trong registry/query contract; không xây bộ suy luận logic tổng quát hoặc cho LLM tạo proof rules mới.

## 2. Quyền, thu hồi và thời điểm đủ bằng chứng

### 2.1 AND/OR không phải phép gộp ACL tùy ý

Người hỏi cần được phép dùng **mọi required anchor/input** trong plan đã chọn, kể cả evidence chỉ dùng để resolve identity, join hoặc tính toán. Nguồn public không tẩy quyền của thông tin private. Những plan không thể dùng không được làm thay đổi câu trả lời public qua leaked counts, ranks hoặc error descriptions.

Nếu B1 bị mất một required anchor: B1 không đủ. Nếu B2 độc lập vẫn đủ, tương thích và được quyền: claim có thể tiếp tục được dùng sau revalidation bằng B2. Nếu không còn plan đủ: bỏ claim khỏi factual answer hoặc degrade theo contract. Không dùng còn sót một header để giữ giá trị mất nguồn.

Cache và phần trình bày trace có dữ liệu hoặc quyết định dựa trên nguồn bị thu hồi phải invalidated và rebuild ngay cả khi có alternate B2. AuditTrace gốc giữ append-only theo policy lưu giữ; ghi thêm revocation/revalidation event và tạo trace_id mới cho câu trả lời mới, không ghi đè lịch sử. Quyền hiện tại kiểm soát cả việc xem lại trace cũ. Không chỉ đổi citation URL trên câu trả lời cũ. Policy hiện tại áp dụng cho nguồn và dependency closure ở mọi đường đi, kể cả cache và rollback.

### 2.2 Point-in-time của bộ đủ

Với plan bắt buộc dùng inputs A, B và join/binding evidence J, mốc đủ công khai không sớm hơn `max(public_at(A), public_at(B), public_at(J))`, bao gồm các dependency nguồn bắt buộc khác. Không lấy ngày sớm nhất của danh sách evidence.

Nếu có nhiều complete alternative plans, xét riêng từng plan dưới **current authorization**, source authority, version policy và cutoff K. Có thể chọn plan có mọi required source public không muộn hơn K; không trộn input giữa các plan để tạo ngày sớm giả. Một ngày publication unknown làm plan đó chưa đủ cho point-in-time; alternate đầy đủ có thời gian xác minh vẫn có thể đủ.

Với ngày/tháng có precision thấp, dùng upper bound của mốc công khai để chứng minh `<= K`. Nếu bounds giao K thì không biết đã công khai trước K. Giữ raw date, normalized bounds, precision và source proof; không dùng ngày ký, ngày audit hoặc ingest thay thế.

Tách `public_evidence_available_at` khỏi `system_verified_at` và `release_activated_at`. Truy vấn hồi cứu về thông tin đã công khai có thể tính lại bằng rule được duyệt hôm nay trên dữ liệu đủ trước K; không được nói rằng **hệ thống đã biết/đã trả lời** từ lúc đó. Muốn tái hiện hành vi hệ thống lịch sử phải pin thêm runtime/rule/release/decision state khi đó. Hiệu lực quan hệ tại T vẫn là phép kiểm riêng theo motif.

## 3. Ba trục trạng thái phục vụ

| Trục | Quy tắc |
|---|---|
| Release membership | Claim/version và projection đã pin nằm trong manifest nào; immutable |
| Supersession | C2 thay thế C1 trong ngữ cảnh/version policy nào; không xóa C1 và không tự xóa membership cũ |
| Current admissibility | Quyền, source revocation, fact invalidation/correction đã xác nhận, dependency health tại lúc phục vụ |

Rollback M2→M1: C1 có thể phục vụ theo M1 dù đã có C2 supersede, nếu C1 vẫn admissible và câu hỏi cho phép snapshot đó. Không dùng bộ lọc trạng thái toàn cục `published` để loại mất C1.

Nếu C1 hoặc nguồn bắt buộc bị thu hồi quyền, rollback không khôi phục quyền. Nếu C1 được xác nhận là fact sai, không phục hồi nó như sự thật chỉ vì manifest cũ còn chứa C1. Việc giải thích lịch sử “bản cũ từng ghi…” là kết luận quy thuộc riêng, phải qua policy/citation phù hợp và không vượt quyền thu hồi.

Một source bị rút làm bằng chứng không nhất thiết đồng nghĩa chính fact đã được xác nhận sai. Phân biệt source_access_revoked, source_withdrawn, assertion_invalidated, superseded. Alternate proof có thể cứu trường hợp mất một nguồn, nhưng không được né một quyết định invalidation áp dụng cho chính assertion.

M1 là release cũ thì output phải ghi release/as-of scope, không quảng cáo là snapshot mới nhất. Một request yêu cầu latest phải dùng policy latest hoặc thông báo đang phục vụ snapshot cũ; không âm thầm biến rollback thành câu trả lời latest.

## 4. AnswerTrace: hợp đồng đầu ra nội bộ

| Phần trace | Trường cần có |
|---|---|
| Request | trace_id, contract_id/version, normalized question obligations, requested_scope/population/time_mode/T/K, authorization context hash |
| Snapshot | serving_manifest_id/hash, schema/rule/metric-policy versions, selected claim/version IDs, supersession decisions và current revocation evaluation |
| Proof | required assertion/attribute slots, selected complete bundle/plan IDs, source hashes/locators, rejected alternatives bằng reason codes có phân quyền |
| Join | motif_id/version, input IDs, identity resolution, context compatibility, binding/clause/assertion-group witness gồm participant-role tuple, time rule/result, population compatibility và decision |
| Calculation | R1/R2 execution receipt ID/version, input value refs, formula, arithmetic_status, aggregation_proof, semantic_admission, result/rounding khi được phép |
| Answer coverage | requested vs answered scope, witness/residual populations, quantifier proof, partial/scoped/full/unknown, truncation và giới hạn |
| Render | approved output claims, citation-to-attribute map, statement qualification, no-output reasons, optional synthesis provider status |
| Reproducibility | dependency fingerprint, non-deterministic components và giới hạn replay; không hứa byte-identical LLM output |

`JoinDecision` là bắt buộc ngay cả khi mọi input claim đều accepted. Nó phải nói rõ vì sao đường đi chứng minh **kết luận cuối**, không chỉ liệt kê cạnh thành phần. Join không có evidence binding hoặc population/time-compatible thì output claim không được admission.

Với nhiều bên, trace phải ghi role bindings cho đúng nghĩa vụ/tài sản/subset trong kết luận. Nếu pair P1–O1 đúng nhưng role creditor K1 chỉ được chứng minh ở clause khác, kết luận P1–O1–K1 vẫn bị chặn. Unknown role không chặn query chỉ cần pair; nó chỉ chặn obligations cần role đó.

Trace chi tiết có thể chứa dữ liệu riêng tư nên không public toàn bộ. User-facing explanation chỉ hiển thị proof/citations được quyền và đủ để hiểu kết luận; không leak private alternatives, tồn tại entity khác tenant hay policy internals.

Reason codes tối thiểu: `TYPE_ROLE_MISMATCH`, `LEGAL_OBLIGOR_UNRESOLVED`, `PROOF_INCOMPLETE`, `PROOF_CONTEXT_MISMATCH`, `PAIR_BINDING_UNPROVEN`, `FLOW_POPULATION_UNPROVEN`, `PUBLICATION_CUTOFF_UNPROVEN`, `COMPARABILITY_UNPROVEN`, `POPULATION_OVERLAP_UNKNOWN`, `DENOMINATOR_UNPROVEN`, `RANK_COVERAGE_INSUFFICIENT`, `SOURCE_REVOKED`, `ASSERTION_INVALIDATED`, `BUDGET_TRUNCATED`. Private denial chỉ render thông báo an toàn, không mặc định phơi reason/raw IDs.

## 5. Ví dụ trace ngữ nghĩa — số liệu giả lập

Question: “Chủ nợ lớn nhất của nhóm A tại T là ai?”. Input bảng đầy đủ theo nguồn: Bank B=300, Bank C=200, Other=500. Scope hợp nhất; legal borrower unknown.

- Contract: Q07, requested population=mọi chủ nợ được bao phủ bởi báo cáo, not named-only.
- Selected proof: bảng + header kỳ/đơn vị + group/context + chú thích Other, tất cả đủ quyền.
- Join: REPORTS_POSITION và HAS_DISCLOSED_CREDITOR hợp lệ ở report-scope; không có và không cần legal-debtor join cho phiên bản câu hỏi này.
- Calculation: B>C được xác định; không có proof để loại trừ một đối tác trong Other lớn hơn B.
- Answer coverage: `answered_scoped`, answered population=named counterparties; residual=Other, reason=RANK_COVERAGE_INSUFFICIENT.
- Render được phép: “Trong các chủ nợ được nêu tên riêng trong bảng, B lớn nhất. Chưa đủ dữ liệu xác định chủ nợ lớn nhất toàn bộ.”
- Render bị cấm: “B là chủ nợ lớn nhất của nhóm A.”

Nếu người dùng chỉ hỏi tên các chủ nợ được tìm thấy, Q01 trả partial/scoped mà không bị yêu cầu proof của một bài toán ranking không được hỏi.

## 6. Ngân sách và thu hồi không được cắt mất semantics

Lựa chọn giữ nguyên complete proof bundle và dependency cần cho kết luận. Nếu vượt token/byte/time budget: lấy ít kết quả hơn hoặc trả partial/insufficient; không cắt footnote bắt buộc để giữ số lượng kết quả.

Số 40 anchors trong bản đầu chỉ là tham số thử nghiệm, không là tiêu chuẩn semantics. Triển khai phải có giới hạn tổng token/byte và số node/edge, đồng thời chỉ admit kết luận có proof còn đầy đủ trong budget. Không đổi đơn vị thành 40 bundles rồi mặc định mọi bundle có kích thước nhỏ.
