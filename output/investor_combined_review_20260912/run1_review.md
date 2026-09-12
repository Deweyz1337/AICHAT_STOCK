# Rà soát độc lập 98 câu đợt 1

Ngày rà soát: 12/09/2026. Dữ liệu gốc: [baseline 98 câu](../investor_diagnostics_20260912_full/answers.md). Nhận xét từng câu, nguyên văn câu hỏi/câu trả lời, trạng thái và cấp độ chứng minh được lưu trong [run1_review.json](run1_review.json). Script [build_run1_review.py](build_run1_review.py) chỉ đóng gói các nhận xét đã viết, không gọi lại hệ thống và không sửa baseline.

## Phạm vi và cách đọc kết quả

Đã đọc đủ `question` và `answer.text` của **98/98 Q*.json**, kèm claims, evidence và routing ở các câu có câu trả lời hoặc tín hiệu cần kiểm tra. Việc rà soát này kiểm tra câu trả lời có đáp ứng yêu cầu và bằng chứng đính kèm có đúng loại thông tin hay không. **Chưa đối chiếu toàn bộ PDF gốc; không chấm đúng/sai tài chính cho toàn bộ bộ câu hỏi.**

| Trạng thái hệ thống | Số ca | Kết quả đọc trực tiếp |
|---|---:|---|
| `full` | 8 | Cả 8 có yêu cầu bị bỏ sót hoặc trả khác loại thông tin; 7 không có `coverage_qualified_routes`. |
| `partial` | 10 | 9 chưa làm phép phân tích được hỏi; Q076 có bảng đúng chủ đề và chứa dòng lợi nhuận công ty liên kết hữu ích. |
| `clarify` | 20 | Cả 20 dùng cùng thông báo nhiều giá trị và yêu cầu bổ sung khoản mục/cột/kỳ; không nêu các lựa chọn thực sự đang xung đột. |
| `out_of_scope` | 22 | 19 câu discovery/ranking bị yêu cầu một ticker; 2 câu phân tích tài chính bị trả mẫu khái niệm chưa hỗ trợ; Q092 thật sự thiếu tên dự án nhưng lại bị hỏi ticker. |
| `insufficient` | 28 | Không đủ bằng chứng để tách thiếu công bố, thiếu corpus, retrieval sai hoặc tác vụ chưa hỗ trợ. |
| `review_required` | 10 | Tất cả liên quan dấu gạch mơ hồ; snapshot không chứa candidate evidence tài chính bị chặn để reviewer xử lý. |

Phân loại review có **60 ca quan sát ngữ nghĩa trực tiếp** và **38 ca cần source audit trước khi kết luận nguyên nhân từ chối/chặn**. Con số 60 không phải số câu sai tài chính: trong đó có Q076 trả evidence hữu ích, Q092 cần làm rõ hợp lý, và các ca chỉ quan sát được chất lượng câu hỏi làm rõ.

Semantic planner ghi `request_error` ở **98/98**. Đây là một điều kiện môi trường chung chi phối toàn lượt bằng fallback, không phải 98 bằng chứng độc lập rằng planner khi khỏe không hiểu câu hỏi.

## 1. Tám câu `full` không đạt đúng và đủ yêu cầu

