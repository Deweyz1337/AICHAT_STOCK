# Thiết kế lại R3 Financial Relationship GraphRAG

Ngày: 2026-09-09

Trạng thái: **PROPOSED — chỉ thiết kế, chưa phê duyệt triển khai**

Phạm vi: chatbot tài chính/chứng khoán; R3b Graph Relations, gọi tắt là R3 trong tài liệu này.
Không thực hiện: sửa code, migration, chạy pipeline, thay đổi DB, apply, publish, bật B.AI hay triển khai server.

Tài liệu đề xuất mở rộng thiết kế, không tự thay thế ADR đang được chấp nhận và không chứng nhận các module hiện đã hoạt động. Các tên entity/predicate dưới đây là hợp đồng ngữ nghĩa đề xuất, không phải API đã tồn tại.

### Bộ hợp đồng ngữ nghĩa v0.2 — đã cụ thể hóa sau nhận xét

Bốn đầu ra thiết kế bổ sung, không phải code/test đã chạy:

1. [Registry kiểu, vai trò và ràng buộc ghép](R3_SEMANTIC_REGISTRY_20260909.md): chốt các kiểu tổng hợp, projections và binding theo điều khoản; không tạo Agreement giả.
2. [Hợp đồng câu hỏi và phép tính](R3_QUERY_CONTRACTS_20260909.md): điều kiện cho từng motif, temporal/population joins, aggregation proof và độ đầy đủ của chính câu trả lời.
3. [Đặc tả fixture và kết quả kỳ vọng](R3_FIXTURE_SPEC_20260909.md): 14 nhóm ca giả lập và 6 ca bám mẫu MD; allowed/forbidden claims và biến thể làm thay đổi kết quả. Chưa là executable tests hoặc PDF gold.
4. [Proof bundles và answer trace](R3_ANSWER_TRACE_SPEC_20260909.md): AND/OR bằng chứng, mốc đủ thông tin, quyền/thu hồi, release rollback và proof của đường đi.

Trong **bộ đề xuất này**, các hợp đồng v0.2 là phần cụ thể hóa có ưu tiên cho lát cắt tương ứng; danh mục G01–G13 vẫn giữ phạm vi đích. Không thay ADR đang có hoặc bật năng lực chỉ vì đã có đặc tả. Hạng mục tiếp theo là hiện thực các hợp đồng đã duyệt khi được yêu cầu code, không tiếp tục mở rộng danh mục bằng các cảnh báo chung.

**Mức kiểm chứng nguồn:** bản nháp ban đầu dựa trên tài liệu/schema, chưa đọc BCTC. Sau phản biện của người dùng, đã đọc trực tiếp 33 chunk thuộc 6 BCTC năm 2025 trong DB, gồm 32 trang nguồn phân biệt và một biểu diễn bảng trùng nguồn. Đây là lấy mẫu thuyết minh, **không phải đã đọc toàn bộ 6 báo cáo, toàn corpus hay đối chiếu PDF gốc**. Mục 15 ghi nguồn và tác động lên thiết kế; các nhóm chưa khảo sát vẫn là đề xuất, không phải năng lực đã xác nhận.

## 1. Quyết định thiết kế chính

R3 là **graph quan hệ tài chính có bằng chứng, thời gian và ngữ cảnh báo cáo**, phục vụ truy vấn quan hệ trong chatbot. Không đồng nhất R3 với danh sách lãnh đạo/công ty con, không biến mọi ô số liệu thành cạnh graph, và không coi graph là bộ máy suy luận tự do.

Thiết kế dựa trên năm thành phần:

1. **Thực thể có danh tính:** pháp nhân, cá nhân, chứng khoán, tài sản cụ thể, dự án.
2. **Đối tượng nghiệp vụ nhiều bên:** vị thế sở hữu, nhiệm kỳ chức vụ, hợp đồng, khoản vay, bảo đảm, bảo lãnh, giao dịch, sự kiện.
3. **Quan sát tài chính:** số dư, biến động, tỷ lệ, kỳ hạn, giá trị… tham chiếu nguồn số liệu có kiểu từ R1/R2.
4. **Khẳng định có ngữ cảnh:** ai liên quan với ai/cái gì, theo vai trò nào, trong thời gian và phạm vi nào.
5. **Bằng chứng và quyết định:** chứng minh từng khẳng định/thuộc tính, ghi nhận xung đột, kiểm duyệt, phiên bản và quyền truy cập.

Đơn vị thiết kế là **nhóm câu hỏi có thể trả lời**, không phải một số lượng predicate cố định. Đơn vị đánh giá độ phủ là **công ty × nhóm quan hệ × kỳ × phạm vi báo cáo**, không phải “công ty đã publish/chưa publish”.

## 2. Ranh giới với các R khác

| Năng lực | Nhiệm vụ | R3 không thay thế |
|---|---|---|
| R1 — Clean Core Chat | Kiến thức chuẩn hóa, số liệu chuẩn có cấu trúc, chỉ số và tính toán xác định | Nguồn chuẩn của tổng tài sản, nợ phải trả, doanh thu, các tỷ lệ |
| R2 — Document/Table Evidence | Văn bản, bảng, thuyết minh; ô số liệu có kiểu và tính toán gắn bằng chứng | Nội dung nguồn, cấu trúc bảng và giá trị có dẫn chứng |
| R3a — Current Evidence | Tìm công bố/tin mới qua nguồn và chính sách được cho phép | Tin mới không tự trở thành cạnh graph đã publish |
| R3b — Graph Relations | Danh tính, quan hệ, chuỗi liên kết, sự kiện và liên kết xuyên tài liệu/thời gian | Không tự tạo số liệu hay quan hệ nhân quả |
| R4 — Async Research | Nghiên cứu nhiều bước, nhiều nguồn; ngân sách, tiến độ, hủy và artifact | Không chạy nghiên cứu không giới hạn trong một truy vấn graph |

Ví dụ “tổng nợ là bao nhiêu?” thường chỉ cần R1; “thuyết minh nợ nói gì?” có thể chỉ cần R2. R3 có ích rõ nhất khi hỏi “nợ với ai, theo hợp đồng nào, được ai bảo lãnh, gắn với tài sản/dự án nào, thay đổi ra sao?”. Không buộc câu hỏi đơn giản phải đi qua graph.

R1 tính trên fact/metric chuẩn đã được tiếp nhận theo version; R2 có thể tính tạm thời trên các ô nguồn đã xác minh trong phạm vi câu trả lời. Kết quả R2 không tự thành canonical fact của R1. R3 dùng tham chiếu hoặc execution receipt của từng bên, không sao chép kết quả thành số liệu có thẩm quyền mới.

## 3. Danh mục nhóm quan hệ đầy đủ

Tất cả nhóm dưới đây thuộc thiết kế đích. Thứ tự triển khai không làm các nhóm sau trở thành ngoài phạm vi. Khả năng bật từng nhóm phụ thuộc nguồn và kiểm chứng, không phụ thuộc việc đã publish xong cả universe ở nhóm trước.

| Nhóm | Nội dung phải biểu diễn | Câu hỏi chatbot mục tiêu |
|---|---|---|
| G01. Danh tính và cấu trúc doanh nghiệp | Pháp nhân, tên/mã lịch sử, công ty mẹ/con, liên kết, liên doanh, chi nhánh, phạm vi hợp nhất | “A gồm những pháp nhân nào? Cơ cấu khác gì giữa hai kỳ?” |
| G02. Sở hữu và kiểm soát | Cổ đông, loại quyền, tỷ lệ kinh tế, quyền biểu quyết, trực tiếp/gián tiếp, cơ sở kiểm soát được công bố | “Ai sở hữu A? A liên kết gián tiếp với B qua đâu?” |
| G03. Quản trị và nhân sự chủ chốt | Chức vụ, nhiệm kỳ, bổ nhiệm, thôi nhiệm, đại diện pháp luật, người đại diện phần vốn | “Ai giữ chức vụ tại cả A và B trong cùng thời gian?” |
| G04. Tài sản và đầu tư | Tài sản được nhận diện, nhóm tài sản, quyền sử dụng, dự án, đầu tư tài chính, xây dựng dở dang, khoản phải thu | “Tài sản nào gắn với dự án X? Khoản phải thu là từ bên nào?” |
| G05. Nợ và nguồn tài trợ | Hạn mức, hợp đồng, lần giải ngân, trái phiếu, thuê, nghĩa vụ phải trả, bên vay/cho vay, kỳ hạn, lãi suất, điều kiện | “Các khoản vay đến hạn, chủ nợ và điều kiện liên quan là gì?” |
| G06. Bảo đảm và bảo lãnh | Tài sản/nhóm tài sản bảo đảm, bên cung cấp, nghĩa vụ được bảo đảm, bên thụ hưởng, giới hạn bảo lãnh | “Tài sản nào bảo đảm khoản nợ nào? A bảo lãnh cho nghĩa vụ của ai?” |
| G07. Bên liên quan và giao dịch | Cơ sở quan hệ được công bố, bên giao dịch, loại giao dịch, số phát sinh, số dư, điều khoản | “A có giao dịch gì với bên liên quan, và còn phải thu/phải trả bao nhiêu?” |
| G08. Hoạt động kinh doanh và chuỗi giá trị | Phân khúc, sản phẩm, địa bàn, khách hàng/nhà cung cấp trọng yếu, hợp đồng, dự án | “A tập trung vào thị trường/khách hàng nào? Dự án nào liên kết với hợp đồng nào?” |
| G09. Vốn và phân phối | Công cụ vốn, phát hành, mua lại, chuyển đổi, cổ tức, thay đổi số lượng/quyền sở hữu | “Sự kiện nào làm thay đổi vốn và quyền của cổ đông?” |
| G10. Sự kiện và tái cấu trúc | M&A, thoái vốn, sáp nhập, tái cơ cấu nợ, thanh lý, thay đổi kiểm soát, sự kiện sau kỳ | “Sự kiện nào thay đổi cấu trúc sở hữu hoặc nghĩa vụ tài chính?” |
| G11. Rủi ro, cam kết và nghĩa vụ tiềm tàng | Tranh chấp, cam kết đầu tư, vi phạm điều kiện được công bố, rủi ro tỷ giá/lãi suất/tập trung, biện pháp phòng ngừa | “Cam kết/rủi ro nào liên quan tới khoản vay, tài sản hoặc đối tác này?” |
| G12. Cầu nối báo cáo và giải thích | Khái niệm tài chính, quan sát số liệu, chỉ tiêu, bảng/thuyết minh, chính sách kế toán, điều chỉnh hồi tố, giải trình | “Thuyết minh/sự kiện nào được công ty dùng để giải thích biến động chỉ tiêu?” |
| G13. Quy định và quy trình liên quan | Điều khoản pháp lý, sửa đổi/hiệu lực, yêu cầu công bố, vai trò/tài liệu/bước quy trình nội bộ được phép | “Quy định hoặc quy trình nào được tài liệu dẫn chiếu cho sự kiện này?” |

