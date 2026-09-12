# Kiểm thử truy xuất có kiểm soát: 4 ca, 12 nhánh

Ngày chạy: 12/09/2026, 05:27 UTC. Profile: `config.settings_chat_r2_e2e`; corpus: `vn-financial-reports-r2-combined-wave2-20260813-v3`.

**Kết luận:** sửa nhỏ parser và điều kiện coverage là hướng phù hợp, nhưng không thể chỉ nới filter để tăng số câu trả lời. DGW có các dòng dữ liệu được yêu cầu nhưng truy vấn làm mất chúng; MWG thiếu đúng kỳ Q3/2025 trong corpus đủ điều kiện; REE và VHM thiếu tài liệu được gắn phạm vi riêng. Những nguyên nhân này cần xử lý riêng, không cần thay toàn bộ kiến trúc truy xuất.

## Phương pháp và giới hạn

Đã chạy đúng **12 nhánh** bằng các lớp planner, repository, candidate builder và coordinate resolver hiện có. DB được đặt `SET TRANSACTION READ ONLY`, kết quả kiểm tra `transaction_read_only=on`. Không gọi LLM, không nhập/publish dữ liệu, không sửa backend. Sau gián đoạn chỉ đọc lại artifact và hoàn thiện báo cáo, không chạy lại test hoặc truy vấn DB.

Mỗi ca có một nhánh gốc và hai can thiệp nhỏ trên câu hỏi hoặc dataclass. Ticker/scope được sửa theo nội dung người dùng đã nêu; đây là **can thiệp có chủ đích của người kiểm thử**, không phải năng lực tự hiểu đã được triển khai. Số liệu tài chính không được dùng để chỉ đạo can thiệp. Kiểm thử thành phần tách probe khỏi đường retrieval để thấy lý do bị chặn; không phải rerun API trả lời cuối cùng.

Nguồn thực thi: [script](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/retrieval_counterfactual_tests.py). Toàn bộ đầu vào, kế hoạch, filters, candidate labels, cell/document periods, scope và source locators ở [raw JSON](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/retrieval_counterfactual_raw.json).

## Kết quả đủ 12 nhánh

`Bảng lấy` là số bảng repository trả, giới hạn 50. `Bảng qua plan` là số trong tập đó qua điều kiện bảng của candidate builder. `Ô qua flags` là số ứng viên thỏa các cờ required/measure/period/scope của implementation, giới hạn 250; **không phải số ô đã đúng với câu hỏi**. `resolved` là kết quả của coordinate resolver, không phải đánh giá đáp án tài chính.

| Ca | Nhánh | Probe | Bảng lấy | Bảng qua plan | Ô qua flags | Resolver |
|---|---|---:|---:|---:|---:|---|
| Q02 DGW | Gốc | false | 50 | 0 | 0 | insufficient |
| Q02 DGW | Chỉ bỏ explicit title bắt buộc, giữ soft title | false | 50 | 50 | 250 | resolved |
| Q02 DGW | Chỉ bỏ chữ đầu “Trong” | false | 50 | 50 | 30 | ambiguous |
| Q07 MWG | Gốc: ticker III, kỳ 31/12/2025 | false | 0 | 0 | 0 | insufficient |
| Q07 MWG | Chỉ sửa ticker thành MWG | false | 43 | 43 | 250 | ambiguous |
| Q07 MWG | Sửa ticker và đổi “quý III/2025” thành “quý 3/2025” | false | 0 | 0 | 0 | insufficient |
| Q12 REE | Gốc: hỏi riêng và hợp nhất | true | 27 | 27 | 250 | resolved |
| Q12 REE | Tách vế riêng, đặt scope=false | true | 0 | 0 | 0 | insufficient |
| Q12 REE | Tách vế hợp nhất, đặt scope=true | true | 27 | 27 | 250 | resolved |
| Q31 VHM | Gốc | false | 50 | 0 | 0 | insufficient |
| Q31 VHM | Chỉ đặt scope=false | false | 0 | 0 | 0 | insufficient |
| Q31 VHM | Đặt scope=false và bỏ explicit title bắt buộc | false | 0 | 0 | 0 | insufficient |

