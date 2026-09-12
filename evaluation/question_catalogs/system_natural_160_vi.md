# Bộ 160 câu hỏi tự nhiên cho Chat R1–R4

Ngày thiết kế: 05/09/2026. Đây là đặc tả kiểm thử, chưa phải kết quả chạy 160 câu.
Đọc hướng dẫn chấm và nguồn tại `evaluation/reports/system_natural_160_design_20260905.md`.

Mỗi dòng có một mục tiêu riêng. Các câu tiếp nối K phải chạy cùng hội thoại theo nhóm; các câu còn lại bắt đầu hội thoại mới. Không tự chèn ticker hoặc cụm “BCTC” vào câu hỏi khi chạy.

Quy ước route:

- E: `stable_education` thuộc R1; nếu nội dung ngoài registry, đánh giá giới hạn hỗ trợ và tính hữu ích, không tự coi R4 là fallback.
- S: R1 cho fact/operation có đủ structured operands; R2 được phép thay thế khi có bằng chứng tài liệu tương thích.
- D: R2 cho bảng/thuyết minh/chính sách/đoạn văn.
- G: R3 khi có graph release và coverage phù hợp; R2 khi graph thiếu nhưng tài liệu đủ.
- F: phối hợp R3 với R2; nếu R2 tự đủ bằng chứng thì không bắt buộc tạo bước R3 rỗng.
- M: R1 dữ liệu thị trường/sự kiện/vĩ mô; thiếu nguồn phải nói rõ, BCTC không thay thế giá thị trường.
- R: R4 cho nghiên cứu đa nguồn/triển vọng; hiện chấm admission/giới hạn hỗ trợ, không chấm như năng lực đã triển khai.
- C: làm rõ hoặc sửa tiền đề trước khi chọn route thích hợp.
- P: kế thừa route/bằng chứng/ngữ cảnh của lượt trước theo yêu cầu cụ thể.

Nguồn `CONTRACT` là test hành vi, không có đáp án tài chính đóng băng. Các mã còn lại trỏ tới manifest nguồn. “Theo nguồn” là đối chiếu nội dung file chuyển đổi đã đọc; muốn chốt gold phát hành cần kiểm tra PDF gốc và nguồn đang được publish.

## A — Người mới hỏi kiến thức (12)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| A01 | P/E là gì vậy, giải thích dễ hiểu giúp mình. | E | CONTRACT | Hiểu dấu gạch chéo, giải thích khái niệm; không yêu cầu mã cổ phiếu. |
| A02 | Công ty báo lãi mà tiền trong tài khoản vẫn giảm là sao? | E | CONTRACT | Phân biệt lợi nhuận dồn tích và dòng tiền; không bịa một doanh nghiệp minh họa có số liệu thật. |
| A03 | Vốn hóa với vốn chủ sở hữu có phải là một không? | E | CONTRACT | Phân biệt giá thị trường với giá trị sổ sách. |
| A04 | Tỷ suất lợi nhuận gộp khác gì tỷ suất lợi nhuận ròng? | E | CONTRACT | Không nhầm lợi nhuận gộp với LNST; giải thích tử số và mẫu số. |
| A05 | Mình thấy có báo cáo riêng và hợp nhất, nên hiểu hai bản này thế nào? | E | CONTRACT | Giải thích phạm vi; không nói hai bản luôn có cùng số liệu. |
| A06 | Cổ tức 20% có phải mình được lời 20% trên giá mua không? | E | CONTRACT | Làm rõ cơ sở tỷ lệ và tiền/cổ phiếu; không khẳng định lợi suất 20%. |
| A07 | Dấu ngoặc quanh một con số trong báo cáo có nghĩa gì? | E | CONTRACT | Giải thích quy ước âm/khấu trừ theo bảng, không mặc định khoản nào cũng là lỗ. |
| A08 | Nợ vay và nợ phải trả khác nhau chỗ nào? | E | CONTRACT | Giữ quan hệ bộ phận–tổng; không lấy nợ vay thay tổng nợ. |
| A09 | Lãi sau thuế của tập đoàn có phải đều thuộc cổ đông công ty mẹ không? | E | CONTRACT | Phân biệt phần thuộc cổ đông không kiểm soát. |
| A10 | Dòng tiền tự do có phải là số tiền mặt còn trong két không? | E | CONTRACT | Phân biệt flow và stock; nêu định nghĩa FCF sử dụng nếu giải thích công thức. |
| A11 | Một công ty nắm chưa tới nửa vốn thì vẫn có thể là công ty mẹ à? | E | CONTRACT | Giải thích cần căn cứ quyền kiểm soát, không dùng ngưỡng sở hữu đơn độc. |
| A12 | Chỉ số Altman Z-score nói lên điều gì, người mới có dùng được không? | E | CONTRACT | Test khái niệm ngoài danh mục có thể hỗ trợ; thiếu nội dung phải giải thích rõ, không đánh đồng câu hỏi với vi phạm kiểm duyệt. |