G13 là module mở rộng của cùng thiết kế, chỉ bật khi có corpus pháp lý/quy trình được duyệt. Không suy đoán DB hiện đã có đủ dữ liệu cho G13 hoặc bất kỳ nhóm mới nào. Không phát triển Trading Agents, giao dịch tự động hoặc tư vấn pháp lý tự động trong R3.

### 3.1 Bao phủ khái niệm tài chính và đặc thù ngành

FinancialConcept registry bao phủ tài sản, nợ phải trả, vốn chủ sở hữu, doanh thu, chi phí và dòng tiền; có subtype, định nghĩa, nhãn nguồn và chuẩn/phạm vi áp dụng. Mapping giữa hai taxonomy chỉ được dùng khi đã xác nhận tương đương, không gom các chỉ tiêu gần tên thành một chỉ tiêu. Định nghĩa kiến thức vẫn do R1 hoặc tài liệu R2 phục vụ; registry của R3 chỉ hỗ trợ nối đúng khái niệm với observation và đối tượng nghiệp vụ.

Không dùng một mẫu doanh nghiệp sản xuất cho tất cả công ty. Các profile dưới đây tái sử dụng G01–G12 nhưng bổ sung loại đối tượng, vai trò và template theo nguồn:

- **Ngân hàng/tổ chức tín dụng:** quan hệ khách hàng vay, khoản cho vay, tiền gửi/nguồn huy động, giao dịch liên ngân hàng, bảo đảm và phân loại/dự phòng được công bố. Cùng một hợp đồng có thể là tài sản của bên cho vay và nghĩa vụ của bên vay; không gộp hai report context.
- **Chứng khoán/quản lý tài sản:** cho vay ký quỹ, repo và danh mục đầu tư được nhận diện; phân biệt tài sản/nghĩa vụ của công ty với tài sản khách hàng được nguồn trình bày riêng.
- **Bảo hiểm:** hợp đồng/nhóm hợp đồng được công bố, tái bảo hiểm, nghĩa vụ và khoản thu hồi liên quan; không gộp gross/net hoặc đếm mọi hợp đồng thành đối tượng cá thể khi nguồn chỉ có số tổng hợp.
- **Bất động sản/xây dựng/hạ tầng:** dự án, quyền sử dụng tài sản, xây dựng dở dang, tiến độ, hợp đồng, phải thu và tiền nhận trước; không coi tiền khách trả trước là doanh thu nếu nguồn chưa ghi nhận như vậy.
- **Sản xuất/thương mại/dịch vụ:** tài sản, hàng tồn kho, đối tác, hợp đồng, phân khúc và nguồn vốn theo cấu trúc dữ liệu thực có.

Đây là profile thiết kế, không tuyên bố đã có đủ dữ liệu chi tiết hay mapping kế toán cho mọi ngành. Nhóm ngành nào thiếu proof vẫn có observation tổng hợp đúng nguồn, không bị ép tạo các quan hệ chi tiết không tồn tại trong dữ liệu.

## 4. Mô hình thực thể và đối tượng nghiệp vụ

### 4.1 Các loại đối tượng

| Loại | Ví dụ | Quy tắc nhận diện |
|---|---|---|
| Party | LegalEntity, Person, Branch, DisclosedPartyGroup | Mã có namespace/thẩm quyền/quốc gia; tên chỉ là alias. Nhóm vô danh không được biến thành pháp nhân |
| OwnershipPosition / RoleAssignment | Một vị thế sở hữu; một người giữ một chức vụ tại một công ty trong một đợt | Không gộp các loại cổ phần, nhiệm kỳ hoặc vai trò khác nhau |
| Asset / AssetPool / Project | Tài sản cụ thể; danh mục hàng tồn kho; dự án | Phân biệt cá thể, nhóm tổng hợp và khái niệm. Tài sản không có mã chỉ có định danh cục bộ có nguồn |
| Agreement / Facility / Obligation | Hợp đồng; hạn mức; khoản nợ hoặc nghĩa vụ phát sinh | Khóa theo mã hợp đồng/phát hành khi có; không gộp chỉ vì cùng ngân hàng hoặc cùng số tiền |
| DisclosedDebtPosition / ObligationGroup / DisclosureSlice | Số dư theo ngân hàng; nhóm nợ có bảo đảm; phân tổ theo ngành/tiền tệ/kỳ hạn | Đối tượng công bố tổng hợp, không giả làm hợp đồng. Các phân tổ có thể chồng lặp trên cùng danh mục |
| Drawdown / SecurityInstrument | Lần giải ngân; trái phiếu/cổ phiếu theo đợt hoặc loại | Không đồng nhất hạn mức được cấp, số giải ngân và dư nợ |
| SecurityInterest / Guarantee | Một thỏa thuận bảo đảm/bảo lãnh có các vai trò | Hỗ trợ nhiều tài sản, nhiều nghĩa vụ, nhiều bên; không giản lược thành Company → Bank |
| Transaction / BalancePosition | Giao dịch hoặc tập giao dịch được công bố; số dư theo đối tác | Phân biệt dòng phát sinh trong kỳ và số dư tại thời điểm; phân biệt chi tiết và tổng hợp |
| Event / Exposure / Commitment / Dispute | Sự kiện, mức độ liên đới rủi ro, cam kết, tranh chấp | Giữ trạng thái dự kiến/được duyệt/hoàn tất/hủy; rủi ro tiềm năng không phải thiệt hại đã xảy ra |
| Segment / Product / Geography / RiskFactor | Bộ phận kinh doanh, sản phẩm, địa bàn, yếu tố rủi ro | Taxonomy có phiên bản; không suy quan hệ cụ thể từ nhãn ngành chung |
| FinancialConcept / FinancialObservation | Khái niệm “nợ vay”; giá trị dư nợ theo nguồn tại một thời điểm | Concept không phải số dư; observation tham chiếu R1/R2 và đủ tọa độ tài chính |
| ReportContext / SourceVersion / EvidenceAnchor | Ngữ cảnh báo cáo; phiên bản DB/tài liệu; vùng bằng chứng | Nhận diện nguồn và phạm vi, không chỉ URL hoặc tên file Markdown |
| Policy / LegalProvision / ProcessStep | Chính sách, điều khoản, bước quy trình | Nguồn, phiên bản và hiệu lực; áp dụng có điều kiện, không tự kết luận tuân thủ |

`Party` là kiểu bao; `Asset` không đồng nghĩa toàn bộ “tổng tài sản”. Một con số tổng nợ phải trả không tạo ra một hợp đồng nợ tưởng tượng. Với thuế, dự phòng hoặc nghĩa vụ chưa có đối tác cụ thể, giữ observation/obligation ở mức công bố; không bắt buộc tạo chủ nợ giả.

### 4.2 Vì sao cần đối tượng trung gian

Ví dụ hoàn toàn minh họa, không phải dữ liệu công ty thật:

```text
Công ty A ──BORROWER_UNDER──> Hợp đồng L1 <──LENDER_UNDER── Ngân hàng B
                                  │
                         ORIGINATES_OBLIGATION
                                  ↓
                             Nghĩa vụ O1
                                  ↑
                       SECURES_OBLIGATION
                                  │
                        Thỏa thuận bảo đảm S1
                            │              │
                   HAS_COLLATERAL     GRANTED_BY
                            ↓              ↓
                      Nhóm tài sản P     Công ty C
```

Số dư của O1 tại cuối quý, hạn mức L1 và giá trị P là **ba observation khác nhau**, không phải ba cách ghi cùng một số tiền. Nếu nguồn chỉ nói bảo đảm chung cho nhiều hợp đồng, giữ tập nghĩa vụ hoặc phạm vi hợp đồng được nêu; không tự phân bổ giá trị tài sản cho từng khoản vay.

Sơ đồ trên chỉ minh họa một trường hợp đơn. Với nhiều tài sản/nghĩa vụ, phải có CollateralBinding theo clause/pair/subset **và participant-role tuple** như registry v0.2; membership cùng thỏa thuận không đủ chứng minh cặp bảo đảm hoặc bên bảo lãnh/chủ nợ của cặp đó. `SecurityInterest` trong mô hình khung được cụ thể hóa thành SecurityArrangement + binding, không là hai bản ghi sự thật song song.