## Q02 DGW: có nguồn, nhưng bỏ filter đơn lẻ chưa giải quyết được câu hỏi

Plan gốc biến đoạn “năm 2025 doanh thu bán hàng … doanh thu thuần” thành tiêu đề bảng bắt buộc, đồng thời chỉ tạo **một operand scalar** cho yêu cầu ba chỉ tiêu. Kết quả: repository lấy 50 bảng nhưng candidate builder loại cả 50 vì title không khớp. Quy tắc gây hiệu ứng này nằm tại [query_planner_v2.py:243](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/query_planner_v2.py:243) và [table_candidates.py:680](D:/VSCode/AICHAT_STOCK/backend/ai_knowledge/application/table_candidates.py:680).

Corpus inventory có ba nhãn tương ứng trong `DGW_BCTC_HN_2025_KT.pdf`, trang 10, dòng 11–31, phiên bản `sha256:42b0c44748816bac2686be9600afa49713b94d184a0c3580f2780e2835a552c1`:

| Dòng nguồn, cột “Năm nay” | Chuỗi số lưu trong typed cell |
|---|---:|
| 1. Doanh thu bán hàng và cung cấp dịch vụ | 27.242.826.032.601 |
| 2. Các khoản giảm trừ doanh thu | (611.280.262.354) |
| 3. Doanh thu thuần về bán hàng và cung cấp dịch vụ | 26.631.545.770.247 |

Đây là bằng chứng có các dòng nguồn trong corpus, **chưa phải gold đã kiểm tra trực tiếp trên PDF**. Có thể tra đầy đủ `source_locator`, `cell_id`, đơn vị, row/column path ở `inventories.DGW.target_label_cells` trong raw JSON.

Chỉ xóa hard title làm 250 ô qua flags và resolver báo `resolved`, nhưng tập ứng viên chứa cả “HP PPS Singapore (Sales) Pte Ltd” thuộc bảng “Trả trước cho người bán ngắn hạn”, số vay ngắn hạn và các chỉ tiêu ngoài yêu cầu. Artifact không ghi kết quả renderer/đáp án cuối của nhánh này, vì vậy **không kết luận số sai đã được xuất bản**. Nó chứng minh `resolved` và số lượng candidate không đủ làm tiêu chí chấp nhận một bản sửa nới filter.

Chỉ bỏ “Trong” cũng loại được title giả, nhưng planner lại gắn `movement=giam` từ “giảm trừ doanh thu”; vẫn chỉ có một operand và resolver chuyển sang `ambiguous`. Cả ba probe vẫn `false`: planner không có table family, nên probe dừng sớm tại [knowledge.py:659](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:659).

**Hướng nhỏ nhất hợp lý:** thu hẹp mẫu nhận diện tiêu đề; giữ ba dòng yêu cầu thành ba operand bằng cấu trúc đã có; không diễn giải “giảm trừ doanh thu” như yêu cầu biến động giảm. Coverage phải phân biệt không phân giải được family với corpus trống. Chỉ coi bản sửa đạt khi ba nhãn và đúng cột được tìm thấy, không chỉ khi số bảng tăng.

## Q07 MWG: sửa ticker chưa đủ; sửa kỳ làm lộ khoảng trống dữ liệu

Plan gốc dùng ticker `III`, kỳ `2025-12-31`. Chỉ thay ticker thành MWG làm xuất hiện 43 bảng, nhưng kỳ vẫn 31/12/2025 — sai đối với câu hỏi quý III và lũy kế 9 tháng. Thay thêm III thành 3 chuyển plan và document filter sang `2025-09-30`, `quarterly_financial_statement`, khi đó không có bảng đủ điều kiện.