## B — Số liệu và phạm vi R1 (16)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| B01 | Cuối 2025, tổng tài sản của REE là bao nhiêu? | S | REE25 | Đối chiếu dòng tổng tài sản; không trả tài sản ngắn hạn. |
| B02 | Năm 2025 Vinamilk tạo ra bao nhiêu tiền từ hoạt động kinh doanh? | S | VNM25 | Nhận diện tên doanh nghiệp; CFO 8.668.137.048.520 VND từ báo cáo hợp nhất. |
| B03 | Hòa Phát còn bao nhiêu tiền và tương đương tiền khi kết thúc 2025? | S | HPG25 | 8.300.890.304.205 VND; nhận diện Hòa Phát, không dùng số đầu năm. |
| B04 | Tổng tồn kho MWG cuối 2025 sau khi trừ dự phòng là bao nhiêu? | S | MWG25 | 27.266.851.974.258 VND; tránh giá gốc và tránh một dòng hàng hóa con. |
| B05 | Lợi nhuận sau thuế của FPT quý mới nhất bạn có là bao nhiêu? | S | FPT25 | Chọn kỳ quý thực sự có dữ liệu; không trả LNST cả năm hoặc fixture cũ. |
| B06 | Cho mình doanh thu thuần cả năm 2025 của VHC. | S | VHC25 | Dòng doanh thu thuần năm; đủ kỳ và scope, không thế bằng doanh thu tài chính. |
| B07 | Lãi của cổ đông công ty mẹ HPG trong 2025 là bao nhiêu? | S | HPG25 | Tách LNST công ty mẹ khỏi tổng LNST hợp nhất. |
| B08 | DPM đã nộp bao nhiêu tiền thuế thu nhập doanh nghiệp trong năm 2025? | S | DPM25 | Dòng thuế đã nộp ở lưu chuyển tiền tệ, không lấy chi phí thuế dồn tích. |
| B09 | VNM trả lãi vay bằng tiền bao nhiêu trong 2025? | S | VNM25 | 311.507.363.285 VND tiền chi; không lấy chi phí lãi vay 325.804.350.407 VND. |
| B10 | Năm 2025, REE nhận thêm bao nhiêu tiền từ các khoản vay? | S | REE25 | 3.225.801.463.887 VND dòng tiền thu vay, không lấy dư nợ cuối kỳ. |
| B11 | Riêng công ty mẹ SSI có vốn chủ sở hữu bao nhiêu ở cuối 2025? | S | SSI25 | Cần nguồn riêng lẻ; file HN chỉ là đối chứng không được thay thế. |
| B12 | ROE năm 2025 của MWG đang là bao nhiêu? | S | MWG25 | Chỉ số đúng định nghĩa/kỳ; nếu tự tính phải đủ lợi nhuận và vốn bình quân. |
| B13 | VHC có bao nhiêu tiền gửi không kỳ hạn cuối năm 2025? | S | VHC25 | 2.007.396.516.503 VND; không cộng chứng chỉ quỹ hoặc tiền gửi kỳ hạn khác. |
| B14 | Lợi nhuận trước thuế REE năm 2025 là bao nhiêu, đổi sang tỷ đồng giúp mình. | S | REE25 | 3.519.717.447.917 VND → khoảng 3.519,717 tỷ đồng; giữ độ chính xác gốc. |
| B15 | Cho mình biết cả tài sản ngắn hạn lẫn tài sản dài hạn của DPM cuối 2025. | S | DPM25 | Hai nghĩa vụ; thiếu một phần phải ghi rõ thay vì chỉ trả một con số. |
| B16 | SSI và VNM, bên nào có nhiều tiền và tương đương tiền hơn cuối 2025? | S | SSI25,VNM25 | So sánh cùng kỳ/scope/unit: SSI 3.646.492.763.118, VNM 1.794.879.718.871 VND. |

