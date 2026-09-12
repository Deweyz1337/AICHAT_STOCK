# Kết quả tinh chỉnh chatbot: nguồn SSI → số liệu → phép tính

Ngày thực hiện: 12/09/2026. Môi trường: chatbot local `http://127.0.0.1:5177/ai`, backend 8008, cơ sở dữ liệu test ở `127.0.0.1:15434`, model `qwen3.8-flash`.

Đã hoàn thiện luồng tra cứu và tính tăng trưởng dư nợ ký quỹ SSI cho hai kỳ 2024–2025. Bản chạy hiện tại trả lời được cả khi provider hoạt động và khi lỗi provider được mô phỏng. Thay đổi tập trung vào nguồn dữ liệu, nhận diện chỉ tiêu, kiểm tra bảng, dữ liệu có cấu trúc và luồng dự phòng; không thêm agent hoặc tầng điều phối mới.

## 1. Kết quả số liệu đã đối chiếu

| Chỉ tiêu hợp nhất | Giá trị ghi sổ, đồng |
|---|---:|
| Cho vay hoạt động ký quỹ, 31/12/2024 | 21.815.317.990.320 |
| Cho vay hoạt động ký quỹ, 31/12/2025 | 38.616.232.016.646 |
| Tăng trưởng 2025 so với 2024 | **77,014298…%**, xấp xỉ **77,01%** |

Công thức: `(38.616.232.016.646 − 21.815.317.990.320) / 21.815.317.990.320 × 100`.

Đã xem trực tiếp trang PDF vật lý 50, trang in 46, thuyết minh 7.4. PDF 2025 có cả số cuối năm và số so sánh đầu năm. Số dư cuối 2024 trong corpus 2024 khớp số so sánh này; không gán ngầm ô “đầu năm 2025” thành một kỳ khác trong parser. Trang vật lý 2 xác nhận báo cáo được công bố ngày **27/03/2026**.

