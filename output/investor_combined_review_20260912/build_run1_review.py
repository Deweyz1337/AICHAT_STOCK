"""Assemble an independently authored semantic review; never alter the baseline."""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output/investor_diagnostics_20260912_full"
DEST = Path(__file__).resolve().parent

# id | assessment | groups | direct review (D) or source audit pending (S) | reviewer observation
ANNOTATIONS = """
001|answer_mismatch|false_full,wrong_metric,period_selection|D|Hỏi tiền gửi nhà đầu tư nhưng trả tiền của SSI từ bảng TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN, cột Số đầu năm 2026-01-01; không có bằng chứng số này thuộc nhà đầu tư hoặc là số mới nhất.
002|answer_mismatch|false_full,wrong_metric,unit_dimension|D|Hỏi khối lượng giao dịch khách hàng năm 2025 nhưng trả dòng Khác của TÀI SẢN NGẮN HẠN KHÁC, đơn vị VND. Table/row/column trực tiếp không chứng minh chỉ tiêu giao dịch được hỏi.
003|unresolved_insufficient|reverse_relationship,coverage_retrieval|S|Không có operand đủ điều kiện; chưa xác định CTCK giữ VIC hoặc tỷ lệ. Cần audit corpus các bên nắm giữ và truy vấn quan hệ ngược; không suy ra thị trường không có bên giữ VIC.
004|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Hỏi đứng đầu ngành theo doanh thu margin Q1/2026, hệ thống báo chưa có corpus. Chưa biết thiếu issuer, kỳ hay truy xuất toàn ngành chưa được hỗ trợ.
005|answer_mismatch|false_full,wrong_metric,holdings_vs_transactions,multi_obligation|D|Hỏi danh mục tự doanh VIX, giá trị nắm giữ và lời/lỗ Q1/2026; evidence thực tế là dòng Cổ phiếu trong bảng GIÁ TRỊ, KHỐI LƯỢNG GIAO DỊCH THỰC HIỆN TRONG KỲ. Số được trả là giá trị giao dịch, chưa chứng minh là giá trị holdings; thiếu tên cổ phiếu và lời/lỗ.
006|clarification_needs_audit|reverse_relationship,set_operation,clarification_quality|D|Hỏi số công ty giữ TCB nhưng nhận cùng thông báo nhiều giá trị; không thực hiện truy vấn ngược/count và không chỉ ra tọa độ cần làm rõ. Kỳ hiện tại vẫn cần chính sách mặc định rõ ràng.
007|clarification_needs_audit|relationship_list,clarification_quality|D|Hỏi danh sách bên vay TCB, nhưng các giá trị khác nhau được trình bày như mơ hồ cần người dùng bổ sung khoản mục/cột/kỳ. Chưa có danh sách và chưa chứng minh dữ liệu danh tính bên vay được công bố.
008|unresolved_insufficient|breakdown_ratio,coverage_retrieval|S|Không tìm được operand theo ngành nghề cho TCB. Cần audit bảng phân ngành tín dụng, mẫu số tổng dư nợ và kỳ; chưa có bằng chứng kho không có dữ liệu.
009|answer_mismatch|false_full,wrong_metric,relationship_list|D|Hỏi tên doanh nghiệp BĐS vay MBB; trả số dư Cho vay chiết khấu công cụ chuyển nhượng và các giấy tờ có giá. Không có borrower hoặc bộ lọc ngành BĐS.
010|intent_mismatch|education_misrouting,metric_ontology|D|Hỏi các thành phần doanh thu VCB năm 2025 và giá trị, nhưng trả thông báo khái niệm chưa có trong kiến thức nội bộ. Routing có education-1; không giải quyết breakdown tài chính.
011|universe_misclassified|universe_ranking,entity_model|D|Hỏi ngân hàng có tổng nợ xấu lớn nhất nhưng yêu cầu nhập một ticker; phạm vi ngành bị biến thành thiếu mã cổ phiếu.
012|unresolved_insufficient|multi_period,credit_taxonomy,coverage_retrieval|S|Báo chưa có corpus cho VPB nhóm nợ 2/3/4 và so sánh 2024–2025. Chưa audit nguồn; cách gọi nhóm 2 là nợ xấu trong câu hỏi cũng cần được hệ thống phân biệt/giải thích thay vì kế thừa mù quáng.
013|incomplete_analysis|ranking,relationship_list,stale_period,validator_useful|D|Hỏi ngân hàng NVL vay nhiều nhất nhưng trả tổng vay ngắn hạn FY2024. Hệ thống hạ partial vì thiếu facet và công bố dữ liệu cũ; đây là kiểm soát có ích nhưng chưa tìm ngân hàng hoặc xếp hạng.
014|unresolved_insufficient|relationship_chain,coverage_retrieval,coverage_semantics|S|R3 candidate graph_relation_unavailable; R2 được gắn exact nhưng qualitative_no_evidence. Chưa biết thiếu dữ liệu tài sản bảo đảm hay truy xuất; chưa được hiểu là NVL không có thế chấp.
015|clarification_needs_audit|ranking,relationship_list,clarification_quality|D|Hỏi đối tác phải thu lớn nhất VIC nhưng phản hồi nhiều giá trị; không xếp hạng, không đưa phương án kỳ/khoản mục thực sự đang xung đột.
016|intent_mismatch|education_misrouting,period_comparison,metric_ontology|D|Hỏi khoản phải thu VIC tăng nhanh hơn doanh thu và lý do nhưng trả khái niệm chưa hỗ trợ. Không thực hiện phép so sánh; câu hỏi tài chính cụ thể bị trả theo mẫu kiến thức.
017|incomplete_analysis|relationship_intersection,semantic_validator_gap,extract_only|D|Trích bảng nghiệp vụ bên liên quan VIC 2025 về cổ tức, mua hàng, đi vay; không giao các tập bên nợ/nhận cho vay/tạm ứng/bảo lãnh. Validator passed với operation=lookup và concept ownership_shareholders, thiếu nghĩa vụ quan hệ gốc.
018|blocked_review|ambiguous_dash,education_misrouting,review_trace_gap|S|Chỉ có định nghĩa biên lợi nhuận và thông báo dữ liệu cần kiểm tra; không phân rã tăng lợi nhuận VIC. Chặn dấu gạch có thể đúng, nhưng không lưu evidence ô bị chặn trong snapshot để reviewer quyết định.
019|answer_mismatch|false_full,multi_obligation,relationship_quality,semantic_validator_gap,unit_audit|D|Hỏi đối tác làm tăng phải thu, quá hạn, bảo đảm, gia hạn và dự phòng; trả tổng trade_receivables FY2025. Validator passed với lookup và completeness_required=false. Đơn vị 23.488.063 VND cần audit bảng gốc; không kết luận sai hệ số từ độ lớn.
020|clarification_needs_audit|cash_flow_bridge,clarification_quality|D|Hỏi đối chiếu lợi nhuận và CFO VHM cùng các khoản đóng góp nhưng trả mẫu nhiều tọa độ. Thiếu phép reconciliation; câu hỏi làm rõ không nêu kỳ hoặc cách định nghĩa lợi nhuận nào đang xung đột.
021|blocked_review|ambiguous_dash,period_comparison,review_trace_gap|S|Hỏi tồn kho HPG 2025 so với 2024 và bị chặn do dấu gạch. Cần audit đúng hàng/cột có dấu gạch; snapshot không chứa candidate evidence để kết luận chặn đúng hay chọn nhầm ô.
022|incomplete_analysis|relationship_contribution,semantic_validator_gap,extract_only|D|Có trích danh sách công ty liên kết MSN Q1/2026 và tỷ lệ sở hữu, nhưng không có đóng góp kết quả kinh doanh, công ty con hoặc xếp hạng đóng góp. Validator passed lookup chỉ kiểm concept associates.
023|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Hỏi công ty nhiều tiền mặt nhất HOSE nhưng no_eligible_cells; chưa có universe/coverage rõ ràng. Cần audit trước khi kết luận thiếu dữ liệu toàn sàn.
024|incomplete_analysis|period_comparison,extract_only,validator_useful|D|Trả bảng thù lao HĐQT/ban điều hành BID trong phần bên liên quan; không tính mức thay đổi hoặc chọn giao dịch đáng chú ý. Validator đã phát hiện operation_incomplete và hạ partial.
025|universe_misclassified|universe_ranking,entity_model|D|Hỏi ngân hàng có tỷ lệ cho vay BĐS lớn nhất nhưng yêu cầu một ticker; không biểu diễn universe ngành và ranking theo tỷ lệ.
026|blocked_review|ambiguous_dash,project_breakdown,review_trace_gap|S|Danh sách dự án và vốn đầu tư CII chưa trả do dấu gạch mơ hồ. Cần audit source/ô bị chặn trước khi sửa parser hoặc mặc định dấu gạch thành 0.
027|clarification_needs_audit|period_comparison,clarification_quality,coverage_semantics|D|R2 được gắn exact nhưng hỏi margin SSI hiện tại so với cuối 2025 vẫn trả nhiều tọa độ. Không hiển thị ngày hiện tại được chọn hoặc những cột đang mâu thuẫn.
028|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Hỏi top 5 dư nợ margin Q2/2026 nhưng báo chưa có corpus. Thiếu coverage kỳ/issuer cần được audit; không có bằng chứng đúng tài chính để chấm lỗi số.
029|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi CTCK có margin/vốn chủ cao nhất nhưng yêu cầu ticker; thiếu truy vấn toàn tập và tính tỷ lệ trước xếp hạng.
030|unresolved_insufficient|multi_entity,holdings_intersection,coverage_retrieval|S|Đã nêu VIX/SHS/SSI/HCM nhưng R1/R2 không tìm ô đủ điều kiện để đếm cổ phiếu cùng nắm giữ. Cần audit holdings theo issuer, đối tượng được đầu tư và thời điểm.
031|unresolved_insufficient|reverse_relationship,aggregation,coverage_retrieval|S|Hỏi CTCK nắm VPB và tổng giá trị; không có operand đủ điều kiện. Cần phân biệt VPB là đối tượng đầu tư với issuer của nguồn dữ liệu.
032|clarification_needs_audit|multi_period,holdings_change,clarification_quality|D|Đã chỉ rõ cuối 2025 và Q1/2026 nhưng vẫn yêu cầu khoản mục/cột/kỳ chung chung. Chưa so sánh holdings; thay đổi giá trị cũng không tự chứng minh mua/bán nếu thiếu điều chỉnh giá và giao dịch.
033|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Hỏi CTCK lãi FVTPL cao nhất năm 2025, kết quả no_eligible_cells. Cần audit universe và metric lãi đã thực hiện/chưa thực hiện theo định nghĩa báo cáo.
034|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi tỷ lệ chi phí lãi vay/doanh thu môi giới lớn nhất toàn nhóm CTCK nhưng bị yêu cầu ticker.
035|clarification_needs_audit|period_comparison,ratio,clarification_quality|D|Hỏi tăng thu nhập margin so với dư nợ và suy ra lợi suất bình quân SSI; trả nhiều tọa độ. Kỳ so sánh chưa được nêu nên làm rõ kỳ có thể hợp lý, nhưng mẫu hiện tại không nêu lựa chọn cụ thể và không xác định số dư bình quân.
036|unresolved_insufficient|holdings_breakdown,ranking,coverage_retrieval|S|R1/R2 không hoàn thành tỷ trọng danh mục SHS và thay đổi giá trị hợp lý. Cần audit bảng danh mục đủ chi tiết, không đánh đồng thiếu retrieval với không công bố.
037|clarification_needs_audit|ranking,relationship_list,clarification_quality|D|Hỏi 10 khách hàng/nhóm khách hàng TCB lớn nhất được thuyết minh nhưng nhận nhiều tọa độ. Chưa thực hiện top-k; danh tính có công bố hay không vẫn cần source audit.
038|universe_misclassified|universe_ranking,multi_obligation,entity_model|D|Hỏi ngân hàng lớn nhất theo dư nợ BĐS tuyệt đối và theo tỷ trọng; trả thiếu ticker, bỏ hai phép ranking khác nhau.
039|unresolved_insufficient|multi_entity,multi_period,coverage_retrieval|S|Nêu đủ TCB/MBB/VPB/HDB và hai năm nhưng báo chưa có corpus. Cần audit coverage theo từng issuer/kỳ thay vì trả thiếu dữ liệu chung cho cả nhóm.
040|universe_misclassified|universe_ranking,entity_model,period_comparison|D|Hỏi nợ nhóm 2 tăng nhanh nhất năm 2025 trong ngân hàng nhưng yêu cầu ticker.
041|clarification_needs_audit|credit_transition,clarification_quality|D|Hỏi lượng chuyển nhóm 2 sang nhóm 3–5 VPB nhưng trả nhiều tọa độ. Đây là yêu cầu dòng chuyển nhóm, không thể lấy hiệu hai số dư để thay thế; còn cần audit thuyết minh chuyển nhóm.
042|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi ngân hàng có bao phủ nợ xấu thấp nhất nhưng yêu cầu ticker.
043|blocked_review|ambiguous_dash,credit_breakdown,review_trace_gap|S|Không phân tích BID theo nhóm nợ và ngành vì gặp dấu gạch. Không có candidate evidence bị chặn trong snapshot để xác minh guard đúng hay retrieval sai.
044|clarification_needs_audit|collateral_relationship,clarification_quality|D|Hỏi các khoản vay TCB theo tài sản bảo đảm; trả mẫu nhiều giá trị. Không liệt kê hay nối khoản vay-tài sản bảo đảm và không nêu đúng slot còn thiếu.
045|universe_misclassified|universe_ranking,entity_model,aggregation|D|Hỏi tỷ trọng gộp xây dựng+BĐS cao nhất trong ngân hàng nhưng yêu cầu ticker.
046|clarification_needs_audit|driver_decomposition,clarification_quality|D|Hỏi động lực tăng thu nhập lãi thuần MBB; chưa xác định kỳ, các thành phần và mô hình phân rã, chỉ trả nhiều tọa độ.
047|blocked_review|ambiguous_dash,period_comparison,recurrence_classification,review_trace_gap|S|Không xác định nguồn thu ngoài lãi VCB tăng mạnh 2025 hoặc tính lặp lại; guard dấu gạch cần kiểm tra ô nguồn trước khi coi là lỗi parser.
048|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi lãi dự thu/tổng thu nhập lãi cao nhất trong ngân hàng; yêu cầu ticker thay vì thực hiện ranking tỷ lệ.
049|universe_misclassified|universe_ranking,entity_model,multi_obligation|D|Hỏi ngân hàng nắm trái phiếu DN lớn nhất và phần BĐS; yêu cầu ticker, chưa đáp ứng ranking và breakdown.
050|universe_misclassified|universe_relationship,entity_model,relationship_intersection|D|Hỏi các ngân hàng cùng tiếp xúc một tập đoàn BĐS qua phải thu/cho vay/đầu tư; yêu cầu ticker thay cho truy vấn discovery trên tập thực thể.
051|clarification_needs_audit|maturity_schedule,clarification_quality|D|Hỏi các khoản NVL đáo hạn 12 tháng tới và từng giá trị; nhận nhiều tọa độ. Không xác định ngày neo hoặc dựng lịch đáo hạn; cần audit công bố chi tiết.
052|clarification_needs_audit|collateral_relationship,ranking,clarification_quality|D|Hỏi tài sản bảo đảm của các khoản vay lớn NVL; nhận nhiều tọa độ. Chưa xếp hạng khoản vay hoặc nối tài sản/dự án/cổ phần.
053|blocked_review|ambiguous_dash,project_breakdown,review_trace_gap|S|Không trả số người mua trả trước VHM và dự án đóng góp do dấu gạch mơ hồ; cần audit bảng/cell và coverage dự án.
054|clarification_needs_audit|project_relationship,recognition_schedule,clarification_quality|D|Hỏi doanh thu chưa thực hiện VHM theo dự án và lịch ghi nhận; trả nhiều tọa độ, không chỉ ra kỳ hoặc dự án cần làm rõ.
055|unresolved_insufficient|collateral_relationship,coverage_retrieval,coverage_semantics|S|R2 được gắn exact cho VIC nhưng không có bằng chứng định tính về thế chấp VHM/VRE/công ty con. Không được diễn giải insufficient thành không có tài sản bảo đảm dạng này.
056|unresolved_insufficient|guarantee_relationship,coverage_retrieval,coverage_semantics|S|R2 exact nhưng không có bằng chứng bảo lãnh VIC cho công ty con. Cần audit thuyết minh cam kết/nghĩa vụ trước khi kết luận thiếu công bố.
057|unresolved_insufficient|multi_entity,relationship_intersection,coverage_retrieval|S|Không tìm evidence nối CFO âm công ty con VIC với tài trợ từ tập đoàn. Cần nguồn riêng công ty con và loại bỏ giao dịch hợp nhất khi tổng hợp.
058|unresolved_insufficient|investment_relationship,loss_filter,coverage_retrieval|S|R2 exact nhưng không có evidence các khoản CII đầu tư bị lỗ. Cần audit BOT/dự án/liên kết và cách xác định lỗ.
059|clarification_needs_audit|project_breakdown,multi_obligation,clarification_quality|D|Hỏi vốn đầu tư, giải ngân và nghĩa vụ còn lại từng dự án CII; nhận nhiều tọa độ. Không thể thay câu hỏi nhiều dự án bằng yêu cầu chọn một ô.
060|unresolved_insufficient|universe_ranking,ratio,coverage_retrieval|S|Không tìm ô đủ điều kiện cho tồn kho lớn nhất nhóm BĐS HOSE và tỷ lệ dở dang. Cần universe/coverage và mẫu số đầy đủ.
061|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi người mua trả trước/doanh thu cao nhất trong doanh nghiệp; trả thiếu ticker.
062|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Không tìm ô đủ điều kiện để so khoản phải thu hợp tác kinh doanh/BCC lớn nhất nhóm BĐS. Cần ontology BCC và coverage toàn tập.
063|incomplete_analysis|ranking,relationship_quality,extract_only,validator_useful|D|Hỏi đối tác phải thu lớn nhất MSN và có liên quan không; trả bảng giao dịch Techcombank gồm dòng vay/cho vay/thu lãi, chưa chọn số dư phải thu lớn nhất. Validator phát hiện operation_incomplete/ranking và hạ partial.
064|unresolved_insufficient|universe_ranking,ratio,coverage_retrieval|S|Không tìm ô cho tỷ lệ phải thu khác/tổng tài sản cao nhất HOSE. Không có bảng coverage các doanh nghiệp đã xét.
065|clarification_needs_audit|relationship_intersection,clarification_quality|D|Hỏi cùng đối tác VIC xuất hiện qua phải thu/cho vay/đặt cọc/tạm ứng/hợp tác đầu tư; nhận nhiều tọa độ. Chưa nối thực thể hoặc giao tập quan hệ.
066|incomplete_analysis|relationship_intersection,semantic_validator_gap,extract_only|D|Trích bảng phải thu bên liên quan VIC Q1/2026 nhưng không tìm đối tác đồng thời khách hàng, nhà cung cấp, bên vay, bên liên quan. Validator passed vì operation=lookup, required_concepts chỉ related_parties.
067|incomplete_analysis|threshold_filter,period_comparison,semantic_validator_gap,extract_only|D|Hỏi giao dịch BID tăng trên 50% năm 2025; trả nguyên bảng thù lao mà không tính tăng trưởng/lọc ngưỡng. Validator passed với lookup, khác Q024 cùng bảng đã bắt được yêu cầu so sánh.
068|unresolved_insufficient|universe_ranking,period_comparison,coverage_retrieval|S|Không có corpus cho yêu cầu so tăng phải thu bên liên quan với tăng doanh thu liên quan. Cần coverage nhiều doanh nghiệp/hai kỳ và định nghĩa tăng mạnh nhất.
069|clarification_needs_audit|collateral_relationship,clarification_quality|D|Hỏi bảo đảm/bảo lãnh của khoản phải thu lớn VHM; trả nhiều tọa độ. Chưa nối đối tác-khoản phải thu-tài sản bảo đảm.
070|clarification_needs_audit|receivable_quality,relationship_intersection,clarification_quality|D|Hỏi khoản VHM quá hạn nhưng chưa dự phòng; nhận nhiều tọa độ. Chưa lọc giao hai điều kiện và không phân biệt không có công bố với không trích dự phòng.
071|unresolved_insufficient|universe_ranking,coverage_retrieval|S|Hỏi phải trả bên liên quan lớn nhất HOSE nhưng qualitative_no_evidence; chưa audit universe và thuyết minh các issuer.
072|unresolved_insufficient|universe_relationship,relationship_intersection,coverage_retrieval|S|Hỏi bên liên quan vừa cho vay vừa mua tài sản/nhận dự án, báo chưa có corpus. Đây là tìm mô thức quan hệ; thiếu một ticker không mặc nhiên làm câu hỏi vô nghĩa.
073|clarification_needs_audit|profit_quality,clarification_quality|D|Đã nêu VIC năm 2025 nhưng vẫn hỏi khoản mục/cột/kỳ chung chung. Phân loại cốt lõi/bất thường có thể cần làm rõ định nghĩa, nhưng thông báo không hỏi đúng định nghĩa này.
074|universe_misclassified|universe_screening,entity_model|D|Hỏi doanh nghiệp lợi nhuận tăng mạnh nhưng CFO âm năm 2025; yêu cầu ticker, không thực hiện lọc toàn tập.
075|blocked_review|ambiguous_dash,profit_breakdown,review_trace_gap|S|Không phân rã lợi nhuận VHM bàn giao BĐS/chuyển nhượng đầu tư vì guard dấu gạch. Chưa audit source nên không kết luận chặn sai.
076|partial_relevant_evidence|extract_only,useful_counterexample|D|Bảng MSN 2025 có đúng dòng phần lợi nhuận của công ty liên kết theo Techcombank/Cholimex/Vissan và tổng, đúng chủ đề. Nhãn partial thận trọng; thiếu tổng hợp trực tiếp nhưng đây là evidence hữu ích, không nên gộp thành trả sai như các partial lệch yêu cầu.
077|blocked_review|ambiguous_dash,driver_decomposition,review_trace_gap|S|Không phân rã tăng lợi nhuận HPG theo giá/sản lượng/biên/chi phí. Guard dấu gạch và R1 exact không chứng minh nguồn đủ cho phân tích; cần audit operands.
078|unresolved_insufficient|universe_ranking,cash_flow_bridge,coverage_retrieval|S|R1/R2 không hoàn thành xếp hạng chênh LNST-CFO HOSE; cần chuẩn hóa dấu, kỳ và universe trước khi audit kết quả.
079|universe_misclassified|universe_screening,multi_period,entity_model|D|Hỏi doanh nghiệp CFO âm liên tục 3 năm nhưng LNST dương; yêu cầu ticker, bỏ điều kiện chuỗi kỳ/toàn tập.
080|blocked_review|ambiguous_dash,education_misrouting,review_trace_gap|S|Chỉ định nghĩa CFO và thông báo cần kiểm tra dữ liệu; không bridge vốn lưu động VHM. Định nghĩa được gắn verified là giáo dục, không phải bằng chứng số tài chính.
081|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi tỷ trọng thu nhập tài chính/LNTT cao nhất nhưng yêu cầu ticker.
082|unresolved_insufficient|universe_screening,coverage_retrieval|S|Báo chưa có corpus cho doanh nghiệp có hoàn nhập dự phòng đáng kể 2025. Cần định nghĩa ngưỡng đáng kể và coverage thuyết minh toàn tập.
083|answer_mismatch|false_full,period_comparison,multi_obligation|D|Hỏi thành phần làm tồn kho HPG tăng; chỉ trả dở dang và thành phẩm tại 31/03/2026, không nguyên vật liệu, kỳ gốc hay delta. Số dư lớn hơn không chứng minh đóng góp tăng lớn hơn.
084|blocked_review|ambiguous_dash,ratio,period_comparison,review_trace_gap|S|Không tính số ngày tồn kho HPG 2025/2024 do dấu gạch. Cần audit tồn kho đầu-cuối kỳ/giá vốn và công thức; chưa biết ô bị chặn có liên quan thật không.
085|universe_misclassified|universe_ranking,entity_model,period_comparison|D|Hỏi tồn kho tăng nhanh hơn doanh thu lớn nhất trong doanh nghiệp; yêu cầu ticker.
086|answer_mismatch|false_full,period_selection,multi_obligation|D|Hỏi lợi thế thương mại MSN hiện tại và thương vụ; trả Giá trị còn lại/Số dư đầu kỳ 01/01/2026 từ bảng đến 31/03/2026. Không có số cuối kỳ hoặc breakdown thương vụ.
087|unresolved_insufficient|universe_ranking,coverage_retrieval|S|R1/R2 không tìm ô đủ điều kiện cho tài sản dở dang dài hạn lớn nhất HOSE. Cần coverage theo ticker và ontology mục tài sản.
088|clarification_needs_audit|project_breakdown,multi_obligation,clarification_quality|D|Hỏi dự án XDCB HPG và vốn đã đầu tư/cam kết còn lại; nhận nhiều tọa độ. Nhiều dự án là dạng kết quả cần trả, chưa đủ để kết luận câu hỏi mơ hồ.
089|unresolved_insufficient|universe_ranking,coverage_retrieval|S|R1/R2 không hoàn thành CAPEX lớn nhất năm 2025. Cần thống nhất CAPEX theo CFO đầu tư/tăng tài sản và coverage toàn tập.
090|universe_misclassified|universe_ranking,entity_model,ratio|D|Hỏi tỷ lệ tài sản thế chấp/tổng tài sản lớn nhất; yêu cầu ticker.
091|universe_misclassified|universe_relationship,entity_model,aggregation|D|Hỏi ngân hàng cùng tài trợ một DN BĐS và tổng dư nợ được công bố; trả thiếu ticker, chưa tìm nhóm quan hệ hoặc hỏi đúng tập đoàn nếu muốn thu hẹp.
092|valid_clarification_wrong_slot|clarification_quality,entity_model|D|Câu hỏi nói một dự án cụ thể nhưng không nêu tên; làm rõ thực thể là hợp lý. Tuy nhiên hệ thống yêu cầu mã cổ phiếu thay vì tên dự án/chủ đầu tư và gắn out_of_scope, nên không nên tính như một câu ranking toàn ngành bị lỗi.
093|incomplete_analysis|multi_entity,relationship_intersection,semantic_validator_gap,extract_only|D|Hỏi giao dịch VIC/VHM/VRE với cùng bên liên quan năm 2025; evidence chỉ một bảng của VIC. Không có nguồn VHM/VRE hay phép nối; validator vẫn passed lookup.
094|universe_misclassified|universe_relationship,relationship_chain,entity_model|D|Hỏi mô thức CTCK cùng nắm cổ phiếu và ngân hàng cùng hệ sinh thái cho vay; trả thiếu ticker, không biểu diễn quan hệ nhiều bước trên universe.
095|unresolved_insufficient|relationship_chain,coverage_retrieval,coverage_semantics|S|NVL → công ty con → dự án → ngân hàng → tài sản bảo đảm → trái chủ không được dựng; R3 unavailable, R2 exact nhưng không có evidence định tính. Chưa thể kết luận graph không có dữ liệu vì R3 không được attempt.
096|incomplete_analysis|wrong_relation_direction,relationship_chain,semantic_validator_gap,extract_only|D|Hỏi TCB → bên vay → ngành → tài sản bảo đảm → bên liên quan; trả bảng tiền gửi có kỳ hạn của bên liên quan. Tiền gửi không chứng minh quan hệ cho vay; validator passed lookup chỉ related_parties.
097|unresolved_insufficient|relationship_intersection,coverage_retrieval,intent_decomposition|S|Hỏi mô thức doanh nghiệp có ngân hàng A, trái chủ B, thế chấp và cổ đông B; R1 corporate-action/R2 không có corpus. Chưa chứng minh A/B được nhận là biến logic đúng; cần inspect planner/IR và corpus.
098|answer_mismatch|false_full,relationship_intersection,completeness,period_missing|D|Yêu cầu tất cả đối tác VIC có ít nhất hai loại quan hệ; trả một tổng phải thu chuyển nhượng BĐS, không đối tác/quan hệ thứ hai/tính đầy đủ. Claim period rỗng dù verified; evidence là cột Số đầu kỳ.
""".strip()