| Ca | Yêu cầu | Evidence/câu trả lời thực tế | Kết luận có thể chứng minh |
|---|---|---|---|
| [Q001](../investor_diagnostics_20260912_full/Q001.json) | Tiền gửi nhà đầu tư tại SSI | Dòng `Tiền`, bảng `TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN`, cột số đầu năm, kỳ 01/01/2026 | Chưa chứng minh tiền thuộc nhà đầu tư; cũng chưa chứng minh đây là số mới nhất. |
| [Q002](../investor_diagnostics_20260912_full/Q002.json) | Khối lượng giao dịch khách hàng SSI năm 2025 | Dòng `Khác` thuộc `TÀI SẢN NGẮN HẠN KHÁC`, giá trị VND cuối năm | Sai bảng/chỉ tiêu; số dư tài sản không đáp ứng khối lượng giao dịch. |
| [Q005](../investor_diagnostics_20260912_full/Q005.json) | Cổ phiếu VIX nắm giữ, giá trị holdings, lời/lỗ Q1/2026 | Dòng `Cổ phiếu`, cột `Giá trị khối lượng giao dịch thực hiện trong kỳ`, bảng `GIÁ TRỊ, KHỐI LƯỢNG GIAO DỊCH THỰC HIỆN TRONG KỲ` | **Evidence là giá trị giao dịch, chưa phải tổng giá trị nắm giữ.** Thiếu danh sách chứng khoán và lời/lỗ. Đây là điểm cần sửa cách diễn đạt trong findings cũ. |
| [Q009](../investor_diagnostics_20260912_full/Q009.json) | Các doanh nghiệp BĐS vay MBB | Số dư cho vay chiết khấu công cụ chuyển nhượng/giấy tờ có giá | Không có tên bên vay hoặc bộ lọc ngành BĐS. |
| [Q019](../investor_diagnostics_20260912_full/Q019.json) | Đối tác làm tăng phải thu VHM và chất lượng khoản thu | Tổng `trade_receivables` FY2025 | Thiếu đối tác, mức tăng, quá hạn, bảo đảm, gia hạn, dự phòng; validator vẫn `passed=true`, `lookup`, `completeness_required=false`. Đơn vị gốc cần audit riêng. |
| [Q083](../investor_diagnostics_20260912_full/Q083.json) | Thành phần làm tồn kho HPG tăng | Dở dang và thành phẩm tại 31/03/2026 | Thiếu nguyên vật liệu, kỳ gốc và delta; số dư không chứng minh đóng góp tăng. |
| [Q086](../investor_diagnostics_20260912_full/Q086.json) | Lợi thế thương mại MSN hiện tại và từng thương vụ | `Giá trị còn lại / Số dư đầu kỳ`, kỳ 01/01/2026, từ bảng đến 31/03/2026 | Chọn số đầu kỳ; không có breakdown thương vụ. |
| [Q098](../investor_diagnostics_20260912_full/Q098.json) | Tất cả đối tác VIC có ít nhất hai loại quan hệ | Tổng phải thu chuyển nhượng BĐS, cột số đầu kỳ, `period=""` | Không đối tác, không phép giao quan hệ, không chứng minh tính đầy đủ; kỳ trống nhưng claim vẫn `verified`. |

Cơ chế đáng nghi nhất là **xác minh ô số được coi gần như xác minh câu trả lời**. Citation có thể đúng đường dẫn tới một ô nhưng ô đó vẫn khác câu hỏi về đối tượng, chỉ tiêu, chiều quan hệ, dạng kết quả hoặc kỳ. `verified` và `full` cần là hai điều kiện tách biệt: thứ nhất là tính hợp lệ của chứng cứ; thứ hai phải chứng minh mọi nghĩa vụ của câu hỏi đã được đáp ứng.

## 2. Các ca `partial` cho thấy khoảng trống của kiểm tra ngữ nghĩa