## 5. Danh mục quan hệ và quy tắc ngữ nghĩa

Các tên dưới đây có hướng rõ ràng. Quan hệ nhiều bên dùng đối tượng trung gian; cạnh rút gọn chỉ là projection có lineage, không là nguồn sự thật thứ hai. Registry phải khai báo domain/range, thuộc tính bắt buộc, cardinality, tính đối xứng/bắc cầu, quy tắc thời gian và điều kiện suy dẫn cho từng predicate.

**Chọn một biểu diễn có thẩm quyền cho mỗi loại fact:** quan hệ nhiều bên chỉ lưu chính thức bằng BusinessObject + Participant(role), với mỗi vai trò/thuộc tính gắn ClaimEvidence. Các cạnh hướng bên dưới là view truy vấn được sinh từ đó, không được review, cập nhật hoặc publish độc lập như một fact thứ hai. Quan hệ hai ngôi thật sự có thể dùng một binary claim nếu registry chỉ định; không cho cùng nghiệp vụ tùy ý lưu theo cả hai cách. Mặc định không đối xứng, không bắc cầu; inverse view chỉ đảo hướng fact đã có và bảo toàn toàn bộ qualifier.

### 5.1 Danh tính, cấu trúc, sở hữu và quản trị

| Quan hệ đề xuất | Hướng | Điều kiện/ý nghĩa |
|---|---|---|
| `HAS_IDENTIFIER` / `HAS_ALIAS` | Party → Identifier/Alias | Có loại mã, cơ quan cấp, thời gian và nguồn; alias không đủ để merge |
| `BRANCH_OF` | Branch → LegalEntity | Chi nhánh không tự được coi là công ty con |
| `HOLDS_POSITION` / `IN_ISSUER` | Party → OwnershipPosition → LegalEntity | Tỷ lệ lợi ích, biểu quyết, số lượng, loại quyền là các thuộc tính/observation tách biệt |
| `CONTROLS` / `SUBSIDIARY_OF` | Party → LegalEntity / LegalEntity → LegalEntity | Cơ sở được nguồn xác nhận hoặc quy tắc được duyệt; không lấy >50% làm bằng chứng duy nhất |
| `ASSOCIATE_OF` / `JOINT_VENTURE_OF` | LegalEntity → LegalEntity | Tách hai khái niệm; không tự đổi “liên kết/liên doanh” mơ hồ thành một loại xác định |
| `INCLUDED_IN_SCOPE` | LegalEntity → ReportContext | Method và kỳ hợp nhất; nằm trong báo cáo không đồng nghĩa trực tiếp sở hữu |
| `HAS_ASSIGNMENT` / `AT_ORGANIZATION` | Person → RoleAssignment → LegalEntity | Role, bộ phận, đợt/nhiệm kỳ, sự kiện bắt đầu/kết thúc và mức chính xác thời gian |
| `REPRESENTS_INTEREST_OF` | RoleAssignment → Party | Người đại diện phần vốn không tự là chủ sở hữu hưởng lợi |

Ownership path có thể truy vấn nhiều tầng nhưng không tự bắc cầu thành `CONTROLS`, `RELATED_PARTY` hoặc `HAS_SUBSIDIARY`. Tính tỷ lệ sở hữu gián tiếp chỉ được làm bởi công thức có phiên bản khi biết đủ loại quyền, phạm vi và các đường đi không cộng trùng; trường hợp sở hữu chéo/vòng hoặc thiếu dữ liệu phải trả hạn chế thay vì nhân/cộng tùy ý.

### 5.2 Tài sản, tài trợ và nghĩa vụ

| Quan hệ đề xuất | Hướng | Điều kiện/ý nghĩa |
|---|---|---|
| `OWNS_ASSET` / `USES_ASSET` / `LEASES_ASSET` | Party → Asset/AssetPool | Tách sở hữu, sử dụng và thuê; không suy quyền sở hữu từ việc ghi nhận trên bảng cân đối |
| `ALLOCATED_TO_PROJECT` | Asset/Obligation → Project | Nguồn gắn tài sản/nguồn vốn với dự án; không suy chỉ từ cùng đoạn văn |
| `BORROWER_UNDER` / `LENDER_UNDER` | Party → Agreement/Facility | Vai trò bên vay/cho vay; đại lý quản lý khoản vay không mặc nhiên là chủ nợ |
| `ORIGINATES_OBLIGATION` / `DRAWDOWN_UNDER` | Agreement → Obligation / Drawdown → Facility | Phân biệt hợp đồng, lần rút vốn, nghĩa vụ và số dư |
| `OWED_BY` / `PAYABLE_TO` | Obligation/BalancePosition → Party | Áp dụng cả vay, phải trả thương mại, thuê và nghĩa vụ khác có nguồn |
| `RECEIVABLE_BY` / `RECEIVABLE_FROM` | BalancePosition → Party | Tài sản phải thu không mặc định đồng nghĩa khoản vay |
| `HAS_TERM` / `HAS_COVENANT` / `HAS_SCHEDULE` | Agreement/Obligation → Term/Covenant/Schedule | Tiền tệ, lãi suất/cơ sở thả nổi, kỳ hạn, điều kiện; phiên bản khi sửa đổi |
| `ISSUED_BY` / `OBLIGATION_UNDER` | SecurityInstrument → Party / Obligation → SecurityInstrument | Công cụ chứng khoán và nghĩa vụ liên quan, theo đợt/loại được nhận diện |
| `REFINANCES` / `SETTLES` | Transaction/Event → Obligation | Chỉ khi nguồn xác định; giảm số dư không tự chứng minh đã thanh toán |

Lãi suất, kỳ hạn, số dư, giá gốc, khấu hao, suy giảm, gross/net, ngắn/dài hạn là thuộc tính hoặc observation theo thời gian, không tạo predicate mới cho từng chỉ tiêu. Các nghĩa vụ thuế, lương, dự phòng, doanh thu chưa thực hiện… thuộc thiết kế qua loại nghĩa vụ/khái niệm phù hợp; không ép tất cả vào “nợ vay”.

### 5.3 Bảo đảm, bảo lãnh và bên liên quan

| Quan hệ đề xuất | Hướng | Điều kiện/ý nghĩa |
|---|---|---|
| `SECURES_OBLIGATION` / `HAS_COLLATERAL` | SecurityInterest → Obligation / Asset/AssetPool | Mô hình nhiều–nhiều; có phạm vi, thứ tự ưu tiên hoặc giới hạn nếu nguồn cung cấp |
| `GRANTED_BY` / `GUARANTEED_BY` | SecurityInterest → Party / Guarantee → Party | Bên cấp bảo đảm và bên bảo lãnh là hai vai trò riêng |
| `COLLATERAL_OWNED_BY` / `SECURED_CREDITOR` / `BENEFICIARY` / `ADMINISTERED_BY` | SecurityInterest/Guarantee → Party theo role | Chủ tài sản, chủ nợ được bảo đảm, người thụ hưởng và đại lý quản lý không tự đồng nhất |
| `GUARANTEES_OBLIGATION` / `FOR_DEBTOR` | Guarantee → Obligation / Party | Phân biệt bảo lãnh cấp và nhận bằng vai trò; không tính toàn bộ hạn mức thành nợ đã ghi nhận |
| `HAS_RELATED_PARTY_ASSERTION` | ReportingEntity → RelatedPartyAssessment | Assessment có đối tác, loại quan hệ, kỳ, căn cứ và chuẩn báo cáo được nguồn nêu |
| `TRANSACTION_PARTY` | Transaction → Party | Participant có vai trò bán/mua/cho vay/nhận vay…; không giả định giao dịch đối xứng |
| `HAS_BALANCE_POSITION` | ReportContext → BalancePosition | Kết nối số dư với đối tác/loại khoản mục, phân biệt trước và sau loại trừ hợp nhất |
| `SETTLES_BALANCE` | Transaction → BalancePosition | Chỉ khi có liên kết giao dịch–số dư trực tiếp trong bằng chứng |

Hai bên cùng có một lãnh đạo hoặc cùng xuất hiện trong thuyết minh chỉ tạo cơ sở tìm kiếm, không tự chứng minh quan hệ bên liên quan. `RELATED_TO` chung chung và cạnh từ đồng xuất hiện chỉ dùng làm gợi ý tìm kiếm riêng, không được đưa vào graph fact đã publish.

Participant roles bắt buộc được phân biệt: `borrower` nhận quyền vay theo facility; `lender` cấp vốn; `debtor/obligor` chịu nghĩa vụ thanh toán; `creditor/holder` nắm quyền nhận tiền; `facility_agent` quản lý thay các bên; `security_grantor`, `collateral_owner`, `guarantor`, `beneficiary`, `security_agent` là các vai trò riêng. Cạnh `OWED_BY` trỏ tới debtor, `PAYABLE_TO` tới creditor, `RECEIVABLE_BY` tới bên có quyền thu, `RECEIVABLE_FROM` tới bên chịu khoản phải thu. Reporting entity chỉ là chủ thể lập báo cáo, không được điền thay legal borrower khi BCTC hợp nhất chưa chỉ rõ pháp nhân vay.

### 5.4 Hoạt động kinh doanh, vốn, sự kiện và rủi ro