def build():
    records = []
    for line in ANNOTATIONS.splitlines():
        number, assessment, groups, level, observation = line.split("|", 4)
        case_id = "Q" + number
        baseline_path = SOURCE / f"{case_id}.json"
        q = json.loads(baseline_path.read_text(encoding="utf-8-sig"))
        body = q["snapshot"]["body"]
        answer = body["answer"]
        records.append({
            "id": case_id,
            "source": f"../investor_diagnostics_20260912_full/{case_id}.json",
            "question": q["question"],
            "status": answer["state"],
            "degradation": answer.get("degradation"),
            "assessment": assessment,
            "issue_groups": groups.split(","),
            "review_level": "direct_semantic_observation" if level == "D" else "source_audit_still_required",
            "observation_vi": observation,
            "financial_truth": "not_graded_against_original_source",
            "answer_text": answer["text"],
            "evidence_count": len(body.get("evidence", [])),
            "attempted_routes": answer.get("routing", {}).get("attempted_routes", []),
            "coverage_qualified_routes": answer.get("routing", {}).get("coverage_qualified_routes", []),
            "semantic_validation": answer.get("routing", {}).get("semantic_validation"),
        })
    assert len(records) == 98
    assert {r["id"] for r in records} == {f"Q{i:03d}" for i in range(1, 99)}
    payload = {
        "review_title": "Rà soát ngữ nghĩa độc lập đủ 98 câu đợt 1",
        "review_date": "2026-09-12",
        "method": "Đọc đủ question và answer.text của 98 JSON; đọc claims/evidence/routing ở các ca có nội dung hoặc tín hiệu cần kiểm tra. Đây không phải chấm gold tài chính; chưa đối chiếu toàn bộ PDF gốc.",
        "review_level_legend": {
            "direct_semantic_observation": "Nhận xét có thể chứng minh trực tiếp từ câu hỏi, câu trả lời và metadata trong baseline; không xác nhận độ đúng của số tài chính.",
            "source_audit_still_required": "Pipeline từ chối/chặn; chưa đủ bằng chứng phân biệt thiếu công bố, thiếu corpus, retrieval thất bại hoặc guard chặn đúng/sai.",
        },
        "systemic_observation": "Semantic planner request_error ở 98/98. Mọi ca chạy trong trạng thái fallback; không phải 98 phép thử planner khỏe độc lập.",
        "status_counts": dict(Counter(r["status"] for r in records)),
        "assessment_counts": dict(Counter(r["assessment"] for r in records)),
        "review_level_counts": dict(Counter(r["review_level"] for r in records)),
        "records": records,
    }
    (DEST / "run1_review.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload

if __name__ == "__main__":
    result = build()
    print(json.dumps({k: result[k] for k in ("status_counts", "assessment_counts", "review_level_counts")}, ensure_ascii=False, indent=2))