| Ca | Đã có gì | Chưa làm gì | Kiểm tra ngữ nghĩa ghi gì |
|---|---|---|---|
| Q013 | Tổng vay ngắn hạn NVL FY2024, ghi rõ kỳ cũ | Ngân hàng NVL vay nhiều nhất | `passed=false`, thiếu facet; hạ partial hữu ích. |
| Q017 | Trích bảng giao dịch bên liên quan VIC 2025 | Đối tác đồng thời nợ và nhận cho vay/tạm ứng/bảo lãnh | `passed=true`, `lookup`, chỉ `ownership_shareholders`. |
| Q022 | Danh sách công ty liên kết MSN Q1/2026 | Công ty con/liên kết đóng góp kết quả lớn nhất và bao nhiêu | `passed=true`, `lookup`, chỉ `associates`. |
| Q024 | Bảng thù lao quản trị BID năm nay/năm trước | Tính mức thay đổi, tìm giao dịch đáng chú ý | `passed=false`, `operation_incomplete`, `period_comparison`. |
| Q063 | Bảng giao dịch bên liên quan MSN gồm vay/cho vay/thu lãi | Xếp hạng số dư phải thu theo đối tác | `passed=false`, `operation_incomplete`, `ranking`. |
| Q066 | Bảng phải thu bên liên quan VIC | Giao tập khách hàng/nhà cung cấp/bên vay/bên liên quan | `passed=true`, `lookup`, chỉ `related_parties`. |
| Q067 | Cùng bảng thù lao BID như Q024 | Tính tăng trưởng và lọc **trên 50%** | `passed=true`, `lookup`; ngưỡng và phép so sánh bị mất. |
| Q076 | Bảng lợi nhuận công ty liên kết MSN 2025 đúng chủ đề | Tổng hợp trực tiếp bằng lời/số; xác minh PDF vẫn chưa làm | `passed=true`, `lookup`; đây là counterexample hữu ích. |
| Q093 | Một bảng VIC năm 2025 | Nối nguồn VIC/VHM/VRE theo cùng đối tác | `passed=true`, `lookup`; không kiểm đủ issuer. |
| Q096 | Bảng **tiền gửi** có kỳ hạn bên liên quan TCB | Chuỗi TCB → khách hàng **vay** → ngành → tài sản bảo đảm → bên liên quan | `passed=true`, `lookup`; khác chiều quan hệ và khác nghiệp vụ. |

Trong 10 ca partial, validator thất bại 3 và vượt qua 7. **Sáu trong bảy ca vượt qua vẫn thiếu nghĩa vụ phân tích rõ ràng**; Q076 là trường hợp còn lại có evidence trực tiếp hữu ích. Cần giữ `partial_structured_block` như một guard, đồng thời sửa compiler nghĩa vụ để không phụ thuộc vào việc bảng tình cờ bị đánh giá chưa hoàn chỉnh.

Cặp Q024/Q067 là regression tốt: cùng doanh nghiệp, kỳ và cùng output bảng, nhưng cách diễn đạt `thay đổi lớn` được nhận thành `period_comparison`, còn `tăng trên 50%` thành `lookup`. Bổ sung vài từ khóa không đủ: kế hoạch cần mang phép tính, điều kiện lọc và toán hạng thành cấu trúc có thể kiểm thử.

## 3. Mô hình thực thể chưa bao quát universe, chiều quan hệ và dạng tập hợp

19 câu hỏi discovery/ranking bị xử lý như thiếu ticker: **Q011, Q025, Q029, Q034, Q038, Q040, Q042, Q045, Q048, Q049, Q050, Q061, Q074, Q079, Q081, Q085, Q090, Q091, Q094**.

Ngoài 19 ca này, nhiều yêu cầu toàn ngành khác đi tới `insufficient`: Q004/Q023/Q028/Q033/Q060/Q062/Q064/Q068/Q071/Q078/Q082/Q087/Q089. Điều này chỉ ra cần đánh giá intent/universe trước khi chọn route; **không phải mọi câu có chữ “nào” đều là cùng một lỗi ticker**. Các ca insufficient vẫn phải audit nguồn riêng.

Ba dạng cần biểu diễn khác nhau:

1. **Tra cứu một issuer:** tiền/tồn kho/lợi nhuận của một doanh nghiệp trong một kỳ.
2. **Khám phá toàn tập:** ngân hàng/CTCK/doanh nghiệp HOSE có chỉ tiêu đứng đầu, thấp nhất hoặc thỏa điều kiện.
3. **Quan hệ ngược/nhiều bước:** ai giữ VIC/VPB/TCB; các đối tác chung của VIC/VHM/VRE; chuỗi borrower-project-collateral-lender.