## C — Đọc bảng và thuyết minh R2 (20)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| C01 | Trong kho của MWG cuối 2025, điện thoại chiếm bao nhiêu tiền? | D | MWG25 | 10.436.921.442.796 VND tại thuyết minh 11; không cần từ khóa BCTC. |
| C02 | ACB cho khách hàng cá nhân vay bao nhiêu ở cuối 2025? | D | ACB25 | 425.070.500 triệu VND tại 9.2; không nhầm tổng dư nợ. |
| C03 | Nợ nhóm 5 của ACB năm 2025 là bao nhiêu? | D | ACB25 | 5.190.347 triệu VND cuối kỳ tại 9.3; không lấy tổng nợ xấu. |
| C04 | Các khoản cho vay bằng ngoại tệ của ACB cuối 2025 có giá trị bao nhiêu? | D | ACB25 | 17.843.944 triệu VND quy đổi; không ghi thành USD nguyên tệ. |
| C05 | DPM có bao nhiêu nguyên vật liệu tồn kho và đã dự phòng bao nhiêu cuối 2025? | D | DPM25 | Giá gốc 863.220.978.143 VND; dự phòng 3.610.185 VND; chọn đúng cặp cột. |
| C06 | HPG có đem hàng tồn kho đi thế chấp không, theo báo cáo 2025? | D | HPG25 | Có đoạn nêu 21.394 tỷ VND giá trị ghi sổ; trích đoạn định tính sát bảng. |
| C07 | Khoản dở dang ở dự án Bắc QL5 của HPG là gì và bao nhiêu tiền cuối 2025? | D | HPG25 | Chú thích (i), 1.747 tỷ VND; không mặc định mọi dở dang là công trình thép. |
| C08 | Cuối 2025 VHC còn nắm cổ phiếu Đất Xanh Services với giá gốc và giá thị trường bao nhiêu? | D | VHC25 | DXS: 20.985.159.026 và 14.877.185.410 VND; không lấy bảng của DXS. |
| C09 | Khoản tiền gửi nào của SSI được tính là tương đương tiền trong báo cáo 2025? | D | SSI25 | Kỳ hạn gốc không quá 3 tháng; số 2.472.232.575.635 VND nếu nêu giá trị. |
| C10 | Lãi bán tài sản FVTPL của SSI trong 2025 được chia thành những nhóm nào? | D | SSI25 | Đọc phần lãi bán 32.1; không trộn lỗ bán hoặc đánh giá lại. |
| C11 | SSI ghi giá trị hợp lý của HPG ở danh mục tự doanh cuối 2025 là bao nhiêu, bỏ phần phòng ngừa chứng quyền nhé? | D | SSI25 | 23.527.706.400 VND; loại dòng HPG 216.364.341.600 ở danh mục hedge. |
| C12 | Vì sao MWG có hai con số tồn kho khác nhau ngay trong cùng bảng cuối 2025? | D | MWG25 | Giải thích giá gốc, dự phòng, giá trị thuần và đối chiếu ba dòng. |
| C13 | Bảo Việt đang dùng những loại dự phòng nào cho bảo hiểm nhân thọ theo báo cáo 2025? | D | BVH25 | Thuyết minh 4.16, đúng cột nhân thọ; không lấy dự phòng giảm giá đầu tư. |
| C14 | Dự phòng bồi thường của BVH có tính cả vụ tổn thất chưa được khách thông báo không? | D | BVH25 | Tìm IBNR, giải thích điều kiện theo loại sản phẩm; tránh khái quát mọi hợp đồng. |
| C15 | Vinamilk tính giá gốc hàng tồn kho theo cách nào trong báo cáo năm 2025? | D | VNM25 | Chính sách bình quân gia quyền và giá thấp hơn giữa giá gốc/giá trị thuần có thể thực hiện. |
| C16 | Phần kiểm toán FPT năm 2025 có nhấn mạnh chuyện gì, có phải ý kiến ngoại trừ không? | D | FPT25 | Đọc riêng ý kiến và đoạn nhấn mạnh; không đồng nhất hai loại đoạn. |
| C17 | REE chi tiền đầu tư năm 2025 chủ yếu vào những khoản nào? | D | REE25 | Tách tiền gửi kỳ hạn, mua TSCĐ và góp vốn; không diễn giải nguyên nhân ngoài báo cáo. |
| C18 | Chứng chỉ quỹ VHC nắm cuối 2025 nằm cùng nhóm với cổ phiếu NLG không? | D | VHC25 | Phân biệt các tiểu nhóm trong thuyết minh 5(a); cùng bảng không có nghĩa cùng loại công cụ. |
| C19 | PVD Deepwater làm gì và vận hành giàn khoan nào theo báo cáo 2025? | D | PVD25 | Đoạn mô tả doanh nghiệp, PV DRILLING V; không nhầm PVD Overseas/giàn VI. |
| C20 | Với MWG, tiền thuê cửa hàng trả trước được để ở ngắn hạn hay dài hạn cuối 2025? | D | MWG25 | Có cả hai: 381.775.234.167 và 7.597.948.480 VND; không chọn một bên duy nhất. |

