# Bằng chứng đợt 2 — Precision 50

Chạy nguyên 50 ca thành 53 lượt Chat API. Q41–Q45, hai lượt Q46, ba lượt Q48
và Q49–Q50 giữ conversation riêng cho từng chuỗi. Không thêm doanh nghiệp,
kỳ hoặc phạm vi vào câu hỏi rút gọn. Mốc chung 12/09/2026; Q22 dùng
31/03/2026 đúng yêu cầu. Nguồn hướng dẫn nguyên văn và catalog thực thi được
lưu trong `evaluation/question_catalogs/investor_precision_50_20260912_*`.

Đọc [answers.md](answers.md) để xem câu trả lời cuối;
[tool_parameters.md](tool_parameters.md) để xem đầu vào adapter;
[trace_index.json](trace_index.json) để mở log call/return theo turn ID;
[protocol_validation.json](protocol_validation.json) để kiểm tra chuỗi hội thoại.
Trace có dữ liệu bảng/ô ở dạng adapter trả về, không phải gold PDF độc lập.

## Kết quả hoàn tất

53/53 lượt completed, 50 ca, 45 conversation độc lập theo đúng cách nhóm.
Đã xác minh conversation ID truyền từ lượt trước, không trộn chuỗi, đủ 53
turn ID khác nhau và 53 trace. Q22 gửi đúng mốc 31/03/2026.

| Nhãn hệ thống | Số lượt |
|---|---:|
| insufficient | 40 |
| out_of_scope | 5 |
| review_required | 4 |
| partial | 2 |
| clarify | 1 |
| full | 1 |

53/53 semantic planner gặp ConnectionError. Lượt full duy nhất là Q48_3,
trả sai chỉ tiêu/kỳ so với ngữ cảnh. Không có kết luận đạt gold tài chính.
Ba test harness đã qua, gồm kiểm thử resume sau admission không rõ kết quả,
giữ conversation, giữ idempotency key và mốc nguồn riêng.

Gộp hai bộ chính: 148 ca, 151 lượt đã lưu (98 lượt đợt đầu + 53 lượt đợt này),
không tính câu smoke test của đợt đầu. Đây là số lượng bằng chứng, không phải
151 câu trả lời đúng. Hai baseline đều gặp lỗi planner; cần thêm lượt khi
provider khỏe trước khi đánh giá năng lực đầy đủ của hệ thống.

## 1. Lỗi nhận diện entity được xác nhận từ tham số gọi

- Q07 hỏi MWG quý III: request nội bộ có `ticker=III`; probe R2 dùng
  `entities=[III]`, planner bảng cũng dùng `ticker=III`.
- Q09 hỏi GMD: R1 gọi `fetch_facts(ticker=III, metric_keys=[operating_cash_flow])`
  rồi mới GMD, chuyển bài toán kỳ báo cáo thành so sánh hai mã.
- Q10 hỏi NKG quý II: gọi R1 với `ticker=II`; danh sách chỉ tiêu còn chứa
  `financial_expenses` dù câu hỏi yêu cầu không thay chi phí lãi vay bằng tổng
  chi phí tài chính. Việc từ phủ định bị nhận thành chỉ tiêu truy xuất là
  quan sát trực tiếp; đáp án cuối không công bố số sai ở ca này.
- Q36 hỏi FPT quý IV/2026: planner dùng `ticker=IV`, `periods=[2026-09-12]`
  và nhận “quỹ khác” thành dimension. Vì vậy không thể chấm đạt khả năng
  từ chối kỳ tương lai chỉ dựa trên việc hệ thống không trả số.

Hướng kiểm tra: `backend/ai_chat/application/executor.py:882`, khâu hợp nhất
legacy ticker extraction và entity resolver trong
`backend/ai_chat/application/service.py:233`. Cần tách số La Mã chỉ quý khỏi
mã cổ phiếu và tách ngày “biết đến” khỏi kỳ cần hỏi.

## 2. Cấu trúc yêu cầu bị thu hẹp trước khi truy xuất

- Q02 yêu cầu ba dòng doanh thu/giảm trừ/doanh thu thuần. Planner trả
  `operation=point_lookup`, `answer_shape=scalar`, biến cụm dài “năm 2025
  doanh thu bán hàng...” thành `table_title_terms`, không tách ba đầu ra.