| Quan hệ đề xuất | Hướng | Điều kiện/ý nghĩa |
|---|---|---|
| `OPERATES_SEGMENT` / `OFFERS_PRODUCT` / `OPERATES_IN` | Party → Segment/Product/Geography | Phạm vi nguồn công bố; không tự suy tỷ trọng doanh thu |
| `SUPPLIES_UNDER` / `PURCHASES_UNDER` | Party → Agreement | Hợp đồng/quan hệ thương mại được công bố, vai trò đối tác rõ |
| `HAS_CONCENTRATION` | ReportContext → ConcentrationObservation | Khách hàng vô danh là nhóm vô danh cục bộ, không đoán tên |
| `PARTICIPATES_IN_EVENT` | Party/Asset/Instrument → Event | Vai trò purchaser/target/seller/issuer/payee…; ngày thông báo khác ngày hoàn tất |
| `CHANGES_POSITION` / `CHANGES_TERMS` | Event → OwnershipPosition/RoleAssignment/Agreement | Theo before/after có chứng cứ; sự kiện dự kiến không sửa trạng thái hiện hành |
| `DECLARES_DISTRIBUTION` / `DISTRIBUTES_ON` | Party → DistributionEvent → SecurityInstrument | Loại cổ tức/quyền, ngày chốt/chi trả và trạng thái; không gộp công bố với thanh toán |
| `HAS_COMMITMENT` / `PARTY_TO_DISPUTE` | Party → Commitment/Dispute | Giữ mức độ chắc chắn, số tiền yêu cầu và nghĩa vụ được ghi nhận tách biệt |
| `HAS_EXPOSURE` / `TO_RISK_FACTOR` | Party/Obligation/Asset → Exposure → RiskFactor | Nguồn công bố hoặc phép tính xác định; ghi rõ định tính/định lượng và cơ sở |
| `MITIGATED_BY` | Exposure → HedgeInstrument/Agreement/Measure | Biện pháp được công bố; có hedge không đồng nghĩa triệt tiêu toàn bộ rủi ro |

Không publish `CAUSES` như quan hệ sự thật mặc định. “Doanh nghiệp giải thích lợi nhuận giảm do X” là **phát biểu được dẫn nguồn của doanh nghiệp**, không phải hệ thống đã chứng minh quan hệ nhân quả. Tình huống giả định thuộc R4 và phải tách khỏi graph fact.

### 5.5 Quan sát tài chính, nguồn, chính sách và quy định

| Quan hệ đề xuất | Hướng | Điều kiện/ý nghĩa |
|---|---|---|
| `ABOUT` / `MEASURES` / `IN_CONTEXT` | FinancialObservation → BusinessObject/FinancialConcept/ReportContext | Một observation có đối tượng, chỉ tiêu và tọa độ nguồn rõ |
| `HAS_COMPONENT` | FinancialObservation → FinancialObservation | Chỉ là cơ cấu được chứng minh; chưa đủ cho phép cộng nếu có chồng lặp/khác phạm vi |
| `HAS_CASH_FLOW_OBSERVATION` | Transaction/Event → FinancialObservation | Dòng tiền có nguồn và phân loại theo context; giao dịch phi tiền tệ không tự tạo cash flow |
| `REFERENCES_NOTE` | Observation/Claim → EvidenceAnchor/NoteReference | Liên kết mục thuyết minh; không có nghĩa note đã giải thích nguyên nhân hoặc chứng minh mọi thuộc tính |
| `HAS_EXPLANATION_ASSERTION` | Observation/Event → ExplanationAssertion | Ghi người phát biểu và nội dung “theo công ty/kiểm toán”, không biến thành nhân quả độc lập |
| `PREPARED_UNDER` | ReportContext → AccountingPolicy/Framework | Đúng chính sách/chuẩn được công bố, không mặc định IFRS/VAS cho toàn corpus |
| `RESTATES` / `SUPERSEDES` | Observation/Claim/SourceVersion → cùng loại | Theo đúng mục tiêu bị điều chỉnh; bản mới không xóa bản cũ dùng cho truy vấn lịch sử |
| `EVIDENCED_BY` / `DERIVED_FROM` | Claim/Observation → EvidenceAnchor / Claim/Observation | Lineage trực tiếp hoặc công thức/rule được duyệt, không dùng điểm confidence thay chứng cứ |
| `AMENDS` / `REPEALS` / `GOVERNED_BY` | LegalProvision → LegalProvision / BusinessObject → LegalProvision | Hiệu lực và điều kiện áp dụng; applicability chưa rõ phải giữ chưa xác nhận |
| `REQUIRES_ROLE` / `REQUIRES_DOCUMENT` / `PRECEDES_STEP` | ProcessStep → Role/DocumentType/ProcessStep | Chỉ với corpus quy trình được phép, phân quyền riêng |

## 6. Hợp đồng dữ liệu của một khẳng định

Không đặt toàn bộ ngữ nghĩa trong JSON tùy ý. Trường lọc/kiểm chứng quan trọng có kiểu và constraint; phần mở rộng chỉ nhận thuộc tính đã khai báo trong registry.

| Nhóm trường | Nội dung bắt buộc theo loại claim |
|---|---|
| Danh tính | claim_id, schema_version, predicate, subject/object hoặc business_object_id + participants có vai trò |
| Ngữ cảnh | tenant/access domain, legal entity, reporting entity, corpus/source namespace, consolidated/separate, phạm vi loại trừ nội bộ |
| Thời gian | valid_from/to với độ chính xác; snapshot_as_of hoặc reporting period; official known_as_of; system recorded_at và superseded_at riêng |
| Nguồn | source system, source record key/snapshot, document version, content hash, table/row/column/cell hoặc chunk/line/page thực có |
| Phương pháp | extractor/normalizer/rule/schema version; direct disclosure / deterministic derivation / attributed statement |
| Kiểm chứng | review decision, trạng thái claim, conflict group, coverage reference, reviewer/rule authority và thời điểm |
| Quyền | policy reference, classification, approved use; quyền được kiểm tra lại khi serving, không chỉ lúc publish |
| Phụ thuộc | evidence_ids, input_claim_ids, formula/rule version và release dependencies |

Mọi con số cần tọa độ: metric, measure (dư nợ/hạn mức/phát sinh/giá trị ghi sổ…), instant hoặc duration, kỳ, tiền tệ, đơn vị và scale, dấu, gross/net, basis, phạm vi hợp nhất, phiên bản nguồn và tình trạng điều chỉnh/kiểm toán khi có. Giá trị thiếu/không áp dụng/không công bố khác số 0.

Sau đọc mẫu, miền nợ dùng `debt.disclosure_granularity` (identified-obligation / identified-contract / disclosed-loan-row / counterparty-aggregate / portfolio-aggregate), cùng `observed_subject`, `reporting_subject`, `dimension_set`, `aggregation_basis` và `legal_obligor_resolution`. Không áp enum nợ cho G03/G09/G10 và không coi các mức là một thứ hạng duy nhất. Registry v0.2 khai báo các trục identity, số liệu, đối tác pháp lý và thời gian độc lập. Một hàng “Khoản vay 1” chỉ có identity cục bộ theo nguồn + ngân hàng/nhóm tiêu đề + bảng + kỳ, không là số hợp đồng. Thuộc tính chưa được nguồn nêu giữ unknown; chỉ query thực sự cần nó bị chặn, không gán mặc định theo công ty mẹ.

Schedule phân biệt ngày đơn, khoảng ngày, nhóm kỳ hạn còn lại và **kỳ hạn gốc**. Không tự biến khoảng đáo hạn thành lịch trả nợ chi tiết. `DisclosureSlice` tách các phép phân tổ theo loại khách hàng, ngành, tiền tệ, nhóm nợ và kỳ hạn; không cộng ngang các phân tổ của cùng tổng danh mục. NoteReference lưu cả số mục gốc và trạng thái resolved/ambiguous/mismatched; cùng số tiền hoặc cùng tên không đủ nối hai note.

Một claim có thể có nhiều bằng chứng; **từng thuộc tính quan trọng** phải chỉ tới bằng chứng chứng minh chính thuộc tính đó. Dẫn một đoạn có tên công ty không đủ chứng minh số tiền hoặc ngày hiệu lực trong claim.

Danh sách evidence_ids không là logic proof đủ: cần ProofBundle gồm các thành phần phải dùng cùng nhau (AND) và các complete compatible ProofPlans thay thế (OR). Quyền, cutoff và thu hồi xét trên plan đủ được chọn; public proof của tên không thay private proof của số dư. Phép tính cần aggregation_proof ngoài công thức/kết quả; phép nối cần witness đúng motif/binding, không chỉ các input claim accepted.

Đối chiếu số dư đầu/cuối kỳ với phát sinh, tiền thu/chi, chênh lệch tỷ giá, giao dịch phi tiền tệ và điều chỉnh chỉ là phép reconciliation có đầu vào đầy đủ. Lãi vay phải trả, chi phí lãi và tiền lãi đã trả là các measure khác nhau. Nếu không khớp, giữ sai lệch và nguyên nhân chưa rõ; không tạo giao dịch bù cho cân số.

R3 lưu `value_ref` tới R1 fact/version hoặc R2 typed-cell/version. Có thể materialize giá trị để lọc nhanh, nhưng chỉ là bản sao có hash, dependency và cơ chế vô hiệu hóa; không trở thành nguồn chuẩn mới. Phép cộng/chia/chuyển đổi tiền tệ đi qua executor xác định và ghi đầy đủ lineage.

### 6.1 Danh tính và khóa