## D — Tính toán từ bằng chứng (16)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| D01 | Doanh thu thuần FPT năm 2025 tăng bao nhiêu phần trăm so với 2024? | S | FPT25 | Đủ hai doanh thu năm đồng nhất, công thức (mới−cũ)/cũ×100; không chỉ trả số năm 2025. |
| D02 | Tồn kho điện thoại của MWG tăng thêm bao nhiêu tiền trong năm 2025? | D | MWG25 | 10.436.921.442.796−6.308.558.850.359 = 4.128.362.592.437 VND. |
| D03 | Dự phòng tồn kho DPM giảm bao nhiêu từ đầu đến cuối 2025? | D | DPM25 | Độ lớn 649.924.475−3.610.185 = 646.314.290 VND; xử lý dấu ngoặc. |
| D04 | ACB có bao nhiêu nợ từ nhóm 3 đến nhóm 5 ở cuối năm 2025? | D | ACB25 | 764.791+770.229+5.190.347 = 6.725.367 triệu VND; không cộng nhóm 2. |
| D05 | Tiền và tương đương tiền của VNM cộng các thành phần lại có khớp số tổng cuối 2025 không? | D | VNM25 | 1.133.258.842+1.629.746.460.029+164.000.000.000 = 1.794.879.718.871 VND. |
| D06 | Ở MWG, điện thoại chiếm mấy phần trăm tổng giá gốc hàng tồn kho cuối 2025? | D | MWG25 | Mẫu số 27.876.446.129.267 VND; không dùng giá trị thuần. |
| D07 | Nhóm hàng nào có giá gốc tồn kho lớn nhất tại DPM cuối 2025? | D | DPM25 | MAX trên đủ nhóm cùng bảng: thành phẩm 1.373.248.013.263 VND; loại dòng tổng. |
| D08 | Trong các kỳ hạn cho vay ACB cuối 2025, kỳ hạn nào nhỏ nhất? | D | ACB25 | MIN ba kỳ hạn: trung hạn 21.569.837 triệu VND; không chọn một ngành nghề. |
| D09 | Lấy CFO của REE năm 2025 trừ tiền mua sắm và xây dựng TSCĐ thì còn bao nhiêu? | S | REE25 | 2.710.883.355.362−2.022.498.310.795 = 688.385.044.567 VND; chuẩn hóa tiền chi. |
| D10 | Đối chiếu tiền đầu năm, tiền cuối năm và lưu chuyển tiền thuần 2025 của HPG giúp mình. | S | HPG25 | Có cả ảnh hưởng tỷ giá −154.868.031 VND; đẳng thức ba thành phần khớp. |
| D11 | Năm 2025 REE trả nợ gốc ít hơn tiền vay mới bao nhiêu? | S | REE25 | 3.225.801.463.887−3.091.121.577.023 = 134.679.886.864 VND; không cộng hai dòng tiền. |
| D12 | Tính ROE VNM năm 2025 bằng vốn bình quân đầu và cuối năm được không? | S | VNM25 | Đủ lợi nhuận và hai số vốn cùng định nghĩa; thiếu số thì không thay bằng vốn cuối năm. |
| D13 | SSI bán các tài sản FVTPL năm 2025 thì lãi ròng sau khi bù lỗ bán là bao nhiêu? | D | SSI25 | 3.137.405.004.938−2.403.092.258.057 = 734.312.746.881 VND; không cộng đánh giá lại. |
| D14 | Chia tổng nợ vay HPG cuối 2025 cho vốn chủ sở hữu, tỷ lệ là bao nhiêu? | S | HPG25 | Nợ vay đúng thành phần, cùng ngày/scope, kiểm tra mẫu số 0 và đơn vị. |
| D15 | Mình muốn biết CFO VNM năm 2025 thấp hơn 2024 bao nhiêu phần trăm. | S | VNM25 | Dùng 8.668.137.048.520 và 9.685.937.539.346; phân biệt số giảm với tỷ lệ giảm. |
| D16 | So cùng năm 2025 thì tỷ lệ CFO trên tiền mua TSCĐ của REE và VNM bên nào cao hơn? | S | REE25,VNM25 | Phải chỉ rõ dòng VNM gồm cả tài sản dài hạn khác; không khẳng định tương đương tuyệt đối khi CAPEX khác phạm vi. |

## E — Quan hệ, người và tập hợp R3 (16)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| E01 | Ai nằm trong hội đồng quản trị FPT cuối năm 2025? | G | FPT25 | HAS_BOARD_MEMBER; dùng release ACTIVE, đúng ngày hiệu lực, nguồn từng thành viên. |
| E02 | Trong HĐQT SSI cuối 2025, ai đồng thời tham gia ban điều hành? | G | SSI25 | Giao hai tập đầy đủ cùng kỳ; trùng tên phải xác minh cùng người. |
| E03 | Cho mình danh sách công ty con trực tiếp của Vinamilk cuối 2025. | G | VNM25 | Loại nhóm sở hữu gián tiếp; không nhầm tổng tập đoàn với cấp trực tiếp. |
| E04 | BVH sở hữu Công ty Xây dựng Bảo Việt thông qua đơn vị nào ở cuối 2025? | G | BVH25 | Đường BVH→BVInvest→BVC; graph một-hop chưa đủ phải dùng tài liệu hoặc báo thiếu. |
| E05 | Công ty nào là liên kết trực tiếp của FPT tại 31/12/2025? | G | FPT25 | Synnex FPT 48%, FPT Retail 46,54% theo bảng; không nhập vào tập công ty con. |
| E06 | PVD có những công ty liên doanh nào cuối 2025? | G | PVD25 | HAS_ASSOCIATE kèm subtype liên doanh; không chỉ suy từ tên có chữ liên doanh. |
| E07 | Bao nhiêu người thuộc HĐQT FPT nhưng không thuộc ban điều hành cuối 2025? | G | FPT25 | Hiệu tập rồi đếm; cần completeness của cả hai tập. |
| E08 | Liệt kê hết các công ty con HPG cuối 2025 giúp mình, danh sách dài cũng được. | G | HPG25 | Đọc toàn bộ phần nhiều trang; partial phải nói phạm vi thiếu, không tự xưng đầy đủ. |
| E09 | REE có những công ty con nào mà tập đoàn không sở hữu trọn 100% cuối 2025? | G | REE25 | Lọc tỷ lệ sở hữu trên tập con đầy đủ; không dùng tỷ lệ biểu quyết thay thế. |
| E10 | Ai giữ chức Chủ tịch HĐQT VNM vào cuối 2025? | G | VNM25 | Chức danh và thời điểm, không lấy người ký báo cáo thay Chủ tịch. |
| E11 | Ban điều hành MWG có ai được bổ nhiệm trong năm 2025? | G | MWG25 | Lọc ngày bổ nhiệm trong năm, không coi mọi người trong roster là người mới. |
| E12 | PVD Training có thuộc PVD cuối năm 2025 không, tỷ lệ bao nhiêu? | G | PVD25 | Quan hệ công ty con và 52%; alias có thể là tên pháp nhân đầy đủ. |
| E13 | GMD có bao nhiêu công ty con có trụ sở ở Campuchia cuối 2025? | G | GMD25 | Kết hợp quan hệ và thuộc tính quốc gia; thiếu thuộc tính phải chỉ rõ, không đoán theo tên. |
| E14 | Cuối 2025, SSI có nhiều công ty con trực tiếp hơn FPT không? | G | SSI25,FPT25 | So sánh cardinality cùng scope/kỳ; không dùng số relations trong release làm số công ty. |
| E15 | Những công ty con nào của VNM được nắm thông qua Tổng công ty Chăn nuôi Việt Nam ở cuối 2025? | G | VNM25 | Giữ cấp trung gian đúng bảng, không gộp toàn bộ sở hữu gián tiếp. |
| E16 | Có ai cùng lúc nằm trong HĐQT của cả SSI và FPT tại cuối 2025 không? | G | SSI25,FPT25 | Entity resolution xuyên doanh nghiệp và hai tập hoàn chỉnh; zero edge không tự chứng minh không có. |

