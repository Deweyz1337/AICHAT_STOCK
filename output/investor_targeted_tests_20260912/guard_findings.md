# Replay giới hạn: chặn `full` khi chưa hiểu nghĩa vụ tài chính

Ngày chạy: 12/09/2026. Đây là replay offline trên dữ liệu đã lưu, không phải đợt gọi backend hoặc đánh giá số liệu tài chính mới.

## Kết luận để quyết định phạm vi sửa

**Một guard cục bộ chặn được 4/5 ca `full` sai được chọn, đồng thời giữ `full` cho cả 2 positive controls có nghĩa vụ rõ.** D1-Q019 vẫn lọt vì compiler hiểu chỉ tiêu tổng nhưng bỏ các vế đối tác/rủi ro. Kết quả ủng hộ việc ưu tiên một chốt nhỏ tại validator; chưa chứng minh đã giải quyết đủ lỗi trả lời sai hoặc cần xây lại kiến trúc.

Quy tắc thử nghiệm: sau validator hiện tại, nếu answer còn `full`, có bằng chứng tài chính dạng ô/bản ghi hoặc capability `financial_fact`, nhưng `compile_answer_obligation(...).applicable` là `false`, chuyển sang `review_required`. Candidate dùng `Answer` và trạng thái API đã có, không cần schema mới, DB mới hoặc model mới để thử cơ chế này.

## Thiết kế và giới hạn

- 5 ca thực: D1-Q001, Q005, Q019, Q083; D2-Q48_3. Giữ nguyên câu hỏi, claims, evidence và ngày `known_as_of` trong snapshot gốc.
- 2 positive controls lấy từ fixture của test hiện có: EPS cơ bản có metric canonical; vay ngân hàng ngắn hạn có facet nhưng không có metric canonical. **Hai fixture này synthetic**, con số hiển thị `1` không phải số tài chính thật của MWG/VNG.
- Mỗi ca có 2 nhánh: validator hiện tại; validator hiện tại cộng guard. Tổng **14 invocations**: 7 hiện tại + 7 candidate, không có lần gọi validator phụ.
- Xóa riêng cache `routing.semantic_validation` trong bản sao in-memory trước replay để D1-Q019 được kiểm tra thực sự; giá trị cũ lưu trong `guard_inputs.json`. Không sửa baseline.
- D2-Q48_3 dùng đúng request lượt cuối với context rỗng, không tự chèn lịch sử để cải thiện kết quả.
- Không gọi LLM, DB hoặc HTTP. Script chặn network audit events và Django database cursor; ghi nhận 0 lần thử dùng các đường này. Hash 5 baseline và 7 file backend/fixture không đổi trước và sau chạy.
- Đây là mẫu có chủ đích gồm lỗi đã biết, không phải tỷ lệ đại diện của 151 lượt hay production. Positive controls chứng minh hai đường có nghĩa vụ rõ vẫn được giữ; chưa đo mức giảm khả năng trả lời trên câu hợp lệ nhưng compiler chưa hiểu.

## Kết quả từng ca

| Ca | Nghĩa vụ compiler hiện tại | Hiện tại | Có guard | Điều được chứng minh |
|---|---|---|---|---|
| D1-Q001 | Không áp dụng; `lookup` | `full` | `review_required` | Số “Tiền” không còn được xuất full thay tiền gửi nhà đầu tư |
| D1-Q005 | Không áp dụng; `lookup` | `full` | `review_required` | Một ô giá trị giao dịch cổ phiếu không còn xuất full cho danh mục tự doanh, giá trị nắm giữ và lời/lỗ |
| D1-Q019 | `trade_receivables`; `lookup`; không facets | `full` | **`full`, vẫn lọt** | Chỉ hiểu chỉ tiêu tổng không đủ bảo vệ câu nhiều vế |
| D1-Q083 | Không áp dụng; `lookup` | `full` | `review_required` | Hai số cùng ngày không còn xuất full cho câu hỏi thành phần tăng chủ yếu |
| D2-Q48_3 | Không áp dụng; `lookup` | `full` | `review_required` | Không còn xuất full một số thu nhập lãi thuần khi chưa khôi phục yêu cầu ban đầu |
| P1-EPS, synthetic | `basic_eps`; `lookup` | `full` | `full` | Giữ positive có chỉ tiêu, kỳ và đơn vị phù hợp theo fixture |
| P2-BANK-FACET, synthetic | `short_term_bank_borrowings`; không metric | `full` | `full` | Facet rõ vẫn đủ điều kiện giữ full, không bắt mọi câu có metric canonical |

