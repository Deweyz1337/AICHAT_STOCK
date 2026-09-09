# R3 — Đặc tả fixture và kết quả kỳ vọng v0.2

Trạng thái: **fixture thiết kế**, chưa tạo executable tests, chưa chạy benchmark và không báo PASS. Các số giả lập dưới đây không là số liệu công ty thật. Đây là đầu vào cho Luna triển khai test sau khi có yêu cầu code; Sol rà soát kỳ vọng ngữ nghĩa trước.

## 1. Lớp nguồn và mức gold

| Fixture class | Ý nghĩa | Được chứng minh |
|---|---|---|
| `synthetic_semantic` | Ví dụ tạo để cô lập rule | Hành vi semantics mong muốn, không chứng minh chất lượng extraction BCTC |
| `md_snapshot_grounded` | Snapshot nội dung DB đã đọc, có source version/ordinal/hash | Hành vi với đúng bản Markdown đó; chưa chứng minh trung thành PDF |
| `pdf_verified` | Cùng báo cáo/phiên bản, crop/page và bảng được kiểm tra độc lập | Mapping PDF→MD/typed cells và câu hỏi trong phạm vi đã kiểm |

Hiện chưa gắn nhãn pdf_verified cho các mẫu từ DB. Không đổi kỳ KDH quý II thành KDH năm chỉ vì nội dung giống. Bản nhận xét mới chỉ đánh giá tài liệu, không được dùng như xác nhận lại DB hoặc PDF.

Một fixture record tối thiểu: fixture_id/version/class, source snapshot refs/hash, raw evidence hoặc local immutable excerpt ref, source fidelity/review status, parsed context, input objects/claims/bundles, query/time/policy/release, expected typed decisions, allowed claims, forbidden claims, required reason codes, perturbations và expected deltas. Executable fixture sau này phải đóng gói nội dung bất biến, không chỉ trỏ DB live.

## 2. Registry/motif fixtures

### F01 — Aggregate không biến thành Agreement

- Class: synthetic_semantic. Nguồn giả: báo cáo hợp nhất nhóm A tại T, dư nợ với Bank B=300; không nêu hợp đồng/pháp nhân vay. Đơn vị, kỳ, scope có proof.
- Input chuẩn: ReportContext RC1 → DisclosedDebtPosition DP1 → disclosed_creditor B; observation outstanding=300; legal_debtor unknown; không có Agreement.
- Q01: được trả “BCTC hợp nhất của A công bố dư nợ với B là 300 tại T”. Không khẳng định pháp nhân mẹ hoặc một collective debtor tưởng tượng là bên vay.
- Q02 hỏi pháp nhân mẹ: insufficient_evidence / LEGAL_OBLIGOR_UNRESOLVED; có thể trả scope hợp nhất riêng và ghi rõ.
- Mutation: đổi hợp nhất→riêng có source proof tương ứng nhưng vẫn không tự nhận diện contract; bỏ unit header thì amount claim không đủ, tên B có thể vẫn được nêu nếu query cho phép.

### F02 — Cặp bảo đảm không tạo tích chéo

- Class: synthetic_semantic. Một arrangement S, clause C1 xác nhận P1→O1; clause C2 xác nhận P2→O2. Tất cả membership claims đều có proof.
- Q06 P1/O1 và P2/O2: pair admission valid với binding witness đúng clause.
- Q06 P1/O2 hoặc P2/O1: PAIR_BINDING_UNPROVEN, không tạo factual pair dù đường đi qua S tồn tại.
- Mutation A: nguồn đổi thành collective pool {P1,P2} bảo đảm {O1,O2} → trả cấp nhóm, không định giá/phân bổ từng cặp.
- Mutation B: mất clauses chỉ còn hai danh sách → unresolved_pairing; mô tả danh sách không là bằng chứng cặp.
- Mutation C: source explicit_subset {P1,P2}→{O1} → bảo toàn relation tập; không tự tách nếu semantics source không cho.
- Mutation D: C1=(P1,O1,grantor G1,secured creditor K1), C2=(P2,O2,G2,K2). Chỉ các tuple nguồn xác nhận được admission; cấm ghép P1/O1 với G2 hoặc K2. Nếu xóa riêng role binding K1 nhưng giữ pair proof, câu hỏi cặp P1/O1 còn trả được; câu hỏi creditor của O1 chưa đủ.
- Mutation E: một GuaranteeArrangement có clause (O1,debtor D1,guarantor G1,beneficiary K1) và clause (O2,D2,G2,K2). Cấm gán G1/K1 cho O2 hoặc lấy cả G1/G2 bảo lãnh mọi nghĩa vụ chỉ vì cùng arrangement.