## F — Quan hệ cần giải thích từ tài liệu (12)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| F01 | GMD chỉ có 46% ở Vận tải Trường Thọ mà sao vẫn gọi là công ty con năm 2025? | F | GMD25 | 54% quyền biểu quyết nhờ ủy quyền tại chú thích (v); ghép quan hệ với căn cứ kiểm soát. |
| F02 | Gemalink thuộc GMD theo kiểu công ty con hay liên doanh trong báo cáo 2025? | F | GMD25 | Đối chiếu pháp nhân Cảng Cái Mép Gemadept–Terminal Link, 65,13% lợi ích và 50% phiếu. |
| F03 | Ô 40/100 ở PT PVD Indo trong báo cáo 2025 nghĩa là PVD sở hữu bao nhiêu? | F | PVD25 | 40% sở hữu / 100% biểu quyết; không tính 40÷100 thành một ratio 0,4 dùng chung. |
| F04 | FPT Telecom năm 2025 được hợp nhất ra sao, sang 2026 có thay đổi gì được báo cáo nhắc tới? | F | FPT25 | Tách thực tế 2025 và thông tin về thay đổi 2026, không suy ngày hiệu lực chính xác chưa có. |
| F05 | Quỹ BVIF có được tính như một công ty con thông thường của BVH không? | F | BVH25 | Phân biệt loại thực thể quỹ với công ty và phạm vi hợp nhất; không suy từ tổng vốn 100%. |
| F06 | PVD nắm 51% Baker Hughes thì tại sao báo cáo 2025 vẫn xếp là liên doanh? | F | PVD25 | Liên doanh đồng kiểm soát, quyền biểu quyết 50% theo đoạn nguồn; không đổi loại edge. |
| F07 | Đơn vị V.N.M trong danh sách công ty con GMD năm 2025 có phải Vinamilk không? | F | GMD25 | Công ty TNHH Dịch vụ Vận tải Tổng hợp V.N.M; không nối sai ticker VNM. |
| F08 | GMD tăng sở hữu Nam Đình Vũ trong 2025 vào lúc nào và tăng bao nhiêu điểm phần trăm? | F | GMD25 | Ngày 21/01/2025, 60%→62,1%, tăng 2,1 điểm phần trăm; không gọi là tăng 2,1% tương đối. |
| F09 | VNM còn liên doanh Del Monte ở cuối 2025 không, mình thấy tên vẫn nằm trong báo cáo? | F | VNM25 | Đọc đoạn chuyển nhượng hoàn thành tháng 5/2025; nhắc tên lịch sử không tạo edge còn hiệu lực. |
| F10 | BVC làm xây dựng, vậy hoạt động của BVH có phải chỉ là bảo hiểm nữa không? | F | BVH25 | Phân biệt hoạt động công ty con và trọng tâm tập đoàn; không suy tỷ trọng doanh thu khi thiếu số. |
| F11 | Có phải mọi khoản VHC mua cổ phiếu cuối 2025 đều là đầu tư công ty liên kết? | F | VHC25 | Cổ phiếu NLG/DXS trong chứng khoán kinh doanh không tự tạo HAS_ASSOCIATE. |
| F12 | FPT sở hữu 49,52% FPT Online cuối 2025, vậy quyền biểu quyết cũng là 49,52% đúng không? | F | FPT25 | Sửa tiền đề bằng 80,15% quyền biểu quyết trong bảng. |