Q003/Q031 cho thấy ticker được hỏi có thể là tài sản/đối tượng đầu tư, không phải issuer của báo cáo cần tìm. Q005 cho thấy “giá trị giao dịch trong kỳ” và “giá trị nắm giữ cuối kỳ” không thể dùng thay nhau. Q096 cho thấy “tiền gửi tại ngân hàng” và “ngân hàng cho vay” phải có hướng cạnh và loại nghiệp vụ riêng.

**Q092 là ngoại lệ cần giữ:** người dùng chưa nêu tên “một dự án cụ thể”. Làm rõ là hợp lý, nhưng cần hỏi tên dự án/chủ đầu tư thay cho ticker, đồng thời dùng trạng thái `clarify` đúng nghĩa. Không tính ca này như một yêu cầu ranking đã đủ thông tin.

## 4. Clarification đang chuyển vấn đề nội bộ sang người dùng

Cả 20 `clarify` dùng nguyên văn:

> Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

Các ca: Q006, Q007, Q015, Q020, Q027, Q032, Q035, Q037, Q041, Q044, Q046, Q051, Q052, Q054, Q059, Q065, Q069, Q070, Q073, Q088.

Đây là quan sát chắc chắn về UX và lớp thực thi, chưa chứng minh mọi câu làm rõ đều sai. Q035 chưa nêu kỳ; Q051 cần ngày neo; Q073 cần quy ước cốt lõi/bất thường. Nhưng Q032 đã nêu hai kỳ 2025 và Q1/2026, Q073 đã nêu 2025, nên thông báo yêu cầu “kỳ” chung không hướng dẫn người dùng giải quyết điểm mơ hồ thật.

Nhiều câu yêu cầu danh sách/tổng hợp, vì vậy gặp nhiều ô số là điều bình thường. Cần phân biệt **nhiều thành viên của kết quả** với **nhiều ô cạnh tranh cho cùng một tọa độ**. Chỉ loại thứ hai mới cần làm rõ, với lựa chọn cụ thể và lý do rõ ràng. Nhãn `multiple_material_coordinates` tự nó chưa chỉ ra người dùng nhập thiếu gì.

## 5. Coverage, parser và trace cần audit riêng

- 28 insufficient không chứng minh không có dữ liệu trên thị trường, thậm chí chưa chứng minh không có trong kho. Phải tách dữ liệu chưa được công bố, chưa ingest/publish, không truy xuất được, không parse được, không qua guard và tác vụ chưa được hỗ trợ.
- Q014/Q055/Q056/Q057/Q058/Q095 gắn R2 `exact`/qualified nhưng cuối cùng `qualitative_no_evidence`. `exact` có thể chỉ nói route có chủ đề tương ứng, chưa bảo đảm đủ chứng cứ cho nghĩa vụ. Tên trường và cách dùng cần làm rõ, không dùng nó làm bằng chứng task coverage.
- R3 xuất hiện như candidate `graph_relation_unavailable` nhưng **không có ca nào attempt R3**. Chưa đủ căn cứ nói graph engine chạy sai hoặc graph không có dữ liệu; cần kiểm nguồn, cấu hình và coverage route sau khi planner khỏe.
- 10 review_required đều bị `dash_is_ambiguous_zero_or_missing`. Guard không tự đổi dấu gạch thành 0 là hành vi nên giữ. Cần lưu rejected cell, raw text, bảng, heading đơn vị, kỳ và lý do để audit; snapshot hiện chỉ đưa thông báo chung (Q018/Q080 có thêm evidence giáo dục, không phải ô tài chính bị chặn).
- Q019 cần kiểm chứng đơn vị bảng gốc; Q086/Q001 cần policy chọn latest và closing; Q098 không được công bố claim kỳ trống như đã đủ điều kiện. Không suy luận sai hệ số tiền chỉ từ số quá nhỏ/lớn.
- Dạng output bảng trích nguyên khối (đôi khi không đủ header), `[claim:hash]`, chữ `R1 local`, `publish`, `document/chunk/cell` làm việc đọc câu trả lời khó hơn. Nên giữ trace kỹ thuật trong panel bằng chứng và đưa tên báo cáo, kỳ, phạm vi, trang cùng câu trả lời chính có thể đọc được.