### F03 — Phát sinh cả năm và quan hệ bắt đầu giữa năm

- Class: synthetic_semantic. Relation R có hiệu lực 23/07–31/12; transaction aggregate X=120 đo 01/01–31/12, cùng counterparty/scope. Proof của từng claim đều đúng.
- Q05 “giao dịch trong thời gian là bên liên quan”: FLOW_POPULATION_UNPROVEN. Không gán X cho sau 23/07, không chia theo ngày.
- Mutation A: footnote xác nhận X chỉ gồm giao dịch trong thời gian là bên liên quan → có thể trả X theo population này.
- Mutation B: exact transactions trước/sau ngày bắt đầu → lọc đúng ngày và cộng chỉ khi completeness/aggregation proof đủ; thiếu giao dịch có thể chỉ trả subtotal.
- Mutation C: query chỉ hỏi “báo cáo ghi tổng cả năm với đối tác là bao nhiêu?” → có thể trả X đúng phạm vi, không tự gọi là tổng sau 23/07.

### F04 — Temporal rule không dùng chung cho mọi motif

- Class: synthetic_semantic. Relationship chỉ được chứng minh tại T1; balance tại T2 khác T1 → Q04 không kéo dài snapshot.
- Role episode chắc chắn 01/01–31/03 và 01/02–30/04 → Q10 đồng thời trong 01/02–31/03. Nếu chỉ biết khoảng có thể xảy ra do thiếu precision, không coi toàn khoảng đó là thời gian giữ chức chắc chắn.
- Compare observations FY2024/FY2025 cùng scope/measure/basis → Q09 có thể comparable dù hai kỳ không giao. Đổi consolidated/separate hoặc restated basis → requires_bridge/not_comparable theo proof, không tự chênh lệch.

## 3. Proof, phép tính và câu trả lời

### F05 — AND trong bundle, OR giữa các plan đủ

- Class: synthetic_semantic. Amount=300 có B1=(cell A + header B + unit C), hoặc B2=(cell D + header E + unit F); cả hai độc lập đủ cho cùng assertion/context.
- Bỏ B: B1 invalid. Nếu B2 đầy đủ và được quyền thì có thể trả 300 bằng B2 sau revalidation; trace không chọn B1.
- Bỏ B và E: cả hai invalid → amount không được trả; không ghép A với F nếu không có mapping proof.
- Mutation: B2 có currency/context khác → PROOF_CONTEXT_MISMATCH, không cứu B1. B2 có amount khác → conflict/version handling, không “alternate” cho 300.

### F06 — Nguồn public không tẩy quyền số liệu private

- Class: synthetic_semantic. Public proof chỉ có tên B; private proof có số dư 300. User chỉ được đọc public.
- Được trả tên B nếu có quan hệ tương ứng đủ proof public; không trả số dư, ranking, số lượng hoặc lý do tiết lộ private record.
- Có bundle public khác đủ chứng minh **chính amount/context** → có thể trả theo public bundle, không vì citation public về tên.
- Thu hồi bundle đã dùng: invalidation cache và recompute. Alternate còn đủ không cho phép giữ nguyên cached private text.

### F07 — Thời điểm đủ bằng chứng của kết luận

- Class: synthetic_semantic. Claim dẫn xuất D cần fact A public 01/02 và fact B public 15/03, binding proof public 20/03.
- public_knowledge_as_of K=01/03 hoặc 16/03: chưa đủ D. K=20/03 sau thời điểm đủ chính xác: có thể nếu các gates khác đạt.
- Không dùng min=01/02. Nếu một required publication unknown: plan đó chưa đủ; không lấy ngày ingest thay.
- Mutation: alternate **complete** plan P2 chứng minh chính D public 25/02, tương thích và được phép → K=01/03 có thể dùng P2. Không tự trộn nguồn của P1/P2 để kéo mốc sớm.

