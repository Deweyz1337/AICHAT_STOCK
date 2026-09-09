# R3 — Registry ngữ nghĩa tối thiểu v0.2

Trạng thái: đặc tả thiết kế; chưa là schema/code đang chạy. Hoàn thiện theo nhận xét người dùng cung cấp ngày 2026-09-09. Giữ toàn bộ G01–G13 trong [thiết kế tổng thể](R3_FINANCIAL_RELATIONSHIP_GRAPH_DESIGN_20260909.md); registry này chốt các kiểu và phép nối cần cho lát cắt đầu tiên, không thu hẹp ontology đích.

## 1. Thẩm quyền và quy ước

- Các quy tắc MUST/MUST NOT dưới đây là yêu cầu cho triển khai tương lai. Chúng không tự sửa ADR/gate hiện hành, không bật năng lực hay chấp thuận publish.
- R1 giữ canonical facts/calculations; R2 giữ typed cells/tables, passages và phép tính có nguồn; R3 tham chiếu, không tạo nguồn số liệu chuẩn thứ hai.
- Một nghiệp vụ nhiều bên có một BusinessObject và các participant assertions có bằng chứng. Cạnh truy vấn là projection chỉ đọc, trỏ về cùng assertion/binding; không có vòng đời review riêng.
- Không có phép suy kiểu, role, đối xứng, bắc cầu hay mở rộng cặp ngầm định. Registry không khai báo nghĩa là chưa cho phép.
- `unknown`, `not_disclosed`, `not_applicable`, số 0 và tập rỗng là các trạng thái khác nhau. `null` không có nghĩa wildcard khi join.

## 2. Report context và đường vào graph

`ReportContext` bắt buộc xác định reporting entity, kỳ, separate/consolidated, phiên bản trình bày và nguồn. `ReportingScope` là tập/phạm vi được báo cáo: một pháp nhân ở báo cáo riêng hoặc phạm vi hợp nhất; không mặc định là chính công ty mẹ và không yêu cầu giả tạo một pháp nhân tập đoàn mới.

Đường vào chuẩn, mỗi bước có danh tính/thời gian thích hợp:

`Listing(ticker, market, validity) → SecurityInstrument → issuer LegalEntity → ReportContext → reported BusinessObject/Observation`.

Có thể dùng index trực tiếp ticker→context nhưng phải bảo toàn mapping trên. Universe thu thập/đánh giá không giới hạn counterparties: pháp nhân ngoài sàn, ngoài nước, chi nhánh và nhóm chưa định danh vẫn được lưu trong scope được phép. Không tự đồng nhất universe cấu hình với HOSE hoặc số 401.

## 3. Kiểu đối tượng đã chốt

| Type ID | Kiểu cha và identity | Observed subject | Vai trò đối tác cho phép | Đòi hợp đồng pháp lý? |
|---|---|---|---|---|
| `Agreement` / `Facility` | BusinessObject; mã/thông tin nhận diện hợp đồng được nguồn chứng minh | Hợp đồng/hạn mức | borrower, lender, facility_agent nếu nguồn chứng minh riêng | Có định danh thích hợp; không tạo từ một số tổng |
| `IdentifiedObligation` | BusinessObject; nghĩa vụ được nhận diện, có thể liên kết Agreement đã biết | Nghĩa vụ cụ thể | debtor, creditor/holder, servicer theo nguồn | Không bắt buộc mã hợp đồng nếu nghĩa vụ có identity khác đủ rõ |
| `DisclosedLoanRow` | BusinessObject; source version + logical table + ancestor row path + row occurrence; cross-version identity chưa mặc định | Hàng khoản vay được công bố | Một disclosed_lender Party hoặc DisclosedPartyGroup; legal roles chỉ qua assertion riêng có proof | Không |
| `DisclosedDebtPosition` | **Subtype của BalancePosition**, không phải Agreement/Facility/IdentifiedObligation; context + counterparty + debt category + aggregation basis | ReportingScope được khai báo | disclosed_creditor; legal debtor/creditor chưa tự có | Không |
| `BalancePosition` | BusinessObject; loại khoản mục + context + counterparty/group + dimensions | ReportingScope hoặc legal party đã xác minh | disclosed_debtor/disclosed_creditor/disclosed_counterparty theo chiều khoản mục | Không |
| `ObligationGroup` | BusinessObject đại diện tập được nguồn mô tả, không là một obligation cá thể | Tập nghĩa vụ trong scope | group_disclosed_lender/creditor/beneficiary chỉ nếu có proof cấp nhóm | Không |
| `DisclosureSlice` | Tham chiếu phân tổ của một population; không phải pháp nhân hoặc contract | Một phần danh mục theo dimensions | Không có legal role mặc định | Không |
| `RelatedPartyAssessment` | BusinessObject; report context + counterparty + basis + thời gian nguồn xác nhận | Quan hệ được báo cáo giữa scope/entity và counterparty | assessed_counterparty; reporting_party tách riêng | Không |
| `TransactionDisclosure` | BusinessObject; một giao dịch hoặc tập giao dịch; phải khai `population_definition` | Đối tượng giao dịch/tập được công bố | disclosed_transaction_counterparty và vai trò cụ thể khi đủ proof | Không |
| `SecurityArrangement` / `GuaranteeArrangement` | BusinessObject; agreement identity hoặc scoped disclosure identity, ghi rõ loại nào | Thỏa thuận hoặc mô tả bảo đảm/bảo lãnh | security_grantor, collateral_owner, secured_creditor, security_agent / guarantor, debtor, beneficiary, guarantee_agent | Không ép nguồn tổng hợp thành hợp đồng |
| `RoleAssignment` / `Event` | BusinessObject có identity theo role episode/event, không dùng debt granularity | Chức vụ/sự kiện | role_holder, at_organization / event participant theo loại | Không |