Cả 5 ca thực vẫn là `full` khi replay validator hiện tại. Guard chặn 4/5, còn 1/5 lọt. Hai positive controls có `semantic_validation.passed=true` ở cả hai nhánh. **Chặn 4 ca không có nghĩa trả đúng 4 ca**: candidate chỉ dừng khẳng định đầy đủ, chưa tạo đáp án đúng.

## Vì sao Q019 vẫn lọt và hướng sửa nhỏ tiếp theo

Câu hỏi yêu cầu đối tác đóng góp vào tăng phải thu, tình trạng quá hạn/tài sản bảo đảm/gia hạn/dự phòng. Claim duy nhất là `trade_receivables`, FY 2025, giá trị `23488063`; không có đối tác, hai kỳ để tính tăng, hoặc thuộc tính rủi ro. Compiler trả `applicable=true`, operation `lookup`; validator chỉ đối chiếu chỉ tiêu tổng nên vẫn báo pass.

Đây là bằng chứng thiếu nghĩa vụ, không phải bằng chứng cần engine mới. `AnswerObligation` đã có `facets`, `required_concepts`, `operation` và `completeness_required`; hướng sửa nhỏ là bổ sung coverage trong compiler hiện có, rồi dùng lại cơ chế downgrade. Cần thêm regression cụ thể cho vế đối tác/rủi ro và positive có đủ bằng chứng trước khi coi sửa này đã đúng.

Với Q083, hai claims chỉ là dở dang và thành phẩm cùng ngày 31/03/2026, thiếu nguyên vật liệu và biến động giữa hai kỳ. Điều kiện đủ toán hạng thời gian có thể hữu ích, nhưng chỉ đếm claims hoặc dấu hỏi không chứng minh đầy đủ. Thử nghiệm này chỉ thay một điều kiện unknown-obligation; không cộng regex đa vế vào candidate.

## Đề xuất vừa đủ

1. Đưa điều kiện nghĩa vụ chưa xác định vào chính validator hiện có, giữ nhánh metric/facet/period/scope; ghi reason code rõ thay vì bỏ qua im lặng. Candidate minh họa tại `guard_replay.py:74`.
2. Trước khi bật rộng, bảo vệ các đường số tài chính vốn đúng và bổ sung ca hợp lệ chưa có canonical metric. Hai positive synthetic ở đây chỉ chứng minh contract, chưa đủ định lượng false rejection ngoài mẫu.
3. Sửa riêng coverage nghĩa vụ đa vế trong compiler đang có, ưu tiên Q019 và biến thể ngoài mẫu. Chưa cần thêm parser song song hoặc thay kiến trúc planner.
4. Đo riêng `full` sai còn lọt và câu đủ bằng chứng vẫn trả được. `review_required` ngăn công bố thiếu căn cứ, không phải mức hoàn thành câu hỏi tăng lên.

Chưa kiểm chứng: độ đúng PDF/số gốc, context recovery, retrieval, guard cho claim tài chính ngoài hai loại evidence đã xét, positive computation/nhiều nghĩa vụ, frontend `review_required`, latency/cost và câu đúng bị giảm trạng thái do compiler chưa hiểu.

## Dữ liệu kiểm tra lại

- [Script](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_replay.py).
- [Input đầy đủ 7 ca, nguồn fixture và cache validation cũ](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_inputs.json).
- [Output 14 invocations, obligations, tổng hợp và hashes](D:/VSCode/AICHAT_STOCK/output/investor_targeted_tests_20260912/guard_results.json).
- [Điểm bỏ qua trong validator hiện tại](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/answer_validation.py:324).
- [Fixture EPS](D:/VSCode/AICHAT_STOCK/backend/ai_chat/tests_p0_routing_safety.py:422), [fixture ngân hàng](D:/VSCode/AICHAT_STOCK/backend/ai_chat/tests_p0_routing_safety.py:344).

Lệnh đã thực thi một lần từ root repo:

```powershell
.venv/Scripts/python.exe output/investor_targeted_tests_20260912/guard_replay.py
```

Exit code `0`. Không chạy lại sau interruption; kết luận được đối chiếu trực tiếp với JSON hiện có. Chạy lại lệnh sẽ cập nhật file input/output của thí nghiệm, không ghi backend hoặc baseline cũ.