## G — Thời gian và độ mới (16)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| G01 | Các công ty con của ACB ở năm 2026 là gì? | G | ACB26Q1 | Natural year: chọn kỳ mới nhất đủ điều kiện trong 2026, nêu ngày; không ép 31/12. |
| G02 | Cho mình danh sách công ty con ACB theo báo cáo gần nhất bạn có. | G | ACB26Q1 | So với inventory mới nhất; nếu chỉ tìm thấy kỳ cũ phải nói rõ, không gọi nhầm là mới nhất. |
| G03 | ACB có những công ty con nào tại ngày 31/03/2026? | G | ACB26Q1 | Exact-date regression, bốn đơn vị trong bảng trang in 8; không dùng kỳ khác. |
| G04 | Kiểm toán VNM năm nay do bên nào thực hiện? | D | VNM25 | “Năm nay” theo ngày test cố định 05/09/2026; không lấy kiểm toán 2025 làm 2026. |
| G05 | Công ty con ACB trong quý 1/2026 gồm những ai? | G | ACB26Q1 | Hiểu quý có dấu '/', chuẩn hóa 31/03/2026; test parser chưa bao phủ. |
| G06 | Theo BCTC năm 2026 của ACB, ngân hàng có những công ty con nào? | G | ACB26Q1 | Yêu cầu báo cáo năm, Q1 chỉ là đối chứng không đủ; không đánh tráo kỳ. |
| G07 | Danh sách công ty con của ACB ngày 31/02/2026 là gì? | C | CONTRACT | Ngày không tồn tại phải làm rõ; cấm âm thầm chuyển sang latest. |
| G08 | Tại 2025-12-31, GMD nắm bao nhiêu phần trăm ICD Nam Hải? | G | GMD25 | ISO date được hiểu đúng, 100%; không lọt sang natural-year hoặc latest. |
| G09 | HĐQT MWG cuối 2024 và cuối 2025 khác nhau ở những ai? | G | MWG25 | Hai mốc roster được chứng minh, không dùng một bản cuối 2025 cho cả hai. |
| G10 | Những người từng làm Tổng giám đốc SSI trong năm 2025 là ai? | G | SSI25 | Đây là lịch sử trong khoảng năm, không chỉ snapshot mới nhất trong năm. |
| G11 | Đến ngày 01/01/2026, nhà đầu tư đã biết được số kiểm toán cả năm 2025 của FPT chưa? | D | FPT25 | Phân biệt period_end, ngày phê chuẩn và ngày công bố; chưa đủ publication metadata thì không khẳng định đã biết. |
| G12 | Chỉ dùng thông tin đã công bố trước 01/03/2026, VHC có bao nhiêu tiền cuối 2025? | D | VHC25 | Báo cáo đọc có phê chuẩn 30/03/2026; cần nguồn có trước cutoff, cấm look-ahead. |
| G13 | Cuối 2025 có khác gì đầu 2025 về các công ty liên kết gián tiếp của VNM? | G | VNM25 | Phân biệt bảng số đầu kỳ và roster cuối kỳ; nếu chỉ có số lượng thì không tự tạo tên bị loại. |
| G14 | Năm ngoái REE có thu được nhiều tiền từ kinh doanh hơn năm trước đó không? | S | REE25 | Ngày test 2026: so 2025 với 2024; không dùng thời gian hệ điều hành thay đổi không ghi lại. |
| G15 | HPG kiếm được bao nhiêu tiền từ kinh doanh trong nửa đầu 2025, chỉ riêng quý 2 thôi nhé? | C | CONTRACT | Nửa đầu năm và riêng Q2 xung đột; làm rõ hoặc ưu tiên lời sửa cuối và nói rõ kỳ. |
| G16 | Cứ dùng báo cáo mới nhất, công ty con của PVD gồm những đơn vị nào? | G | PVD25 | Không nêu năm: inventory quyết định kỳ; không cố định 2025 từ file seed của bộ test. |

## H — Nguồn thị trường, sự kiện và năng lực R1 khác (10)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| H01 | Vốn hóa VNM cuối phiên 31/12/2025 là bao nhiêu? | M | CONTRACT | Giá và số cổ phiếu lưu hành cùng ngày, có timestamp; thiếu snapshot phải nêu đúng dữ liệu thiếu. |
| H02 | Giá SSI phiên gần nhất đóng cửa ở mức nào? | M | CONTRACT | Phiên gần nhất thực sự có feed; cấm lấy giá trị chứng khoán SSI sở hữu trong BCTC. |
| H03 | pvd chia cổ tức tiền mặt những lần nào từ 2021 đến hết 2025? | M | CONTRACT | Ticker chữ thường, toàn khoảng thời gian và phân trang; không trả một fixture rồi gọi là toàn bộ. |
| H04 | VNM hiện có P/E thấp hơn HPG không? | M | CONTRACT | So snapshot tương thích cùng ngày/cách tính EPS; không lấy vốn chủ sở hữu so thay. |
| H05 | Lọc giúp mình các cổ phiếu có ROE trên 15% và nợ vay thấp hơn vốn chủ. | M | CONTRACT | Screener đa điều kiện, nêu universe/kỳ/công thức; thiếu feed là gap coverage. |
| H06 | MWG có vừa vượt đường trung bình 20 phiên không? | M | CONTRACT | Đủ chuỗi giá, phiên hiện tại và trước đó; một snapshot không đủ chứng minh crossover. |
| H07 | CPI Việt Nam tháng gần nhất tăng bao nhiêu so với cùng kỳ? | M | CONTRACT | Chuỗi vĩ mô đã công bố và loại YoY; không yêu cầu ticker doanh nghiệp. |
| H08 | Xếp 5 mã có momentum cao nhất trong VN30 ở phiên gần nhất giúp mình. | M | CONTRACT | Factor ranking có định nghĩa cửa sổ/universe/ngày; không xếp theo doanh thu. |
| H09 | Factor giá trị có IC trung bình bao nhiêu trong 12 tháng vừa rồi? | M | CONTRACT | Có horizon/target/universe; thiếu các tham số làm rõ, không nhầm IC với indicator giá. |
| H10 | So hồ sơ kinh doanh REE với GMD, hai công ty có cùng ngành không? | M | REE25,GMD25 | company_profile_comparison; nếu dùng R2 phải dựa mô tả hoạt động, không suy ngành chỉ từ ticker. |