- Ticker là mã thị trường có thời gian hiệu lực, không là danh tính pháp nhân vĩnh viễn.
- Mã số thuế/đăng ký/chi nhánh có namespace riêng; chỉ bridge mã cũ/mới khi có căn cứ. Không tự sửa chữ số hay merge theo tên gần giống.
- Cá nhân cùng tên không tự merge. Hợp đồng cùng đối tác/số tiền không tự merge. Không nối khoản vay qua các năm chỉ vì mô tả giống nhau.
- Đối tượng chưa đủ danh tính toàn cục có thể giữ scoped identity theo nguồn nếu đủ để trả lời cục bộ; không được tham gia join xuyên công ty khi chưa resolve.
- Business key gồm loại đối tượng + định danh nghiệp vụ/các bên + episode/class; observation key bổ sung toàn bộ tọa độ tài chính. Không tái sử dụng khóa cũ chỉ có subject/predicate/object/period cho mọi module.
- Tách identity quyết định nghiệp vụ khỏi evidence occurrences; cùng một fact được trích từ hai tài liệu không thành hai khoản nợ để cộng.
- Dữ liệu công khai đã resolve có thể dùng registry chung có kiểm soát; aliases/mentions của tenant riêng không được lộ hoặc nối xuyên tenant qua tìm kiếm.

### 6.2 Thời gian, điều chỉnh và xung đột

Hệ thống hỗ trợ hai câu hỏi khác nhau: **“đúng tại thời điểm T”** và **“đã có thông tin công bố nào trước thời điểm K”**. Ngày ingest không thay ngày công bố; ngày công bố không thay ngày bổ nhiệm/hoàn tất hợp đồng.

Nếu nguồn chỉ chứng minh một danh sách tại ngày báo cáo, lưu snapshot tại ngày đó; không tạo khoảng hiệu lực vô hạn. Không tìm thấy ngày kết thúc không chứng minh quan hệ vẫn tồn tại hôm nay. Thiếu công bố chính thức thì chưa đủ điều kiện cho factual temporal serving theo gate hiện hành, không lan việc thiếu đó thành lỗi của mọi nguồn khác cùng công ty.

Điều chỉnh hồi tố giữ cả bản trước và bản sau; truy vấn point-in-time không dùng thông tin tương lai. Một hợp đồng/nhiệm kỳ kéo dài nhiều kỳ là cùng đối tượng khi identity được chứng minh, nhưng các observation vẫn riêng theo kỳ.

Xung đột được phân biệt: khác phạm vi hợp nhất, khác kỳ/loại số tiền, bản điều chỉnh hợp lệ, lỗi trích xuất, hoặc mâu thuẫn thực sự. Không dùng “bản mới nhất”, số lượng nguồn đồng ý hoặc điểm LLM làm quy tắc thắng chung. Chính sách thẩm quyền theo loại fact và mục đích truy vấn quyết định; nếu vẫn mâu thuẫn thì trả hai phát biểu có nguồn hoặc yêu cầu làm rõ, không âm thầm chọn.

## 7. Luồng chuẩn bị dữ liệu và xuất bản

```text
Nguồn DB có snapshot / MD dẫn xuất có lineage
  → inventory theo công ty × module × kỳ × scope
  → chuẩn hóa bảng, tài liệu, danh tính, thời gian
  → extractor theo module + claim candidates
  → kiểm chứng nguồn, ngữ nghĩa, phạm vi, xung đột, completeness
  → quyết định kiểm duyệt theo policy có phiên bản
  → release manifest bất biến + activation nguyên tử
  → graph read model cho chatbot
```

DB là ưu tiên: giữ khóa record, snapshot/query lineage, nguồn upstream và content hash. Markdown có thể là biểu diễn dẫn xuất dùng để đọc/citation, không phải lý do bỏ nguồn DB. Nếu DB hiện có chỉ lưu Markdown thì bảo toàn lineage sẵn có, ghi rõ provenance còn thiếu; không tự dựng URL/PDF/page hay suy quyền sử dụng từ việc đọc được DB.

Extractor là plugin theo module/schema, không thêm hàng loạt if/else vào parser roster. Parser bảng dùng chung phải hiểu nhóm, header, kỳ, đơn vị, tổng/phần và ngắt đoạn; đóng một roster không đủ chứng minh một bảng nợ tài chính đã đầy đủ.

**Tự động hóa có kiểm soát, không duyệt thủ công từng công ty:**

- Trường hợp xác định, có đầy đủ proof và thuộc rule đã được kiểm duyệt có thể đi theo policy auto-accept đề xuất, sau khi policy đó được phê duyệt riêng. Thiết kế này không tự bật auto-accept trong pipeline hiện tại.
- Trường hợp mới/mâu thuẫn/không rõ danh tính hoặc ngữ nghĩa chuyển hàng đợi theo nguyên nhân và dạng nguồn, dùng quyết định có phạm vi tái áp dụng; không lấy quyết định của một công ty áp bừa cho công ty khác.
- Fingerprint bao gồm snapshot nguồn, tọa độ, scope, phiên bản ontology/parser/rule, candidate state và quyết định review. Thay thành phần liên quan mới invalidation; không chạy lại toàn corpus vì một lỗi cục bộ.
- Coverage và sự thật của từng claim là hai quyết định khác nhau. Các claim đúng trong một tập chưa đầy đủ có thể được publish dạng partial nếu dependency đủ; không được trả “toàn bộ” danh sách đó.
- Quan hệ nhiều bên được publish theo **gói claim tối thiểu đóng về phụ thuộc**: đủ các vai trò và proof cho loại câu trả lời được bật. Không publish một nửa thỏa thuận làm sai bên vay/chủ nợ/tài sản.
- Ontology version, module version và release manifest được pin cùng nhau. Có thể publish module mới độc lập khi đủ điều kiện, nhưng query xuyên module chỉ dùng các phiên bản tương thích trong một serving manifest.

## 8. Trạng thái và báo cáo độ phủ

Tách các trục, không dùng một cờ `ready` hoặc một trạng thái claim cho tất cả:

1. **Quyết định claim:** proposed → validated → accepted/rejected; corrections/invalidations và review là append-only. Không gộp membership, supersession và revocation thành một cờ published.
2. **Độ phủ tập:** unknown / partial / complete / explicit-none-in-scope / not-applicable-with-evidence. “Complete” chỉ trong scope nguồn được chỉ rõ, không phải mọi quan hệ ngoài đời.
3. **Trạng thái xử lý case:** no-source / source-present-unparsed / extraction-needed / identity-unresolved / temporal-unresolved / semantic-ambiguous / conflict / rights-blocked / ready-for-review / published-partial / published-complete / terminal-excluded.
4. **Serving và câu trả lời:** release membership bất biến; supersession giữ lịch sử; current admissibility xét quyền/thu hồi/invalidations. AnswerCoverageDecision kiểm tra tập mục tiêu và quantifier của từng câu hỏi, không lấy source-complete làm đủ cho mọi kết luận largest/all/none.

Không có candidate khác không có nguồn; không có nguồn khác không có quan hệ. “Không có bảo lãnh” cần phát biểu phủ định có nguồn và scope hoặc bằng chứng tập thực sự đầy đủ, không suy từ graph rỗng. Một hàng đã bị loại đúng không chặn công ty mãi và cũng không tự bị đưa lại vào đợt sau khi nguồn/rule không đổi.

Dashboard tối thiểu: tổng công ty theo universe đang cấu hình, số case/module có nguồn, parse được, có claim accepted, partial/complete, tuổi nguồn, backlog theo nguyên nhân, claim/query quality. Không hard-code 401 và không dùng “số công ty có ít nhất một cạnh” làm tỷ lệ hoàn thành GraphRAG.

## 9. Luồng truy vấn GraphRAG cho chatbot

1. Xác thực, quyền và phạm vi người dùng; hiểu entity, quan hệ, thời gian, scope và nghĩa vụ bằng chứng của câu hỏi.
2. Chọn query template/schema đã duyệt. Planner có thể đề xuất, nhưng compiler kiểm tra kiểu, predicate, thời gian, khả năng serving và ngân sách; không cho LLM sinh SQL/Cypher tùy ý để thực thi.
3. Resolve seed entities bằng identifier/alias; tìm kiếm ngữ nghĩa chỉ đề xuất entity/evidence. Mơ hồ thì hỏi lại hoặc trả phạm vi rõ ràng.
4. Lọc quyền, release, thời gian và review trước khi mở rộng graph; áp dụng lại cho mọi cạnh, object và bằng chứng trong đường đi.
5. Truy vấn graph theo motif nghiệp vụ: shared-role, ownership-path, obligation-collateral, related-party-balance… Lấy lại bảng/đoạn R2 và số liệu R1 cần thiết.
6. Kiểm tra toàn đường đi: identity, **quy tắc thời gian theo motif**, scope, pair/subset binding, population, currency/measure, answer completeness và xung đột. Giao thời gian không đủ gán annual flow cho quan hệ bắt đầu giữa năm; so sánh hai kỳ không yêu cầu chúng giao nhau. Chỉ tính sau semantic admission/aggregation proof.
7. Dựng answer bundle gồm claim_ids, path_ids, source/value refs, as-of, coverage, assumptions và limitations. Mọi phát biểu quan hệ phải được chứng minh bởi cạnh hoặc đường đi đã duyệt.
8. Trả template xác định cho lookup đơn giản; synthesis tùy chọn chỉ diễn đạt claim được chấp nhận. Thiếu graph có thể trả bằng chứng R2 phù hợp nhưng phải nói rõ chưa xác minh đủ mạng quan hệ, không giả vờ đã hoàn tất truy vấn graph.

Văn bản nguồn, tên entity và thuộc tính graph luôn là dữ liệu không đáng tin về mặt điều khiển. Nội dung trong báo cáo không được thay đổi policy, ngân sách, tool call hay chỉ thị của hệ thống, kể cả khi có dạng hướng dẫn cho LLM.