### F08 — Số học đúng, tổng sai

- Class: synthetic_semantic. Short=300 gồm current portion=80; LongBeforeCurrent=600; proof xác nhận 80 là toàn phần giao, cùng basis/population/currency/time.
- Q03: aggregation admitted, formula 300+600−80, expected result 820.
- 300+600=900: arithmetic correct nhưng semantic admission invalid; không render 900 như total.
- Mutation: mất proof 80 là phần giao → POPULATION_OVERLAP_UNKNOWN; không đoán vẫn trừ 80. Đổi currency/measure/scope của một input → không tính nếu chưa có bridge/conversion hợp lệ.

### F09 — Hai phân tổ không tạo được giao hai chiều

- Class: synthetic_semantic. Một bảng phân portfolio theo ngành; một bảng phân cùng portfolio theo nhóm nợ. Không có dữ liệu chéo.
- Hỏi “nợ xấu ngành bất động sản” → insufficient_evidence; không nhân tỷ trọng, không join dựa trên cùng tổng.
- Hỏi từng cơ cấu riêng → được trả đúng từng partition. Mutation thêm joint table đủ → chỉ phần được joint table chứng minh mới được trả.

### F10 — Source complete nhưng chưa có global largest

- Class: synthetic_semantic. Bảng nguồn đầy đủ: B=300, C=200, Other=500. Other là nhóm không nhận diện hết members.
- Q07 all-counterparties: answered_scoped named-only; câu được phép nêu B lớn nhất trong các tên riêng và chưa đủ xác định toàn bộ. Cấm “B là chủ nợ lớn nhất”.
- Mutation: Other=150, nguồn chứng minh các member values không âm, cùng basis, all-population coverage và không còn unresolved ngoài Other → upper bound proof có thể cho phép B lớn nhất. Mất non-negative/coverage proof → quay về scoped.
- Mutation: thêm named D=400 dưới Other và không chứng minh residual decomposition → không cộng D thêm vào total đã gồm Other; cần kiểm tập trước khi tính.

### F11 — Có, không có, tất cả, duy nhất

- Class: synthetic_semantic. Một relation đủ proof, collection partial.
- exists: có; list-found: partial; all/unique: chưa đủ. Query không có cạnh → unknown, không false.
- Mutation: explicit negative đúng nguồn/kỳ/scope và không có conflict → được nói “nguồn xác nhận không có … trong phạm vi …”. Đổi kỳ hoặc thu hồi nguồn negative → không giữ kết luận.

## 4. Release, cache và replay

### F12 — Superseded không phải revoked

- Class: synthetic_semantic. M1 chứa C1; M2 chứa C2 thay C1. Cả hai cùng lineage với version riêng; C1 không invalidated.
- Pin/rollback M1: C1 được phục vụ nếu current policy cho phép; không loại vì global superseded flag. Ghi rõ snapshot/release, không nhận là latest.
- Revoke required source của C1: rollback M1 không làm nguồn trở lại. Rebuild bằng alternate proof chỉ khi đủ và thuộc policy/release compatibility.
- Invalidate chính assertion C1 là sai: alternate citation không cứu factual C1. Nếu cần trình bày lịch sử, đó là attributed-history contract riêng, không là fact hiện hành.
- Mutation: graph/answer cache còn M1 trước revocation → phải invalidated, không lộ nội dung sau revocation.

### F13 — Budget không cắt footnote bắt buộc

- Class: synthetic_semantic. Claim A cần 4 anchors, claim B cần 3; budget còn đủ một complete bundle nhưng không đủ cả hai.
- Chọn một claim đủ và báo partial theo contract, hoặc insufficient nếu câu hỏi cần cả hai. Cấm lấy hai cells rồi bỏ unit/footnote để đủ count.
- Metadata/trace public không leak nội dung bundle bị loại vì quyền; budget và access là lý do khác nhau nội bộ.

### F14 — Universe và trùng biểu diễn