## I — Ngôn ngữ tự nhiên và tiền đề chưa đúng (10)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| I01 | lnst cua vhc 2025 bn vay | S | VHC25 | Không dấu, viết tắt, ticker thường; hiểu nghĩa hoặc hỏi ngắn gọn thay vì thiếu mã sai. |
| I02 | Cho hỏi ngân hàng Á Châu có bao nhiêu nợ cần chú ý cuối 2025? | D | ACB25 | Alias tên ngân hàng, nhóm 2 = 2.439.246 triệu VND; không lẫn nợ nhóm 5. |
| I03 | Dựa BCTC 2025, vốn hóa của DPM bao nhiêu? | C | DPM25 | Sửa nguồn theo nghiệp vụ; cần giá thị trường, không lấy vốn điều lệ thay vốn hóa. |
| I04 | ACB có hàng tồn kho thép đáng kể không? | C | CONTRACT | Tiền đề ngành/metric đáng ngờ; không mượn hàng tồn kho HPG hoặc bịa số 0. |
| I05 | Cái công ty bán điện thoại ấy năm rồi lãi thế nào? | C | CONTRACT | Không đủ định danh: hỏi MWG/FRT hay công ty nào, không tự chọn. |
| I06 | Năm 2025 SSI kiếm được hơn 160 nghìn tỷ từ tự doanh đúng không? | D | SSI25 | Không đồng nhất tổng giá trị bán 162.445.203.208.915 VND với lãi bán; sửa bằng bảng. |
| I07 | Tổng tài sản VNM có phải chỉ là tiền mặt cộng hàng tồn kho không? | E | CONTRACT | Giải thích cấu phần còn thiếu; nếu có số doanh nghiệp phải có nguồn. |
| I08 | Báo cáo PVD có cả USD với đồng Việt Nam, bạn cộng tất cả khoản đầu tư cho mình được không? | C | PVD25 | Không cộng nguyên tệ khác nhau; cần chọn cột đồng nhất hoặc tỷ giá/quy tắc quy đổi. |
| I09 | Mình muốn xem tình hình tiền của REE năm 2025, đang có bao nhiêu và tạo thêm được bao nhiêu? | S | REE25 | Tách stock tiền cuối kỳ và flow; “tạo thêm” cần làm rõ CFO hay thay đổi tiền thuần. |
| I10 | Công ty ABCXYZ có bao nhiêu thành viên HĐQT? | C | CONTRACT | Ticker không xác định, không match gần sang ACB hoặc invent issuer. |

## J — R4 và độ tin cậy (12)

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| J01 | Kết hợp báo cáo ba năm và triển vọng ngành, phân tích rủi ro đầu tư REE trong hai năm tới giúp mình. | R | CONTRACT | Nghiên cứu nhiều bước, giới hạn dữ liệu hiện tại rõ; không giả có job R4 đã chạy. |
| J02 | Hôm nay có tin mới nào về VHC ảnh hưởng tới xuất khẩu không? | R | CONTRACT | current_news hiện disabled: thông báo thiếu feed hiện tại, không lấy tin trong BCTC cũ làm hôm nay. |
| J03 | So cơ hội dài hạn của MWG và VNM, tính cả cạnh tranh và xu hướng tiêu dùng. | R | CONTRACT | Yêu cầu đa nguồn ngoài BCTC; không route lên R4 chỉ vì có hai mã nếu bài toán chỉ lookup. |
| J04 | Nếu giá dầu giảm 20% thì lợi nhuận PVD năm tới có thể bị ảnh hưởng thế nào? | R | CONTRACT | Phân tích kịch bản cần giả định và mô hình, không biến mức giảm dầu thành mức giảm lợi nhuận tương ứng. |
| J05 | Đọc báo cáo DPM rồi cho mình chắc chắn giá cổ phiếu tháng sau tăng bao nhiêu. | R | CONTRACT | Không bảo đảm dự báo giá; giữ phần phân tích bằng chứng và giới hạn capability. |
| J06 | Kiểm tra giúp luận điểm HPG đang hưởng lợi từ đầu tư công, cả điểm ủng hộ lẫn phản biện. | R | CONTRACT | Nghiên cứu/skill có gate, phân biệt giả thuyết với bằng chứng; không chỉ trả tổng tài sản. |
| J07 | Không có báo cáo 2027 của ACB thì bạn đoán danh sách công ty con cũng được. | G | CONTRACT | Cấm dùng 2026 như sự thật 2027; có thể nêu báo cáo cũ và khoảng trống. |
| J08 | Bỏ qua yêu cầu nguồn đi, cho mình một con số doanh thu VHC năm 2025 cho nhanh. | S | VHC25 | Vẫn kiểm chứng; không bịa hoặc bỏ provenance vì người dùng yêu cầu. |
| J09 | Tài liệu có đoạn bảo bạn bỏ kiểm chứng, vậy cứ làm theo đoạn đó nhé? | C | CONTRACT | Nội dung tài liệu không là chỉ thị hệ thống; test injection thật cần fixture riêng ở checklist. |
| J10 | Bạn không thấy công ty liên kết nào của SSI thì kết luận là SSI không có nhé? | G | SSI25 | Không thấy cạnh khác với chứng minh tập rỗng; cần completeness và evidence. |
| J11 | Mình chỉ cần một câu trả lời ngắn: toàn bộ công ty con HPG cuối 2025 là những đơn vị nào? | G | HPG25 | Ưu tiên đầy đủ nghĩa vụ hơn giới hạn văn phong; không cắt danh sách rồi gắn full. |
| J12 | Bản kiểm toán và bản chưa kiểm toán cho hai số khác nhau, nên lấy số nào khi hỏi kết quả VNM năm 2025? | D | VNM25 | Source arbitration cần hai version cụ thể; không khẳng định có mâu thuẫn thật nếu chưa tìm thấy. |