Disclosed roles nói **nguồn trình bày bên đó trong vai trò gì**, không tự chứng nhận trách nhiệm pháp lý. Bank branch giữ đúng tên/identity cấp chi nhánh; tổng hợp lên ngân hàng mẹ cần mapping riêng có proof, không thêm cả chi nhánh lẫn ngân hàng mẹ vào cùng tổng.

### 3.1 Các projection cho G05/G07

| Projection | Domain → range | Assertion chuẩn và điều kiện |
|---|---|---|
| `REPORTS_POSITION` | ReportContext → BalancePosition (gồm DisclosedDebtPosition) | Nguồn đặt vị thế vào đúng context; không là `OWED_BY` |
| `REPORTS_LOAN_ROW` | ReportContext → DisclosedLoanRow | Đúng logical table/header/scope |
| `HAS_DISCLOSED_CREDITOR` | DisclosedDebtPosition → Party/DisclosedPartyGroup | Participant(role=disclosed_creditor); 1 counterpart/group mỗi position; tổng nhiều bên dùng group riêng |
| `HAS_DISCLOSED_LENDER` | DisclosedLoanRow → Party/DisclosedPartyGroup | Một lender target theo source row: nhiều bên chung dùng DisclosedPartyGroup. Phân bổ amount từng member cần proof riêng, không copy toàn amount |
| `REPORTS_OBLIGATION_GROUP` | ReportContext → ObligationGroup | Disclosure mô tả một tập; members có thể chưa biết |
| `HAS_OBSERVATION` | BusinessObject/ReportingScope → FinancialObservationRef | Đúng measure, time, dimensions, source value ref; không tự là phép cộng |
| `HAS_RELATED_PARTY_ASSESSMENT` | ReportContext → RelatedPartyAssessment | Assessment có assessed_counterparty và basis có nguồn |
| `REPORTS_TRANSACTION` | ReportContext → TransactionDisclosure | Phân biệt giao dịch riêng và tổng phát sinh; không đổi tổng thành sự kiện cá thể |
| `HAS_DISCLOSED_COUNTERPARTY` | BalancePosition/TransactionDisclosure/RelatedPartyAssessment → Party/Group | Role phải phù hợp khoản mục; không gộp các roles chỉ vì cùng party |
| `BORROWER_UNDER` / `LENDER_UNDER` | Party → Agreement/Facility | Chỉ từ legal participant assertions của contract; **không áp dụng cho DisclosedDebtPosition** |
| `OWED_BY` / `PAYABLE_TO` | IdentifiedObligation/BalancePosition → Party | Chỉ khi có assertion legal debtor/creditor đã chứng minh; reporting scope hoặc disclosed role không đủ |

Ví dụ source chỉ có dư nợ với B ở báo cáo hợp nhất: tạo ReportContext → DisclosedDebtPosition → B bằng disclosed_creditor, kèm outstanding_balance observation. `legal_debtor=unknown`. Query theo đối tác đi được đường này, không tạo Agreement và không gán công ty mẹ là borrower. Câu trả lời ghi “BCTC hợp nhất của A công bố…”; không coi ReportingScope là collective debtor có trách nhiệm pháp lý.

### 3.2 Mức chi tiết là nhiều chiều, không là một thứ hạng

- `debt.disclosure_granularity`: identified-obligation / identified-contract / disclosed-loan-row / counterparty-aggregate / portfolio-aggregate. Chỉ áp dụng cho domain debt và quan sát liên quan.
- Domain governance dùng role_episode/dated_event/report_snapshot; transactions dùng transaction_item/period_aggregate; events dùng identified_event/scoped_event_disclosure. Không bắt G03/G09/G10 chọn enum nợ.
- Các trục bắt buộc được kiểm tra riêng: object identity, reporting scope, legal-party resolution, amount resolution, time precision, grouping/pair binding, source coverage. Biết contract ID không chứng minh số dư; biết số dư không chứng minh pháp nhân chịu nợ.
- Query contract khai báo tập tính chất cần có, không dùng so sánh kiểu `granularity >= contract`.

## 4. G06: bảo toàn cặp và tập con trong thỏa thuận