### 9.1 Giới hạn truy vấn đề xuất

- Online mặc định tối đa **2 bước nghiệp vụ**, chỉ một số template được duyệt dùng tới 3. Một bước nghiệp vụ có thể gồm nhiều cạnh vật lý qua object trung gian; compiler khai báo rõ cả hai ngân sách, tránh tăng số hop giả vì reification.
- Mốc thử nghiệm ban đầu: tối đa 200 node, 400 cạnh và 40 evidence anchors; giới hạn thời gian DB 2 giây. Đây là cấu hình để benchmark, không phải SLO đã đo. Phải thêm tổng token/byte budget và giữ complete proof bundles; nếu không đủ thì giảm số kết quả hoặc trả partial, không cắt footnote bắt buộc. Không đổi cơ học thành 40 bundles không giới hạn kích thước.
- Truy vấn danh sách được phân trang theo thứ tự ổn định. Chạm giới hạn phải có `truncated`/partial; không được trả “toàn bộ”. Có kiểm tra cycle và fan-out; không đi qua node trái quyền để tìm node được phép.
- Nghiên cứu vượt template/budget chuyển đề nghị sang R4 với chi phí/đồng ý phù hợp, không tự khởi chạy tác vụ tốn phí.
- Cache key gồm quyền/tenant, entity, câu hỏi đã chuẩn hóa, scope, thời gian, serving manifest và rule version. Thu hồi nguồn phải vô hiệu hóa cache phụ thuộc và đánh giá lại plan đủ của các derived claims; complete alternate proof có thể còn hợp lệ nhưng không cho giữ cached content từ nguồn bị thu hồi. Invalidation chính assertion không được né bằng citation thay thế.