Nguồn đối chiếu là báo cáo SSI được lưu trên máy chủ Vietstock, có liên kết từ [thông báo PHS về BCTC hợp nhất SSI 2025](https://www.phs.vn/tin-tuc/ssi-bctc-hop-nhat-nam-2025/6381082). Truy cập tải trực tiếp từ website SSI trả 403; không coi bản tải từ máy chủ trung gian là bản tải trực tiếp từ SSI. Bản PDF, URL, hash và ghi nhận kiểm tra nằm trong thư mục báo cáo.

## 2. Những lỗi đã sửa

| Lỗi thực tế | Thay đổi và giới hạn |
|---|---|
| Markdown ghi **38.816.232.016.646** thay vì **38.616.232.016.646** | Sửa đúng ô theo PDF trong một phiên bản nguồn mới. Chênh lệch 200 tỷ đồng. |
| Ô giá trị hợp lý cũng bị chép lệch 200 tỷ | Sửa **38.816.220.084.561 → 38.616.220.084.561**. Không dùng số này làm dư nợ theo giá trị ghi sổ. |
| “Các khoản cho vay” bị xếp vào khoản vay/nợ phải trả | Phân loại thành bảng cho vay. R1 chỉ nhận dòng cho vay ký quỹ, đúng cột giá trị ghi sổ. |
| Tổng thành phần lệch tổng cộng nhưng vẫn có thể đi tiếp | Thêm kiểm tra tổng cột cho bảng cho vay dạng phẳng, có một dòng tổng cuối bảng và đủ giá trị. Bảng lệch tổng không được đưa vào dữ liệu số dùng trả lời. Không cộng tùy tiện bảng có cấp cha/con hoặc coi ô thiếu là 0. |
| Hàng tiêu đề trống bị nhận là hàng phân cách | Yêu cầu hàng phân cách có ít nhất một ô phân cách thực sự. Lỗi này từng làm dừng nạp lại cả báo cáo. |
| “Dư nợ cho vay ký quỹ” bị nhận thành hai chỉ tiêu | Loại khớp “dư nợ cho vay” nằm trọn trong cụm ký quỹ. Nếu người dùng hỏi riêng cả hai chỉ tiêu thì giữ cả hai. |
| Provider lỗi khiến câu hỏi ký quỹ quay về đường truy xuất không phù hợp | Bộ phân tích dự phòng nhận chỉ tiêu ký quỹ có cấu trúc. Các câu về chính sách, tài sản bảo đảm hoặc giá trị hợp lý không bị ép vào cách trả lời số ghi sổ này. |
| Provider muốn hỏi lại nhưng nghĩa vụ mẫu chứa A/B không hợp lệ | Cho phép kết quả hỏi làm rõ không có nghĩa vụ thực thi; bỏ nghĩa vụ mẫu, không thực thi thực thể chưa xác định. |
| Lỗi provider bị che trong câu trả lời thiếu nguồn | Bổ sung thông báo dùng luồng dự phòng. HTTP 429/502/503/504 có tối đa một lần thử lại trong ngân sách thời gian; không kéo timeout thành hai lần chờ, không retry lỗi xác thực/quota có mã nhận diện hoặc Retry-After dài. |
| Câu hỏi giá trị hợp lý có nguy cơ nhận số ghi sổ | Chặn với lý do rõ ràng. Luồng hiện tại chưa hỗ trợ nghĩa vụ tính riêng giữa hai cơ sở định giá. |

Đây là lỗi bản chép và xử lý sau khi chép. Chưa có bằng chứng để quy lỗi riêng cho OCR hay một model trích xuất cụ thể.

## 3. Luồng đang chạy sau sửa

```text
PDF được đối chiếu
  → Markdown hiệu chỉnh thành phiên bản mới, có ngày công bố và dấu vết thay thế
  → bảng có kiểu dữ liệu: chỉ tiêu, kỳ, đơn vị, cột ghi sổ/hợp lý
  → kiểm tra tổng cột trong phạm vi bảng được hỗ trợ
  → dữ liệu R1: chỉ lấy giá trị ghi sổ của cho vay ký quỹ
  → hiểu câu hỏi bằng provider; nếu lỗi dùng bộ phân tích dự phòng
  → kiểm tra từng nghĩa vụ: chỉ tiêu, kỳ, phạm vi, mốc biết thông tin
  → đủ hai số hợp lệ mới tính tăng trưởng
  → trả số, công thức và bằng chứng
```

Phần thay đổi ngoài parser gồm: phiên bản hóa nguồn và review có bằng chứng; mở rộng dữ liệu số từ thuyết minh sang R1; sửa lựa chọn luồng khi provider lỗi; giữ riêng cơ sở định giá; xử lý kết quả hỏi lại; và minh bạch hóa việc dùng dự phòng. Kiến trúc R1/R2/R3 hiện có được giữ nguyên.

## 4. Kiểm thử và output đã lưu

**507 test chatbot: 505 đạt, 2 bỏ qua. 35 test kiến thức/bảng/review: đạt. `git diff --check`: đạt.** Không chạy lại toàn bộ CI từ xa hoặc frontend vì đợt này không sửa frontend.

Đã lưu **22 lượt HTTP**, có snapshot, SSE, metadata định tuyến và trace; xuất đối chiếu đủ 22 lượt từ backend bằng giao dịch chỉ đọc, không thiếu lượt nào:

- `api/`: 9 câu ở lượt trung gian; phát hiện lỗi nhận thừa chỉ tiêu.
- `final_api/`: cùng 9 câu sau sửa; phát hiện một timeout thật và điểm sai trong luồng dự phòng.
- `recheck_api/`: hỏi lại Q001 và Q004 sau bản sửa cuối; Q001 trả lời đầy đủ, Q004 giải thích đúng giới hạn cơ sở định giá.
- `fault_api/`: 2 câu qua HTTP với provider bị mô phỏng timeout trên server test riêng. Cả hai vẫn trả lời đúng và thông báo dự phòng. Server mô phỏng đã dừng.

Không gộp các lượt trung gian thành kết quả cuối rồi giấu lỗi. `reviewed_results.json` ghi chính xác lượt được chọn để đánh giá từng câu.

| Câu | Kết quả sau bản sửa liên quan |
|---|---|
| Q001: giá trị ghi sổ ký quỹ SSI cuối 2025 | Đúng **38.616.232.016.646 đồng**, có bằng chứng |
| Q002: ký quỹ SSI cuối 2024 | Đúng **21.815.317.990.320 đồng**, có bằng chứng |
| Q003: tăng trưởng 2025/2024 | Đúng **77,014298…%**, đủ hai đầu vào và công thức |
| Q004: chênh lệch ghi sổ và hợp lý | Chưa hỗ trợ phép tính này; giải thích rõ, không xuất số sai cơ sở |
| Q005: dư nợ “hiện tại” | Không tự coi năm 2025 là hiện tại; báo chưa xác minh kỳ mới nhất |
| Q006: hỏi số 2025 với mốc biết thông tin 26/03/2026 | Không dùng báo cáo công bố ngày 27/03 |
| Q007: cùng câu với mốc 28/03/2026 | Được dùng báo cáo, trả đúng số 2025 |
| Q008: so sánh công ty A và B | Hỏi mã công ty; không còn biến kết quả hỏi lại thành lỗi thực thể |
| Q009: tăng trưởng doanh thu DGW | Giữ kết quả trước: **20,620264…%**; đây là hồi quy, không phải lần kiểm toán lại PDF DGW |

9/9 câu được chọn đạt tiêu chí hành vi đã kiểm tra, trong đó **5 câu trả lời đầy đủ, 3 câu dừng đúng giới hạn, 1 câu hỏi làm rõ**. Con số này không có nghĩa 9/9 câu đều được hỗ trợ trả lời số liệu.

## 5. Bảo toàn dữ liệu và giới hạn còn lại

Phiên bản SSI 2025 cũ được giữ với trạng thái đã thay thế. File Markdown gốc không bị ghi đè. Bản hiệu chỉnh ở `corrected/`; quyết định review có ghi rõ Codex kiểm tra nguồn, không gán tên người duyệt giả. Chỉ hai ô số và ngày công bố được đối chiếu trực tiếp; các trang không đổi kế thừa phạm vi kiểm tra trước, không được coi là đã kiểm toán lại toàn bộ 102 trang.

Đã làm mới phân loại một bảng SSI 2024, giữ nguyên mọi giá trị và tọa độ nguồn. Đã kế thừa dữ liệu có cấu trúc của bốn trang 2025 khi nội dung trang khớp hoàn toàn, cấp lại định danh theo phiên bản mới. Số dòng R1 SSI cuối cùng là **12**, gồm 10 dòng trước đó và 2 dòng ký quỹ mới. Không sửa nguồn hoặc dữ liệu của doanh nghiệp khác trong đợt này.

Kiểm tra hash **162 file Trading Agent: không file nào thay đổi**. Các thay đổi đã có trong workspace từ những đợt trước được giữ lại. Chưa commit hoặc đẩy mã trong đợt này.

Các điểm còn cần xử lý theo thứ tự nhỏ, có phạm vi rõ:

1. **Đóng gói quy trình thay nguồn thành một bước vận hành có kiểm tra phụ thuộc.** Trong lúc chạy phát hiện giao dịch ingestion mặc định và router `knowledge` dùng hai kết nối: một lần lỗi để lại phiên bản `normalized` không hoạt động. Script hiệu chỉnh dùng một kết nối local cho giao dịch; bản thử lỗi được giữ để điều tra. Cần test rollback theo alias trước khi dùng quy trình này ngoài clone test. Không cần đổi kiến trúc dịch vụ.
2. **Chỉ mục vector cần được xây dựng lại trước khi nghiệm thu truy xuất hybrid trên phiên bản mới.** Bản cũ có 237 embedding, bản mới chưa có. Chatbot local đang dùng R1 và R2 tìm văn bản/bảng, không nạp model embedding trong ASGI, nên những lượt đã nghiệm thu không chứng minh chất lượng hybrid. Môi trường hiện tại không có `torch`, `sentence_transformers` hoặc cache BGE-M3; không tự tải thêm bộ runtime lớn cho đợt sửa nhỏ này. Bản SSI cũ không có bằng chứng graph, nên không có bằng chứng R3 của bản cũ bị mất do thay nguồn.
3. **Giữ giới hạn rõ cho “hiện tại” và giá trị hợp lý.** Cần kiểm kê kỳ công bố mới nhất, và hợp đồng riêng cho cơ sở định giá nếu muốn hỗ trợ Q004/Q005; không nới điều kiện chỉ để tăng tỷ lệ trả lời.
4. **Cải thiện trình bày số.** Output hiện vẫn có tên chỉ tiêu nội bộ và phần trăm quá nhiều chữ số. Có thể làm tròn phần hiển thị, giữ nguyên số chính xác trong claims và công thức.

Đợt này chứng minh được một luồng có nguồn thật từ tra cứu đến tính toán và dự phòng. Chưa phải chứng nhận toàn bộ corpus, toàn ngành ngân hàng hoặc mọi kiểu câu hỏi đã hoàn thiện.

## Tệp kiểm chứng

- `reviewed_results.json`: đánh giá từng câu cuối và hai ca mô phỏng lỗi.
- `backend_turns.json`, `backend_collection_summary.json`: đủ 22 lượt backend, có sự kiện và bằng chứng.
- `api/answers.md`, `final_api/answers.md`, `recheck_api/answers.md`, `fault_api/answers.md`: output nguyên văn từng lượt.
- `source_visual_verification.json`, `SSI_2025_exchange_copy.pdf.provenance.json`: đối chiếu nguồn và thông tin tải PDF.
- `repair_plan.json`, `repair_applied.json`, `review_retrieval.json`, `review_answer.json`: kế hoạch và lịch sử thay nguồn.
- `tables.before.json`, `projection.before.json`, `projection.after.json`, `statement_metadata_preserved.json`: dữ liệu trước/sau và phạm vi kế thừa.
- `database_audit.json`, `source_snapshot.json`, `source_verification.json`: trạng thái dữ liệu và bảo vệ mã Trading Agent.
- `tests_ai_chat_final.log`, `tests_knowledge_final.log`: kết quả test cuối.