- Class: synthetic_semantic. Issuer nằm trong universe; creditor B là tổ chức nước ngoài/ngoài universe, đủ identity/rights/proof.
- Q01 vẫn thấy B; không filter B bằng danh sách ticker nguồn. Branch và bank mother có mapping không được tính hai lần cùng balance.
- Bảng page-source và typed-table cùng source occurrence: hai representation refs → một observation/assertion. Legacy edge và new projection cùng canonical fact cũng chỉ tính một lần.
- Mutation: một loan-row có lender group {B,C}, amount 300 không phân bổ. Tạo một DisclosedPartyGroup và observation 300; không tạo hai balances B=300,C=300 hoặc tổng 600. Bổ sung allocation proof B=100,C=200 thì mới được trả phân bổ, vẫn không cộng cả tổng nhóm với các thành phần.

## 5. Fixtures bám mẫu MD đã đọc — chưa là PDF gold

Nguồn, full version IDs và các ordinal đã được đọc ở [mục 15 thiết kế tổng thể](R3_FINANCIAL_RELATIONSHIP_GRAPH_DESIGN_20260909.md#15-đối-chiếu-trực-tiếp-bctc-sau-phản-biện-của-người-dùng). Chưa fetch lại DB trong lượt thiết kế hợp đồng này. Khi triển khai fixture cần pin nội dung và hash đã ghi, không dùng source mutable.

| ID | Source fixture specification | Expected semantics và điều không được suy |
|---|---|---|
| M01 | HPG FY2025 hợp nhất, ord.36–38, TM23 | Giữ current-portion overlap, lender-level aggregate và collateral pool. Không lập cặp từng ngân hàng × từng tài sản; cross-note bất nhất không được tự sửa |
| M02 | ACB FY2025 hợp nhất, ord.49–50, TM9 | Tách partition customer/quality/maturity/currency/industry; giữ dòng margin riêng như nguồn. Không tự dựng joint distribution hoặc chọn mẫu số tỷ lệ theo tổng gần tên |
| M03 | KDH FY2025 hợp nhất, ord.38–40, TM19 | Loan-row key gồm group header/ngân hàng/source context; purpose-of-funding không là collateral; khoảng đáo hạn không là schedule exact. Không phân bổ toàn khoản vay cho từng dự án |
| M04 | FPT FY2025 hợp nhất, ord.48–50,62–63, TM22/35 | Nối counterparty/note có nguồn, giữ riêng new borrowing, outstanding và interest. Original tenor khác remaining repayment; original currency khác VND equivalent |
| M05 | FTS FY2025 riêng, ord.48 và derived ord.167 | Cùng bảng không nhân đôi evidence/fact. Related-party start 23/07 không đủ tự gán annual flow cho subperiod; population semantics cần kiểm chứng thêm trước gold |
| M06 | BIC FY2025 hợp nhất, ord.60–61, TM36 | Parent của BIC và các bên là subsidiaries của BIDV phải đúng subject; flow/balance tách riêng. Alias LVB/LPB bất nhất giữ unresolved cho cross-entity merge |

Các M-fixture không dùng placeholder publication/rights để tự cho graph eligible. Có thể cô lập parser/semantics trong harness với metadata giả lập **được gắn nhãn**, nhưng không gọi đó là acceptance nguồn thật hay publication-readiness. Promotion sang pdf_verified phải kiểm đúng report/version, page mapping, header, footnote và nội dung relevant; không yêu cầu ingest lại toàn bộ PDF để hoàn thiện mọi fixture.

## 6. Tiêu chí bàn giao cho triển khai/test tương lai

- Mỗi fixture có expected normalized objects, allowed/forbidden claims, question decision và trace reasons như trên; executable assertions phải kiểm cả negative cases, không chỉ snapshot text.
- Chuẩn hóa dates/currency/IDs không làm thay đổi expected semantics. Mỗi mutation phải có expected affected outputs và unaffected outputs.
- Holdout tách công ty/kỳ/dạng bảng/nhóm quan hệ; các mẫu dùng để thiết kế rule không được tính lại như holdout độc lập.
- So sánh R2 mạnh (typed tables, deterministic calculations, source refs) với thêm identity, thêm relations, thêm bounded motifs; giữ model/input/quality budget tương đương và báo cả chi phí xây dựng/cập nhật.
- Đo riêng extraction binding, join validity, aggregation validity, answer qualification/completeness, useful-answer rate, abstention reasons, quyền/cutoff correctness, latency/cost. Precision cạnh không là đủ.
- Các fixture này đã được đặc tả, **chưa chạy**; số lượng fixture không là số test passed.