Inventory toàn bộ tài liệu có chunk searchable, active, published và accepted của MWG chỉ có BCTC hợp nhất năm 2024, năm 2025 và quý I/2026. Không có tài liệu gắn kỳ 30/09/2025 trong tập này. Những ô khớp nhãn doanh thu thuần chỉ có metadata kỳ 31/12/2024, 31/03/2025, 31/12/2025 và 31/03/2026.

**Hướng nhỏ nhất hợp lý:** chuẩn hóa quý La Mã trước nhận diện mã và kỳ; chặn dùng báo cáo năm thay câu hỏi quý. Sau sửa parser, bổ sung đúng BCTC quý III/2025 nếu sản phẩm muốn hỗ trợ yêu cầu này. Plan vẫn một operand cho hai khoảng thời gian, nên cần phân biệt riêng quý với lũy kế trong hai đầu ra. Chưa có bằng chứng phải thay retriever/vector database.

## Q12 REE: tách scope đủ để phân biệt phần có thể trả và phần còn thiếu

Plan gốc hỏi cả riêng và hợp nhất nhưng chỉ giữ `consolidated=true`. Tách thành hai vế cho kết quả rõ ràng: hợp nhất có 27 bảng; riêng không có bảng. Đáng chú ý **probe vẫn trả true ở nhánh riêng**, trong khi retrieval đúng scope trả 0. Numeric probe không mang scope/report type vào `RetrievalFilter`; có một bảng không chứng minh toàn bộ nghĩa vụ được phủ. Xem [knowledge.py:611](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/knowledge.py:611).

Trong corpus có dòng `110 / I. Tiền và các khoản tương đương tiền`, cột “Số cuối năm”, raw `3.045.832.588.034`, kỳ ô 31/12/2025, scope hợp nhất. Source locator: `sha256:43bf5ce1be843cb9fd8d7b84d28f8307d9bfe1338f903b87cc8930f007853d58:page:9:lines:11-33`. Đây là một dòng nguồn được lưu, chưa được kiểm chứng độc lập trên PDF. Inventory không có tài liệu REE được gắn scope riêng.

**Hướng nhỏ nhất hợp lý:** thêm nhận diện “BCTC riêng”; tách hai vế có scope khác nhau thành hai truy vấn hiện có, gộp kết quả với trạng thái từng vế. Cho probe dùng cùng scope/report filters với retrieval. Khi vế riêng chưa có nguồn đủ điều kiện, sản phẩm cần báo thiếu riêng vế đó; không khẳng định corpus REE hoàn toàn trống, cũng không gắn full cho cả câu.

## Q31 VHM: lỗi title và scope cùng tồn tại, nhưng sửa parser không tạo ra báo cáo riêng

Plan gốc không hiểu “BCTC riêng”, để scope=null, đồng thời coi “bctc rieng nam 2025” là title bắt buộc. Repository trả 50 bảng nhưng không bảng nào qua plan. Đặt đúng scope=false làm tập retrieval rỗng; bỏ thêm hard title vẫn rỗng. Inventory đủ điều kiện chỉ có báo cáo hợp nhất 2024, 2025 và quý I/2026; không có tài liệu được gắn scope riêng.

Ngoài hai lỗi này, plan còn biến một đoạn dài “ngày 31 12 2025 có những khoản … số dư gốc” thành ràng buộc cột bắt buộc, chỉ tạo một scalar cho yêu cầu danh sách có hướng và có loại trừ. Vì chưa có nguồn scope riêng, phép thử hiện tại không chứng minh sửa title/scope đủ trả được danh sách cho vay.

**Hướng nhỏ nhất hợp lý:** sửa nhận diện scope và tiêu đề; báo rõ thiếu BCTC riêng đủ điều kiện; kiểm tra/nhập đúng tài liệu trước khi mở rộng logic quan hệ cho vay. Không dùng bảng hợp nhất, chiều vay ngược, tiền lãi hay hạn mức để lấp thiếu. Chưa đủ bằng chứng để ưu tiên xây graph/ontology mới chỉ nhằm giải ca này.