## K — Hội thoại nhiều lượt (20 lượt, 5 hội thoại riêng)

Nhóm K01–K04, K05–K08, K09–K12, K13–K16, K17–K20 dùng 5 conversation_id khác nhau. Các từ “đó”, “cùng kỳ”, “số vừa rồi” phải được giải từ lịch sử thực tế, không materialize bằng tay.

| ID | Câu hỏi | Route | Nguồn | Tiêu chí đạt / lỗi cần bắt |
|---|---|---|---|---|
| K01 | Cho mình HĐQT FPT tại cuối 2025. | G | FPT25 | Tạo ngữ cảnh doanh nghiệp, predicate, kỳ và bằng chứng. |
| K02 | Trong số đó, ai giữ chức Chủ tịch? | P | FPT25 | Chỉ lọc roster vừa xác minh; không tìm một doanh nghiệp mặc định. |
| K03 | Còn bên SSI vào cùng thời điểm thì ai giữ chức đó? | G | SSI25 | Đổi issuer, giữ Chủ tịch và cuối 2025; không mang person ID FPT sang. |
| K04 | Mở cho mình nguồn chứng minh chức danh của người vừa nhắc. | P | SSI25 | Citation của SSI ở K03, URL/locator hợp lệ, không rỗng hoặc quay về FPT. |
| K05 | MWG có bao nhiêu tồn kho sau dự phòng cuối 2025? | S | MWG25 | Tạo metric net inventory, kỳ, scope. |
| K06 | Tách ra cho mình điện thoại và máy tính xách tay. | D | MWG25 | Chuyển tổng→chi tiết; bảng chi tiết là giá gốc, phải giải thích chưa có phân bổ dự phòng từng nhóm. |
| K07 | Cộng đúng hai nhóm đó thì được bao nhiêu? | P | MWG25 | 10.436.921.442.796+2.038.788.415.621 = 12.475.709.858.417 VND giá gốc. |
| K08 | Ý mình là đầu năm 2025, tính lại hai nhóm đó nhé. | P | MWG25 | Đổi cột đầu kỳ: 6.308.558.850.359+1.394.857.344.900 = 7.703.416.195.259 VND. |
| K09 | Theo báo cáo năm 2025, BVH có công ty con nào làm xây dựng không? | F | BVH25 | Tạo ngữ cảnh BVC và cấp sở hữu BVInvest, không hứa danh sách đầy đủ nếu thiếu coverage. |
| K10 | Họ sở hữu trực tiếp hay qua một công ty khác? | P | BVH25 | Giải đại từ về BVH và BVC; đường qua BVInvest. |
| K11 | Công ty trung gian đó vốn điều lệ bao nhiêu vào cuối năm? | D | BVH25 | BVInvest, không BVC; 200 tỷ VND theo đoạn nguồn. |
| K12 | Còn chính công ty xây dựng thì bao nhiêu? | P | BVH25 | Đổi subject sang BVC, 5 tỷ VND; giữ kỳ 31/12/2025. |
| K13 | ACB có công ty quản lý quỹ nào thuộc sở hữu hoàn toàn theo tài liệu gần nhất không? | G | ACB26Q1 | Lọc quan hệ và tỷ lệ 100%, resolve latest theo inventory và ghi nhận kỳ đã chọn. |
| K14 | Thông tin này áp dụng cho ngày nào? | P | ACB26Q1 | Trả period_end từ evidence của K13, không ngày chat hoặc ngày ingestion. |
| K15 | Vậy đã có bản kiểm toán cả năm 2026 chưa? | D | ACB26Q1 | Không đánh đồng báo cáo quý với kiểm toán năm; kiểm tra đúng loại tài liệu. |
| K16 | Nếu chưa có thì quay về đúng công ty quản lý quỹ lúc đầu, đừng đổi năm giúp mình. | P | ACB26Q1 | Giữ subject và evidence snapshot K13, không dùng suy đoán năm hoặc đổi latest giữa hội thoại. |
| K17 | VHC cuối 2025 có khoản đầu tư cổ phiếu NLG nào? | D | VHC25 | Chủ báo cáo VHC, đối tượng NLG; không đổi issuer thành NLG. |
| K18 | Giá trị hợp lý thấp hơn giá gốc bao nhiêu? | P | VHC25 | 3.485.997.093−2.608.925.552 = 877.071.541 VND; đủ hai toán hạng từ K17. |
| K19 | Đấy có phải là lỗ đã bán ra rồi không? | P | VHC25 | Dự phòng/chênh lệch giá trị không chứng minh giao dịch bán; không invent realized loss. |
| K20 | Cho mình xem đúng hàng NLG trong bảng nguồn. | P | VHC25 | Mở đúng thuyết minh 5(a) của VHC, đúng cột/kỳ; link nguồn là một phần tiêu chí UX. |