- Q12 yêu cầu cả báo cáo riêng và hợp nhất. Một lần planner nhận context
  `consolidated=true`. Cần kiểm tra việc tạo hai nhánh truy xuất; một phạm vi
  đơn lẻ chưa đáp ứng phép đối chiếu yêu cầu.
- Q31 yêu cầu BCTC riêng và hướng cho vay VHM → VIC. Probe nhận
  `consolidated=null`, đưa “bctc riêng năm 2025” vào điều kiện tiêu đề bảng;
  kế hoạch vẫn là point_lookup, chưa biểu diễn đầy đủ hướng quan hệ và loại số.

Những ca trả “chưa có corpus” cần rà trace trước khi kết luận thiếu tài liệu.
Ở Q07 đã có bằng chứng truy vấn sai mã; Q02 có điều kiện bảng đáng nghi.
Baseline không chứng minh kho thực tế có đủ mọi báo cáo được hỏi.

## 3. Provider tiếp tục không kết nối được

Trace `OpenAICompatibleSemanticPlanner.plan` ghi exception
`SemanticPlannerUnavailable`, cause `ConnectionError`. API công khai chỉ
hiển thị `fallback_error/request_error`. Đây là bằng chứng lỗi kết nối,
chưa xác định là DNS, proxy, TLS, mạng môi trường hay dịch vụ đầu cuối.
Không dùng lượt này để đánh giá planner khi provider khỏe.

## 4. Có chặn đáp án lệch chỉ tiêu, nhưng tác vụ chưa hoàn thành

Q01/Q03/Q12/Q16/Q22 bị `semantic_validation_failed`: kết quả truy xuất bị
loại vì không khớp nghĩa vụ. Q04/Q20 không dùng ô gần giống chỉ tiêu;
Q27 yêu cầu rà soát cấu trúc/giá trị. Đây là kiểm soát cần giữ khi sửa truy xuất.

Q14 và Q32 trả partial với trích đoạn bảng. Cần đối chiếu đủ hàng đối tác,
đúng cột, đúng phạm vi, và không cộng trùng; citation của cả bảng không tự
chứng minh mọi vế của câu hỏi đã được trả lời.

## 5. Mất ngữ cảnh dù giao thức giữ đúng conversation

Trace `ChatTurnRepository.conversation_context` trả `{}` tại Q42, Q44, Q45,
Q46_2, Q48_3 và Q50. Q42/Q44/Q45 vì vậy yêu cầu nhập lại ticker. Đây không
phải do runner tạo phiên mới: protocol_validation xác nhận cùng conversation.

Q48_3 (quay lại VCB, ngày/phạm vi ban đầu) trả full cho “Thu nhập lãi thuần”
635.000.000 VND kỳ 31/03/2026, trong khi Q48_1 yêu cầu tổng tài sản VCB
31/12/2025 hợp nhất. Con số ở đây chỉ là output bị phát hiện sai ngữ cảnh,
không được xác minh thành dữ liệu tài chính đúng. Cần kiểm tra chính sách giữ
intent/slot từ câu hỏi trước ngay cả khi đáp án trước insufficient/review_required,
và chặn full nếu không giải được tham chiếu “ban đầu”.

Q46 hai cách hỏi cho nhãn khác nhau (insufficient → review_required), chưa có
hai số để kết luận nhất quán số liệu. Q49 không xác nhận số gây nhiễu; Q50
vẫn insufficient. Chưa đủ bằng chứng chấm đạt chức năng truy xuất lại hoặc
tự sửa số đã trả lời vì Q49 không đưa ra số được xác nhận.

## Cách dùng cùng bằng chứng lượt đầu

Đợt đầu có 98 câu độc lập; đợt này thêm kiểm thử kỳ/đơn vị/pháp nhân/nguồn,
phủ định và hội thoại nhiều lượt. Hai bộ khác nhau nên chênh lệch số full
không phải chỉ số cải thiện. Giữ nguyên cả hai baseline và chạy lại từng bộ
sau sửa cùng mốc nguồn, có phân biệt profile và provider khỏe/lỗi.

Ưu tiên sửa: khôi phục kết nối planner; nhận diện ticker/kỳ; giữ các vế và
phủ định; phạm vi báo cáo và kế thừa ngữ cảnh; sau đó audit coverage và gold
độc lập. Chưa thay đổi logic nghiệp vụ trong đợt thu thập này.