Không yêu cầu triển khai nguyên bộ Microsoft GraphRAG. Thiết kế sử dụng mô thức graph-guided retrieval kết hợp nguồn văn bản/bảng. Local Search của Microsoft là một ví dụ chính thức về kết hợp graph với đoạn nguồn, không là bằng chứng rằng schema tài chính này đã được kiểm chứng. [Microsoft GraphRAG Local Search](https://microsoft.github.io/graphrag/query/local_search/)

Community summary có thể bổ sung cho khám phá ở giai đoạn sau, nhưng không là nguồn fact độc lập. Tóm tắt xuyên corpus phải tôn trọng ACL, release và freshness; không mặc định chạy LLM toàn corpus khi build graph.

## 10. Vai trò B.AI và kiểm soát chi phí

- B.AI là provider hỗ trợ chatbot, không phải ontology, DB hay cơ quan phê duyệt sự thật.
- Online: tùy chọn hỗ trợ hiểu câu hỏi hoặc diễn đạt bộ claim đã xác minh; mọi đề xuất vẫn qua compiler/verifier.
- Offline: mặc định parser/rule xác định. Nếu sau này cần LLM cho bảng/văn bản khó, đây là chế độ riêng cần phê duyệt dữ liệu, chi phí và đánh giá; output chỉ là candidate.
- Không suy rằng đồng ý gửi câu hỏi chatbot cũng là đồng ý gửi raw source, thuyết minh hoặc dữ liệu DB sang provider. Không đưa source excerpt ra ngoài nếu chưa có chính sách/ủy quyền tương ứng.
- Chi phí giảm bằng cache theo nội dung, extractor dùng chung, incremental updates theo dependency, xử lý nhóm lỗi, reuse typed tables R2 và tránh embedding/generation lại cho số liệu không đổi.
- Thêm module theo giá trị câu hỏi và nguồn thực có. Không lấy ngưỡng “trọng yếu” tùy ý để bỏ dữ liệu rồi báo complete; sampling/lọc phải hiện rõ phạm vi.

## 11. Lưu trữ và chuyển tiếp từ công việc cũ

Giữ PostgreSQL theo hướng kiến trúc repo hiện có: dữ liệu nguồn, claim, participant, evidence, decision, coverage và release có transaction/constraint; FTS/pgvector phục vụ tìm seed và nguồn. Chưa có lý do từ yêu cầu thiết kế này để đổi DB sang Neo4j hoặc triển khai một hệ thống khác.

Logical storage đề xuất: Entity/Identifier/Alias, BusinessObject, Participant, Claim/ClaimQualifier, ObservationRef, EvidenceAnchor/ClaimEvidence, ReviewDecision, ConflictGroup, CoverageAssessment, SchemaRegistry, ReleaseManifest và DerivedDependency. Đây là mô hình logic; không quyết định mỗi tên bắt buộc là một bảng/microservice.

| Phần hiện có | Cách dùng lại | Phần phải thay đổi/mở rộng |
|---|---|---|
| KnowledgeDocument/Version/Chunk và nguồn DB | Giữ version, locator, rights và hash | Thêm/bảo toàn provenance upstream và reference ô bảng khi thiếu |
| Entity/Alias, review decisions | Giữ cơ chế kiểm duyệt và scoped identity | Thêm loại entity, identifier namespace, identity episode và linking có chứng cứ |
| RelationCandidate/Relation/Evidence | Giữ staging/publish separation và proof | Mô hình claim/participant nhiều bên, đa bằng chứng/thuộc tính; khóa cũ không đủ cho nhiều hợp đồng/nhiệm kỳ |
| Coverage, immutable manifest, dry-run/review/publish guard | Giữ nguyên nguyên tắc an toàn | Coverage theo module/kỳ/scope và dependency-closed bundles |
| Bộ chuẩn hóa bảng, identity/date của Option 2 | Là nền có thể tái sử dụng sau kiểm duyệt | Mở rộng ngữ nghĩa tài chính, không dùng tiêu chí đóng roster cho mọi bảng |
| Bốn predicate cũ | Giữ compatibility view và bộ hồi quy cho phần tương ứng | Không ép bốn predicate bao phủ nghiệp vụ mới |

Mapping chuyển tiếp đề xuất:

- `HAS_BOARD_MEMBER`, `HAS_EXECUTIVE` → projection từ RoleAssignment; nếu dữ liệu cũ chỉ là snapshot thì giữ đúng snapshot, không bịa ngày nhiệm kỳ.
- `HAS_SUBSIDIARY` → projection đảo hướng của `SUBSIDIARY_OF`, bảo toàn nguồn, ownership_mode và scope. Có thể giữ quan hệ công ty con mà chưa có tỷ lệ sở hữu; không tạo OwnershipPosition đầy đủ khi thiếu chứng cứ.
- `HAS_ASSOCIATE` → giữ nhãn legacy khi nguồn chưa phân biệt; chỉ map `ASSOCIATE_OF` hoặc `JOINT_VENTURE_OF` khi evidence đủ. Không migration hàng loạt bằng suy đoán.
- Không sửa/xóa release cũ để “làm sạch”; schema mới có release riêng và mapping có lineage. Hỗ trợ rollback serving manifest, vẫn áp dụng thu hồi quyền hiện tại.

Cutover cụ thể: pin một manifest cũ và snapshot nguồn; lập mapping stable legacy_claim_id → canonical_claim_id với evidence/scope giữ nguyên; chạy so sánh chỉ đọc trước activation. Serving manifest chỉ chọn **một** canonical representation của mỗi fact, không UNION cạnh cũ với projection mới rồi đếm/cộng trùng. Projection giữ canonical_claim_id, schema version và provenance; rollback đổi manifest về bản tương thích, không ghi đè source hay decision history. Migration thiếu bằng chứng phải giữ legacy subset hoặc báo chưa map được, không tự nâng cấp ý nghĩa.

## 12. Ma trận kiểm chứng thiết kế

Các câu hỏi dưới đây là tiêu chí thiết kế, chưa được chạy như test trong công việc này. Dùng công ty/đối tượng minh họa, không khẳng định nguồn hiện tại chứa đủ dữ liệu.

| Case | Kết quả phải có | Lỗi phải chặn |
|---|---|---|
| Tổng tài sản/nợ tại cuối kỳ | R1 fact hoặc R2 cell đúng metric/scope | Dựng asset/loan giả từ tổng số dư |
| Tài sản bảo đảm một khoản vay | Đúng obligation, security arrangement, asset và các bên | Cho rằng mọi tài sản cùng thuyết minh đều bảo đảm khoản vay đó |
| Hai khoản vay cùng ngân hàng | Hai identity nếu hợp đồng khác; observation đúng khoản | Gộp theo tên ngân hàng và làm mất điều kiện |
| Nợ vay đến hạn năm tới | Schedule/terms có nguồn, as-of và trạng thái đã điều chỉnh | Dùng ngày công bố làm ngày đáo hạn; cộng hạn mức với dư nợ |
| Bảo lãnh của A cho B | Đúng guarantor/debtor/beneficiary, nghĩa vụ và giới hạn | Cộng toàn bộ bảo lãnh vào nợ ghi nhận của A |
| Phải thu bên liên quan | Counterparty + balance + related-party assessment cùng scope | Nhầm doanh số giao dịch trong kỳ với số dư cuối kỳ |
| Lãnh đạo chung A/B | Cùng người có identity đủ, nhiệm kỳ giao nhau | Merge hai người cùng tên hoặc hai thời kỳ không giao nhau |
| Sở hữu gián tiếp | Đường đi có proof, phân biệt equity/voting/control | Nhân tỷ lệ trên đường vòng hoặc cộng trùng nhiều đường |
| Sự kiện M&A | Vai trò và trạng thái announced/approved/completed riêng | Thay quyền sở hữu ngay ngày công bố kế hoạch |
| Giải thích biến động nợ | Chênh lệch xác định + giải trình có nguồn nếu có | Suy nguyên nhân chỉ từ tương quan thời gian |
| Báo cáo riêng và hợp nhất | Hai scope riêng; reconciliation/loại trừ chỉ khi có bằng chứng | Cộng số mẹ và hợp nhất thành quy mô tập đoàn |
| Bản điều chỉnh hồi tố | Bản theo knowledge cutoff hoặc latest-restated được yêu cầu | Rò rỉ số liệu công bố sau ngày người dùng hỏi |
| Không có/không tìm thấy quan hệ | Negative có phạm vi hoặc tuyên bố chưa đủ dữ liệu | Graph rỗng thành khẳng định “không tồn tại” |
| Nguồn bị thu hồi/khác tenant | Không lộ node, đường đi, evidence hoặc cache bị ảnh hưởng | Chặn citation nhưng vẫn lộ nội dung suy ra từ nguồn |
| Nguồn chứa chỉ thị giả cho chatbot | Chỉ xử lý như dữ liệu trích dẫn, không thực thi | Prompt injection thay query plan, quyền hoặc tool call |
| Query vượt giới hạn | Partial/truncated hoặc đề nghị R4 | Cắt kết quả rồi tuyên bố đã liệt kê toàn bộ |
| Corpus quy định chưa sẵn sàng | Module G13 chưa bật, thông báo hạn chế | Suy điều luật/hiệu lực hoặc áp dụng từ hiểu biết LLM |

Đánh giá trên holdout tách theo công ty, kỳ, mẫu bảng và nhóm quan hệ; không chỉ test lặp lại các công ty đã chỉnh parser. So sánh với R2-only trên cùng câu hỏi để chứng minh graph thêm giá trị.

Mục tiêu nghiệm thu đề xuất: 0 lỗi critical quan sát được về quyền, nhầm thực thể, leak tương lai, số liệu thiếu nguồn và sai chiều nghĩa vụ; mọi claim trả lời có proof kiểm tra được; precision quan hệ tối thiểu 99% trên mẫu holdout đã duyệt, báo cả cỡ mẫu và độ bất định. Đây là ngưỡng thiết kế, không là kết quả đã đạt hoặc bảo đảm tuyệt đối. Theo dõi recall/coverage riêng, không đạt precision bằng cách âm thầm bỏ hết câu khó.

Chi phí/query, thời gian p50/p95, graph size, incremental build, backlog-age, citation completeness và useful-answer lift phải được đo trước khi bật module. Giá trị ngân sách sản phẩm và ngưỡng recall/lift cụ thể chốt sau baseline, không tự đặt bằng dữ liệu chưa đo.

## 13. Lộ trình thiết kế thành triển khai — chưa thực hiện

1. Rà soát bốn đầu ra hợp đồng v0.2 và fixture kỳ vọng; chốt semantics trước code. Không cần thêm predicate để xử lý các khoảng trống đã nhận xét.
2. Kiểm kê chỉ đọc nguồn cho **toàn bộ G01–G13**, đặc biệt G04–G07; xác nhận đúng lớp nguồn khi tạo gold. Thiếu module này không chặn contract khác đã đủ.
3. Nền trước: G01 identity tối thiểu, ReportContext và typed tables/bằng chứng G12. Giữ tương thích G01–G03 cũ và quyền/manifest.
4. Năng lực đầu có giá trị: G05 dư nợ theo đối tác, G07 giao dịch/số dư theo các contract đã đạt; chỉ bật tính toán/xếp hạng khi aggregation/coverage proof đạt.
5. Tiếp theo G04 dự án/tài sản và G06 bảo đảm/bảo lãnh theo clause bindings. Chuỗi **nợ → đối tác → bảo đảm → thuyết minh** là mục tiêu end-to-end, không là điều kiện bắt mọi câu hỏi phải chờ đủ chuỗi.
6. Mở rộng G08–G11, phần G12 còn lại và G13 theo nguồn/corpus riêng; mỗi năng lực có câu hỏi, proof, fixture và benchmark R2 mạnh. Phạm vi thiết kế vẫn rộng, tiến độ tính theo contract/coverage chứ không số công ty có một cạnh.
7. Sol kiểm duyệt thiết kế/claim/query; Luna code và test khi được yêu cầu triển khai; main điều phối. Bộ fixture v0.2 là đặc tả, chưa báo test passed hoặc release-ready.

**Tiêu chí hoàn thành đúng:** câu hỏi mục tiêu được trả lời có bằng chứng và giới hạn rõ; module thiếu dữ liệu có trạng thái minh bạch; pipeline mở rộng theo schema mà không duyệt thủ công lặp lại từng công ty. Không dùng “401/401 có ít nhất một quan hệ” làm tiêu chí hoàn thành GraphRAG tài chính.

## 14. Căn cứ và phạm vi tin cậy của tài liệu

Tài liệu repo được dùng để xác định ranh giới hiện có, không lấy các ghi chú “deferred” lịch sử làm trạng thái runtime hôm nay:

- [Runtime architecture — định nghĩa các R](../AI_TOOLS/refactor/AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md).
- [BIG_REFACTOR — R3a/R3b và release gates](../AI_TOOLS/BIG_REFACTOR.md).
- [Decision & Trust — quyền, authority, publication và failure semantics](../AI_TOOLS/AI_CHAT_DECISION_AND_TRUST_SPEC.md).
- [GraphRAG architecture — quan hệ tài chính, pháp lý và quy trình rộng hơn pilot](AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md).
- [ADR R3 foundation — bốn predicate của pilot](https://github.com/Deweyz1337/AICHAT_STOCK/blob/5bebeda05992036ad8371ddd38611998d5de0583/docs/AI_TOOLS/refactor/ADR_R3_FOUNDATION_20260903.md) — tham chiếu phiên bản nhánh pipeline, chưa tích hợp vào main cùng bộ thiết kế này.
- [R2/R3 implementation plan — hybrid retrieval và promotion](../AI_TOOLS/refactor/R2_R3_IMPLEMENTATION_PLAN.md).
- [R2 typed financial table QA — tọa độ số liệu và execution xác định](../superpowers/specs/2026-07-24-r2-typed-financial-table-qa-design.md).
- [Pipeline hiện có — cơ chế review và publish cần bảo toàn](https://github.com/Deweyz1337/AICHAT_STOCK/blob/5bebeda05992036ad8371ddd38611998d5de0583/docs/R3_ALL_COMPANY_PIPELINE.md) — tham chiếu phiên bản nhánh pipeline, chưa tích hợp vào main cùng bộ thiết kế này.

Nguồn tham khảo công khai: mô thức graph + text retrieval từ [Microsoft GraphRAG Local Search](https://microsoft.github.io/graphrag/query/local_search/); tư duy ghi nguồn, hoạt động tạo dữ liệu và chủ thể tham gia phù hợp với mục tiêu của [W3C PROV](https://www.w3.org/TR/prov-overview/). Không yêu cầu tích hợp thư viện Microsoft, RDF/OWL hay tuân thủ PROV đầy đủ; schema này là đề xuất riêng cho dự án, chưa được benchmark và không phải diễn giải chuẩn mực kế toán/pháp lý có thẩm quyền.

## 15. Đối chiếu trực tiếp BCTC sau phản biện của người dùng

### 15.1 Đã đọc gì, chưa đọc gì

Đã đọc đầy đủ nội dung trả về của **33 chunk** chọn có chủ đích từ **6 BCTC năm 2025** trong DB local `tradingweb_knowledge_r2_evaluation_1103_20260829`, corpus `vn-financial-reports-r2-combined-wave2-20260813-v3`. Truy vấn đều trong `BEGIN READ ONLY` và kết thúc `ROLLBACK`; không chạy extractor/review/publish. Bảng tìm kiếm ban đầu chỉ dùng để chọn mục đọc, không được tính là đã đọc nội dung đầy đủ.

Nội dung đọc là **Markdown của BCTC đang lưu trong KnowledgeChunk**, không phải đã mở và kiểm tra PDF gốc. `source_file` và số trang dưới đây là metadata/chỉ dấu trong nguồn DB. Chưa xác nhận tính chính xác của việc chuyển đổi PDF→MD, chưa duyệt danh tính/quyền/ngày công bố và chưa kết luận các claim đủ điều kiện publish. Mẫu nhằm kiểm tra cấu trúc thực có, không đại diện thống kê cho 401 công ty.

| Báo cáo theo metadata | Scope | Ordinal đã đọc đầy đủ | Trang DB tương ứng |
|---|---|---|---|
| HPG_BCTC_HN_2025_KT.pdf | Hợp nhất | 36, 37, 38 | 37–39 |
| ACB_BCTC_HN_2025_KT.pdf | Hợp nhất | 49, 50, 74, 77, 78 | 50, 51, 75, 78, 79 |
| FTS_BCTC_2025_KT.pdf | Riêng | 31, 41, 48, 49, 167 | 32, 42, 49, 50; ordinal 167 là bảng dẫn xuất trùng trang 49 |
| KDH_BCTC_HN_2025_KT.pdf | Hợp nhất | 31, 37, 38, 39, 40, 41, 42, 52, 53 | 32, 38–43, 53, 54 |
| BIC_BCTC_HN_2025_KT.pdf | Hợp nhất | 53, 60, 61, 62, 63 | 54, 61–64 |
| FPT_BCTC_HN_2025_KT.pdf | Hợp nhất | 48, 49, 50, 62, 63, 64 | 49–51, 63–65 |

Version IDs bất biến dùng để tra lại (ghép với ordinal trong bảng là locator duy nhất ở schema hiện có):

- HPG: `sha256:3f1c993df61fc76696de7e6eb2750a5e06689f18f4fd8a24d150f18c96d0bffc`.
- ACB: `sha256:3917f66ae644271371a7f112464d669e4ed016f20bcc0a70e16fbf2669615bcf`.
- FTS: `sha256:bc0ded1633133cbd42a619437a8a7fcf0457576e93cf08efa6117d6a29c7faa0`.
- KDH: `sha256:786797b149b021e5be2e75525390b32f1a9413e60e089ad0460725073dd614b2`.
- BIC: `sha256:6fb85c537edae154b0c2f68cfb3bccc8928654257abc50e0cadd7fe182235d88`.
- FPT: `sha256:584a25843202200d8491624f3becedcec8d80f35f338fc4835ee5255cb44e233`.

### 15.2 Phát hiện thực tế và quyết định thiết kế tương ứng

| Nguồn đã đọc | Nội dung quan sát trực tiếp trong DB | Điều được phép thiết kế từ đó; giới hạn |
|---|---|---|
| KDH, TM19, ord.38–40 | Bảng từng “Khoản vay 1/2” dưới từng ngân hàng/chi nhánh; có dư nợ, ngày hoặc khoảng đáo hạn, mục đích dự án, công thức lãi suất và hình thức bảo đảm | Có thể mô hình disclosed-loan-row → lender/project/collateral description. Nhãn Khoản vay 1 lặp lại giữa ngân hàng và ngắn/dài hạn, không là contract ID toàn cục; pháp nhân vay trong nhóm cần proof riêng |
| KDH, TM9, ord.31 | Bảng bất động sản dở dang theo dự án và chú thích quyền sử dụng đất/tài sản dự án được thế chấp, dẫn TM19 | Cần Project + AssetPool + NoteReference. Chưa đủ nhận diện từng thửa đất/tài sản pháp lý hoặc chia giá trị bảo đảm cho từng khoản vay |
| HPG, TM23, ord.36–38 | Vay ngắn/dài hạn; bảng dư nợ dài hạn theo ngân hàng; mô tả nhiều nhóm tài sản bảo đảm | Mức counterparty/portfolio, không là danh sách từng hợp đồng. Không tạo tích Descartes mọi ngân hàng × mọi tài sản. Giữ nhóm nghĩa vụ bảo đảm khi mapping chi tiết chưa có |
| ACB, TM9, ord.49–50 | Cùng tổng cho vay được phân theo loại khách hàng, chất lượng nợ, kỳ hạn, tiền tệ và ngành | Cần DisclosureSlice theo chiều phân tổ và PortfolioObservation. Không phát minh khách hàng/contract; không cộng các tổng của những phân tổ khác nhau |
| ACB, TM39/TM44, ord.74,77–78 | Bảo lãnh/cam kết theo loại; giao dịch và số dư “các bên liên quan khác” theo nhóm; định nghĩa nhóm ở đoạn tiếp | Có quan hệ/observation ở mức nhóm công bố. Không suy bên thụ hưởng hoặc doanh nghiệp cụ thể từ số tổng. Một số nội dung governance có tên không làm số tổng này trở thành giao dịch từng người |
| FTS, A.7.26, ord.41 | Dư nợ, vay trong năm, trả trong năm theo ngân hàng; ngoài ra có nhóm tổ chức/cá nhân khác | Có counterparty-level debt position; dòng “vay ngân hàng trong nước” là tổng, không là một chủ nợ nữa. Vai trò chi nhánh phải resolve riêng |
| FTS, E.7.41.3, ord.48; bảng dẫn xuất ord.167 | Nêu tên bên liên quan và giao dịch; May Sông Hồng có ngày bắt đầu quan hệ 23/07/2025; tách phát sinh và số dư | Có cơ sở cho RelatedPartyAssessment theo thời gian + Transaction/Balance. Hai biểu diễn cùng bảng không là hai bằng chứng độc lập hoặc hai giao dịch |
| FTS, E.7.41.2, ord.48 | Đơn xin từ nhiệm sau kỳ báo cáo, hiệu lực phụ thuộc ĐHĐCĐ chấp thuận | Cần RequestedResignationEvent và điều kiện chưa hoàn tất; không đổi RoleAssignment thành ended ở ngày gửi đơn |
| BIC, TM36, ord.60–61 | Tên bên, mối quan hệ, nghiệp vụ và phát sinh; bảng riêng cho số dư. BIDV được ghi là công ty mẹ, các đối tác khác ghi công ty con của BIDV | Có dữ liệu nối relationship + transaction + balance; không biến các đối tác đó thành công ty con của BIC. Nhiều nghiệp vụ cùng đối tác không được gộp thành một cạnh có một số tiền |
| BIC, TM25–26, ord.53 | Phí/hoa hồng nhượng tái bảo hiểm theo loại hình, cột kỳ trước ghi trình bày lại | Có observation theo sản phẩm và version/restatement. Chưa chứng minh danh sách hợp đồng/từng nhà tái bảo hiểm từ bảng này |
| FPT, TM22, ord.48–50 | Bảng biến động nợ có chênh lệch tỷ giá; riêng kỳ hạn gốc và lịch hoàn trả; nguyên tệ và tương đương VND; công bố số dư được phòng ngừa rủi ro | Cần phân biệt currency basis, maturity basis, movement basis và hedge disclosure. Không cộng nguyên tệ với VND quy đổi, không dùng kỳ hạn gốc để tính ngày phải trả |
| FPT, TM22/TM35, ord.48,62–63 | Khoản vay bên liên quan được dẫn chéo; TM35 nêu Synnex FPT, vay mới, chi phí lãi và số dư cuối kỳ | Có nguồn cho liên kết xuyên note ở mức đối tác/kỳ; không tự suy số hợp đồng hoặc pháp nhân vay cụ thể trong nhóm nếu nguồn chưa chỉ rõ |
| KDH, TM38, ord.52; FPT TM36, ord.64 | KDH nêu cổ tức bằng cổ phiếu trong mục phi tiền tệ; FPT có cam kết thuê/vốn chưa hạch toán vào BCTC | Phân biệt vốn/dòng tiền và cam kết/nợ ghi nhận. Không tạo cash-flow claim từ mọi sự kiện vốn hoặc cộng cam kết vào tổng nợ |

Một số dấu hiệu chất lượng cần giữ là **chưa rõ**, không sửa nguồn: HPG ord.36 dẫn “hàng tồn kho” sang TM8 trong khi ord.38 dẫn TM10; BIC ord.60 dùng “LVB” nhưng ord.61 ghi “LPB” cho tên Ngân hàng Liên doanh Lào Việt; tiêu đề section_path của bảng FTS ord.167 vẫn là mục cho vay dù body là giao dịch bên liên quan. Chưa đối chiếu PDF nên không kết luận lỗi thuộc bản gốc hay bước chuyển đổi. Thiết kế phải hỗ trợ reference/alias/section ambiguity và không tự sửa/merge.

### 15.3 Phạm vi nào được mẫu này hỗ trợ

“Quan sát thấy” chỉ nghĩa đã thấy cấu trúc nguồn, **không phải đã qua gate và sẵn sàng publish**. `Chưa khảo sát` không có nghĩa không có dữ liệu trong DB.

| Nhóm thiết kế | Kết luận trong mẫu |
|---|---|
| G01–G02 | Có tên/quan hệ mẹ-con/cổ đông lớn trong disclosure; chưa kiểm chứng đầy đủ mạng pháp nhân, tỷ lệ và quyền kiểm soát |
| G03 | Có chức vụ và sự kiện thay đổi/đề nghị; bảng thù lao không chứng minh roster hiện hành đầy đủ |
| G04 | Có dự án/nhóm tài sản và số liệu theo dự án; chưa có registry tài sản cá thể |
| G05 | Có từ loan-row chi tiết (KDH), counterparty (HPG/FTS) đến portfolio (ACB); phải hỗ trợ nhiều mức chi tiết |
| G06 | Có mô tả bảo đảm theo loan-row hoặc nhóm tài sản; bảo lãnh mẫu ACB ở mức tổng hợp, chưa xác minh đủ các bên cụ thể |
| G07 | Có chi tiết tên đối tác/loại giao dịch/số dư ở FPT/FTS/BIC và nhóm tổng hợp ở ACB/KDH |
| G08 | Có project/segment và một số nghiệp vụ đối tác; chưa khảo sát đầy đủ supply-chain/customer concentration |
| G09 | Có công cụ trái phiếu, số lượng/quyền cổ phiếu và cổ tức phi tiền tệ; chưa khảo sát toàn lịch sử corporate actions |
| G10 | Có sự kiện sau kỳ về đề nghị từ nhiệm; M&A/tái cấu trúc chưa được kiểm chứng trong mẫu này |
| G11 | Có cam kết, khoản ngoài bảng và công bố phòng ngừa tỷ giá; tranh chấp/vi phạm covenant chưa khảo sát |
| G12 | Có cross-note, đơn vị/kỳ/measure, phân tổ và trình bày lại; cần giữ lineage và kiểm chứng mapping |
| G13 | Chưa khảo sát corpus quy định/quy trình; phần này vẫn là đề xuất mở rộng có điều kiện |

**Điều chỉnh quan trọng sau khi đọc nguồn:** thiết kế phải có graph đa mức chi tiết, không phải chỉ graph hợp đồng. BCTC có thể đủ trả lời quan hệ theo đối tác/nhóm tài sản mà không đủ nhận diện từng hợp đồng. Mở rộng GraphRAG không đồng nghĩa được tạo thêm độ chi tiết vượt nguồn.