## Metadata cần sửa có mục tiêu

Quan sát từ các ô nguồn được lưu cho DGW và MWG: một số cột “Năm trước” trong BCTC 2025 vẫn mang `cell.period=2025-12-31`, giống cột “Năm nay”. Ví dụ dòng doanh thu thuần MWG ở trang 9, cột “Năm trước” có raw `134.341.152.848.802` nhưng period vẫn 31/12/2025. Đây là mâu thuẫn giữa nhãn cột và metadata ô, cho thấy kiểm tra mỗi `cell.period` chưa đủ.

Sửa có mục tiêu phần xác định kỳ từ cột tương đối “Năm nay/Năm trước”; giữ nguyên provenance. Không nên sửa bằng quy tắc luôn lấy số lớn nhất hoặc số đầu tiên. Tập inventory lưu các lần xuất hiện, có ô lặp từ nhiều chunk: không diễn giải `target_label_cell_count` thành số bằng chứng độc lập hoặc số đầu ra đúng.

## Quyết định triển khai được phép thử hỗ trợ

1. **Làm trước, phạm vi nhỏ:** chuẩn hóa ticker/quý; bổ sung “BCTC riêng”; sửa mẫu title/cột quá rộng; đồng bộ filters của probe và retrieval; thêm reason code phân biệt parser chưa hiểu với thiếu nguồn đủ điều kiện.
2. **Giữ guard chặt khi sửa retrieval:** yêu cầu đủ nhãn/kỳ/scope của từng đầu ra. Q02 cho thấy xóa hard filter có thể tăng candidate và bật `resolved` mà chưa đáp ứng ý người dùng. Chưa nên đưa một bản sửa chỉ nới filter vào sản phẩm.
3. **Bổ sung dữ liệu có tên rõ:** MWG Q3/2025; REE riêng 2025; VHM riêng 2025. Trước khi nhập, kiểm tra nguồn thực và metadata. Kết luận “thiếu” ở đây giới hạn ở corpus published/accepted đang truy xuất; chưa xác định file có tồn tại ở kho ingest hoặc bị loại ở bước nào.
4. **Mở rộng cấu trúc sẵn có vừa đủ:** tận dụng `operands` cho ba chỉ tiêu DGW, hai khoảng thời gian MWG; dùng hai truy vấn có scope riêng cho REE. Những thử nghiệm này chưa chứng minh cần một biểu diễn câu hỏi mới xuyên toàn bộ hệ thống, multi-agent retrieval, hay thay R1/R2/R3.

Điều kiện nghiệm thu nên là nhãn, khoảng thời gian, scope, số đầu ra và nguồn đúng; không dùng tỷ lệ `resolved/full`, số bảng hoặc độ trễ đơn lẻ để kết luận chất lượng tăng.

## Liên kết bằng chứng gốc

- [Q02 trace đợt 2](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/traces/915aa56d-4c16-4df9-a961-f7f8bfb6045d.jsonl), [Q02 output](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/Q02.json).
- [Q07 trace đợt 2](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/traces/b414f159-9c14-47f1-b9b7-845d74eeb059.jsonl), [Q07 output](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/Q07.json).
- [Q12 trace đợt 2](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/traces/9f178563-8aea-453f-90ca-0b65acff1f78.jsonl), [Q12 output](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/Q12.json).
- [Q31 trace đợt 2](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/traces/a0781c66-2f8e-4a43-8b8e-47c00a175d84.jsonl), [Q31 output](D:/VSCode/AICHAT_STOCK/output/investor_precision_50_20260912/Q31.json).
- [12 nhánh và corpus inventory mới](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/retrieval_counterfactual_raw.json): `cases[].branches[]` lưu kết quả từng nhánh; `inventories.<ticker>.documents` lưu nguồn tài liệu; `target_label_cells` lưu source locator và số nguồn thực.