## 6. Hướng sửa ưu tiên từ bằng chứng đợt 1

Các mục dưới đây là hướng thiết kế suy ra từ output; kiểm tra vị trí code và nguyên nhân gốc cần làm riêng.

1. **Chặn false-full trước:** mọi answer phải đối chiếu hợp đồng yêu cầu gồm subject/issuer, metric, vai trò thực thể, scope, kỳ, đơn vị, operation, danh sách nghĩa vụ và độ đầy đủ. Claim đã trích đúng ô vẫn phải bị loại hoặc hạ trạng thái nếu khác câu hỏi. Tái kiểm Q001/Q002/Q005/Q009/Q019/Q083/Q086/Q098.
2. **Khôi phục planner, tách bài đo fallback:** 98 request_error là một incident chung cần health check và trace phân loại, sau đó chạy lại cùng catalog với provider khỏe. Không coi tăng full sau đổi provider là đủ nếu contract vẫn không kiểm đúng.
3. **Dùng IR có toán tử, không chỉ intent và keyword:** `lookup`, `list`, `count`, `rank`, `filter`, `sum`, `period_delta`, `ratio`, `join/intersection`, `reconcile`, kèm operands đã định kiểu. Chuỗi Q024/Q067 và Q066/Q093/Q096 nên là regression bắt buộc.
4. **Universe và entity role là dữ liệu chính thức:** nhóm ngân hàng/CTCK/HOSE, issuer, borrower, lender, investor, investee, dự án, tài sản bảo đảm, đối tác. Với ranking chỉ kết luận trong universe đã chứng minh coverage; không lấy vài tài liệu tìm được để tuyên bố toàn ngành.
5. **Audit source theo giai đoạn:** bắt đầu tám full và những câu đơn giản bị block/insufficient, sau đó mới mở rộng multi-hop. Gold phải có file/trang/bảng/ô, raw value/scale, scope, period và công bố; ca không công bố cũng cần gold về giới hạn có thể trả lời.
6. **Biến review_required và clarify thành luồng có thể xử lý:** lưu candidate evidence nội bộ, đưa lựa chọn đúng slot cho người dùng, hỗ trợ trả phần đã chứng minh và nêu rõ phần chưa thể kết luận. Giữ các guard đang có ích ở Q013/Q024/Q063 và guard dấu gạch.

## Giới hạn và phản ví dụ cần giữ trong báo cáo tổng

- **Q076:** partial nhưng đã có bảng liên kết MSN đúng chủ đề, nên không tuyên bố toàn bộ partial đều vô dụng hoặc lệch câu hỏi.
- **Q013/Q024/Q063:** đã có validator hạ partial. Kiến trúc có cơ chế kiểm soát, nhưng phạm vi nghĩa vụ chưa đủ.
- **Q092:** thật sự cần thêm tên dự án; lỗi nằm ở kiểu slot và cách phản hồi.
- **Q035/Q051/Q073:** kỳ/ngày neo/quy ước có thể cần làm rõ; không nên sửa bằng việc buộc mọi câu mơ hồ phải trả số.
- **Q012:** câu hỏi có thể dùng nhãn nhóm nợ chưa chuẩn; sản phẩm cần nhận diện tiền đề sai hoặc không rõ và giải thích thuật ngữ, thay vì chỉ tối ưu tỷ lệ có số trả về.
- **Q032/Q041:** biến động holdings không tự chứng minh mua/bán; hiệu số dư nhóm nợ không tự chứng minh dòng chuyển nhóm. Cần loại yêu cầu và dữ liệu đáp ứng đúng bản chất trước khi tính toán.
- **28 insufficient + 10 review_required:** chưa chấm là lỗi tài chính hay lỗi parser chắc chắn. Thiếu trace/coverage cũng là vấn đề sản phẩm cần khắc phục, nhưng khác với tuyên bố nguồn không có dữ liệu.