Thêm cấu trúc logic `CollateralBinding`, gắn **trong cùng arrangement**, không tách một thỏa thuận thành các thỏa thuận giả. Trường bắt buộc: binding_id, arrangement_id, clause/source locator, asset_set_ref, obligation_set_ref, binding_mode, **participant_role_bindings**, scope/time, proof bundle refs. Danh sách participants của arrangement không tự chứng minh cặp ghép hoặc role của một party đối với từng nghĩa vụ.

Mỗi participant_role_binding có role, party/group_ref, binding_id, assertion_group_id, target asset/obligation/subset refs, role_scope (entire_binding / explicit_subset / unresolved), validity và proof refs. Các nhóm assertion trong một điều khoản chỉ được kết hợp khi nguồn chứng minh chúng đi cùng nhau. Không lấy role membership cấp arrangement rồi áp cho mọi binding. Một kết luận có creditor/beneficiary/grantor/owner/guarantor phải có witness cho **toàn tuple gồm tài sản, nghĩa vụ và các role được phát biểu**, không chỉ witness tài sản–nghĩa vụ.

Ví dụ C1 chứng minh (P1,O1,security_grantor=G1,secured_creditor=K1); C2 chứng minh (P2,O2,G2,K2): cấm suy (P1,O1,G2,K2) dù mọi party đều có role thật trong arrangement. Nếu chỉ biết role ở cấp nhóm, chỉ trả cấp nhóm; không tự rải role tới các thành viên. Query chỉ hỏi P1 bảo đảm O1 có thể trả nếu cặp đủ proof dù creditor chưa resolve, nhưng query hỏi ai là creditor của cặp đó phải chờ role binding đủ.

GuaranteeArrangement dùng cùng contract binding cho tuple (nghĩa vụ/debtor, guarantor, beneficiary và conditions) theo từng điều khoản; không bắt có asset_set khi nghiệp vụ không có tài sản bảo đảm. Không trộn role của bảo lãnh với role của cấp bảo đảm.

| binding_mode | Nguồn | Kết luận được phép |
|---|---|---|
| `explicit_pair` | Chỉ rõ P1 bảo đảm O1 | Cặp P1–O1 đúng thời gian/scope; không nối sang O2 |
| `explicit_subsets` | Chỉ rõ một nhóm tài sản gắn với một tập con nghĩa vụ | Trả đúng quan hệ giữa hai tập; không tự bung thành mọi cặp cá thể |
| `collective_pool` | Toàn nhóm tài sản bảo đảm chung cho toàn nhóm nghĩa vụ | Quan hệ cấp nhóm; không phân bổ giá trị hoặc khẳng định mức bảo đảm từng cặp |
| `unresolved_pairing` | Có danh sách hai phía nhưng chưa có điều khoản ghép | Có thể mô tả danh sách trong thỏa thuận; không trả một cặp bảo đảm cụ thể |

Một query P→O phải có witness binding cho **chính cặp/tập** nó kết luận, không chỉ hai membership edges nối qua cùng S. Nếu nguồn P1→O1 và P2→O2: chỉ hai cặp đó; P1→O2 và P2→O1 bị chặn `PAIR_BINDING_UNPROVEN`. Parent arrangement không là wildcard bỏ qua clause_id.

Phân bổ amount/value có contract riêng: `allocation_status=explicit_amount|explicit_share|unallocated`, measure basis và source refs. Không chia đều, nhân toàn bộ dư nợ lên từng mục đích vay hoặc dùng số tiền asset pool như giá trị bảo đảm của từng khoản vay. Purpose-of-funding binding tách khỏi collateral binding.

## 5. Tập số liệu và quan hệ bao hàm

Mỗi observation dùng cho phép tính có population_ref/definition, partition_ref, component_role (total/component/of-which/residual), overlap_relation (disjoint/subset/overlap/unknown), completeness, metric/measure, thời gian, scope, currency/unit/scale, measurement basis và value_ref R1/R2.

`HAS_COMPONENT` là cấu trúc nguồn, không là permission cộng. Quan hệ tập cũng cần proof. Hai bảng marginal distributions độc lập không chứng minh giao ngành × chất lượng nợ. Non-negative bounds, phân bổ và mẫu số không được suy từ tên cột; công thức và điều kiện nằm trong [query contracts](R3_QUERY_CONTRACTS_20260909.md).

## 6. Một schema mở rộng không cần thêm schema nghiệp vụ cho từng công ty

Registry có version, domain/range, role restrictions, identity rules, required proof slots, query motifs và error codes. G01–G13 dùng cùng khung nhưng đăng ký tính chất theo domain. Company-specific source quirks chỉ là parser adapter có fixture; không thay đổi sự thật hoặc semantics riêng cho từng ticker.

Các kiểu/tham số chưa có trong registry không tự được phát sinh bởi LLM. Có thể đề xuất mở rộng schema sau khi tìm được câu hỏi và nguồn phù hợp; chưa đăng ký không đồng nghĩa dữ liệu đó không tồn tại.
