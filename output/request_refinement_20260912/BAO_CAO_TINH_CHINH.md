# Tinh chỉnh luồng yêu cầu và kiểm tra câu trả lời

Ngày 12/09/2026. Phạm vi: sửa năm module chatbot, thêm kiểm thử hồi quy và kiểm chứng bằng API của chatbot local. Không thay database, không dựng graph mới, không thay model, không sửa Trading Agent. Những thay đổi có sẵn trước lượt này được giữ nguyên.

## Những thay đổi đã thực hiện

### Giữ phạm vi doanh nghiệp, tách khỏi độ phủ dữ liệu

Giữ các mã được viết rõ như SHS trong danh sách yêu cầu, kể cả khi corpus chưa có báo cáo. Đây là ứng viên mã do người dùng nêu, không phải xác nhận công ty có dữ liệu. Loại tên sàn và các viết tắt chỉ tiêu thông dụng khỏi danh sách doanh nghiệp. Điều kiện nhận ứng viên giới hạn theo vị trí/ngữ cảnh để câu tiếp nối viết hoa không bị biến thành ticker.

Nếu planner bỏ một doanh nghiệp, phần thiếu vẫn tồn tại trong nghĩa vụ chuẩn hóa. Nếu câu hỏi yêu cầu hai doanh nghiệp nhưng chỉ có bằng chứng cho một doanh nghiệp, bộ kiểm tra không cho trạng thái đầy đủ và nêu mã còn thiếu.

Giới hạn: chưa thay thế bằng một danh mục doanh nghiệp toàn thị trường độc lập; nhận mã chưa có corpus vẫn là nhận ứng viên cần kiểm chứng. “Các doanh nghiệp HOSE” chưa được mở rộng thành tập đầy đủ để xếp hạng.

### Giữ kỳ của từng phần yêu cầu

Nhận cả năm độc lập lẫn quý trong cùng một câu. Các lookup có kỳ riêng giữ đúng kỳ đó; phép tính hai kỳ vẫn giữ hai đầu vào. Ngày công bố/cutoff không được dùng thay ngày quan sát. Các kiểm thử tiếp nối về quý và lũy kế vẫn chạy qua.

“Mới nhất” không bị ép thành năm được nhắc bên cạnh. Khi chưa chứng minh được kỳ mới nhất, hệ thống nêu phần chưa xác minh. Không tự gắn dữ liệu quý I/2026 thành dữ liệu hiện tại trên thị trường. Lookup năm cụ thể vẫn có thể giữ được phần riêng nếu nghĩa vụ mới nhất đã được biểu diễn riêng.

### Không dùng một chỉ tiêu để thay cho một phân tích khác

Planner được cung cấp danh sách metric ID từ registry đang dùng bởi executor; ví dụ trong prompt dùng `net_revenue`. Ranh giới chuẩn hóa kiểm tra concept dựa trên các registry hiện có và bổ sung ánh xạ `margin_lending_balance → margin_lending`.

Concept chưa hỗ trợ không được tự rút thành một metric tình cờ xuất hiện trong câu. Phân tích nguyên nhân và yêu cầu chuỗi quan hệ chưa được hỗ trợ đầy đủ phải giữ lý do thiếu năng lực. Quy tắc áp dụng cả ở luồng dự phòng cho các mẫu nguyên nhân đã kiểm chứng, không chỉ khi model trả đúng concept.

Giới hạn: đây là guard và ánh xạ dựa trên năng lực hiện có, chưa phải hỗ trợ toàn bộ mọi cách diễn đạt nguyên nhân/multi-hop. Không mở rộng predicate hoặc nối các engine mới trong lượt này.

### Kiểm tra đầy đủ và đúng đối tượng

- Hai quan sát bất kỳ không còn tự chứng minh một `breakdown` đầy đủ. Cần các thành phần đã khai báo được đáp ứng, hoặc tín hiệu đầy đủ từ bước nguồn. Có kiểm thử đối chứng để phân rã đúng thành phần vẫn được chấp nhận.
- Claim của một yêu cầu chưa được chuẩn hóa đủ không được dùng để xuất bản một câu trả lời thay thế có nghĩa hẹp hơn.
- Với câu đối tác phải thu rồi hỏi bên liên quan, bảng bên liên quan chung không được coi là bằng chứng về một đối tác chưa xác định. Có kiểm thử riêng cho fallback deterministic.
- Câu yêu cầu chuỗi TCB → khách hàng vay → ngành → tài sản bảo đảm không được rút về một bảng tiền gửi của bên liên quan.
- Câu trả lời `partial` nêu chưa hoàn tất trong chính văn bản; tránh lặp tiền tố khi qua nhiều lần kiểm tra.

Giới hạn: chưa bổ sung engine tính phụ thuộc giữa mọi loại nghĩa vụ hoặc mọi loại quan hệ; những ca thiếu liên kết đối tượng hiện được từ chối thay vì suy đoán.

### Hiển thị yêu cầu làm rõ

Trong chế độ planner chính, khi model yêu cầu làm rõ, service xuất bản `clarify` và câu hỏi làm rõ, không chạy tiếp truy xuất rồi biến nó thành “chưa có nguồn”. Chế độ shadow và lựa chọn capability tường minh giữ hành vi riêng đã có kiểm thử.

## Kiểm chứng

Vòng xác nhận cuối đã hoàn tất **13/13 câu: 2 full, 8 insufficient, 3 out_of_scope**. Có 11 lần planner được chọn, 1 request_timeout và 1 unresolved_entity chuyển sang dự phòng. Không có HTTP 429 trong vòng này. Không lấy trạng thái full làm nhãn đúng/sai tài chính độc lập.

| Ca | Trước | Sau ở vòng cuối | Bằng chứng chính |
|---|---|---|---|
| Q004: bốn công ty gồm SHS | Insufficient; SHS bị bỏ | Insufficient | Input planner giữ SHS; lần cuối model timeout, nên khả năng trả lời vẫn chưa được xác nhận. |
| Q006: VIX cuối 2025 và quý I/2026 | Insufficient; hai kỳ bị gộp | Insufficient | Hai lookup giữ 2025-12-31 và 2026-03-31; nghĩa vụ so sánh giữ cả hai. |
| Q037: đối tác phải thu MSN rồi hỏi bên liên quan | Partial, đưa bảng bên liên quan chung | Insufficient | Không xuất bảng thay thế cho một đối tác chưa xác định. |
| Q051: nguyên nhân tăng lợi nhuận HPG | Insufficient; probe riêng từng false-full | Out of scope | Model nhận đây là nghiên cứu; probe kế hoạch cũ cũng bị validator chặn sau sửa. |
| Q065: đóng góp công ty con MSN | Partial, đưa cơ cấu sở hữu | Out of scope | Không coi bảng sở hữu là phân tích đóng góp. |
| Q069: doanh nghiệp HOSE | Insufficient; HOSE thành entity | Insufficient | HOSE không còn là ticker doanh nghiệp; tập thị trường chưa được thực thi. |
| Q071: doanh nghiệp A/B | Insufficient | Insufficient | Model trả entity không hợp lệ; fallback vẫn là giới hạn còn tồn tại. |
| Q077: chuỗi khách hàng vay TCB | Partial, đưa bảng tiền gửi | Out of scope | Không dùng bảng tiền gửi để dựng chuỗi tín dụng. |
| Q080: tiền/tương đương tiền VNM | Đối chứng bổ sung | Full | Có số liệu và bằng chứng. |
| Q081: tăng trưởng doanh thu DGW | Đối chứng bổ sung | Full | Hai kỳ 2025/2024, đơn vị VND, hai evidence ID, công thức khớp. |
| Q082: tổng tài sản HPG | Đối chứng bổ sung | Insufficient | Vẫn chưa có dữ liệu đủ điều kiện trên đường thực thi này. |

Phép DGW trả 26.631.545.770.247 và 22.078.832.142.166 VND, tính ra khoảng **20,6203%**. Đã kiểm tra lại phép tính từ operands và liên kết bằng chứng; chưa đọc lại PDF gốc của hai số trong lượt này.

Q070 và Q071 từng trả clarify trong vòng model thật trung gian. Sau khi thêm danh mục metric chuẩn vào prompt, vòng cuối không trả clarify cho hai câu đó. Điều này cho thấy output model vẫn biến động; sửa service bảo đảm **khi model có yêu cầu làm rõ hợp lệ thì yêu cầu đó được giữ**, chưa bảo đảm mọi câu mơ hồ đều được model nhận diện đúng. Unit test kiểm tra đường này độc lập với biến động model.

Các lớp kiểm chứng được tách riêng:

1. Toàn bộ test `ai_chat` trên cấu hình SQLite: **491 test, đạt, 2 test bỏ qua theo cấu hình**. SQLite không kiểm chứng đầy đủ các ràng buộc và hành vi đồng thời của PostgreSQL; không gọi đây là CI toàn hệ thống.
2. Kiểm tra hợp đồng API: 14 schema, 5 manifest P0, 1 skill catalog hợp lệ. `git diff --check` cho các file tracked được sửa không phát hiện lỗi whitespace.
3. Phát lại 73 semantic plan lưu được từ bộ 79 câu cũ qua bước chuẩn hóa mới; đây là replay đầu ra model, không phải 73 lần gọi model mới và không phải bộ gold tài chính.
4. Probe âm tính HPG: dùng cùng kế hoạch cũ, hai giá trị giả lập chi phí 100 và 80. Trước đây biên validator trả full; sau sửa trả insufficient và không giữ claim thay thế. Probe không phải số liệu thật, không kiểm chứng riêng source admission/claim binding.
5. Các vòng HTTP: lượt đầu ở cổng 8010 bị chặn kết nối provider nên kiểm chứng dự phòng; lượt 8011 có model thật dùng bản trung gian; vòng xác nhận cuối ở cổng 8008 dùng bản cuối, cũng là backend phục vụ chatbot tại 5177. Mỗi câu một hội thoại mới, `known_as_of=null`; giữ mọi lần thử riêng, không ghi đè output cũ.

Hai đối chứng chính là tiền/tương đương tiền VNM và tăng trưởng doanh thu DGW. Câu tổng tài sản HPG cũng được giữ như một đối chứng thực tế còn có thể thiếu nguồn đủ điều kiện; không ép tất cả ca đối chứng thành full.

Đã lưu và xuất **39 turn của ba vòng HTTP** bằng transaction chỉ đọc, không thiếu turn so với trace. Bản cuối đang phục vụ chatbot tại `http://127.0.0.1:5177/ai` qua backend cổng 8008. Đối chiếu hash xác nhận chỉ năm module đã nêu thay đổi và một file test mới; **162 file Trading Agent giữ nguyên**. Không commit trong lượt này.

## Những việc chưa được giải quyết

- Chưa bổ sung dữ liệu SHS hoặc kỳ mới sau quý I/2026 cho nhóm corpus đã kiểm kê.
- Chưa đối chiếu lại PDF gốc để giải quyết chênh lệch nội bộ 200 tỷ đồng của bảng SSI. Không tự sửa số và chưa có bộ đối soát phương trình bảng tổng quát trong pipeline ingest.
- Chưa thực thi xếp hạng toàn thị trường, phân rã đóng góp lợi nhuận công ty con hoặc chuỗi quan hệ tín dụng nhiều bước. Với các câu này, kết quả đúng kỳ vọng trước mắt là nêu giới hạn/làm rõ, không đưa một bảng gần nghĩa thay thế.
- Chưa triển khai chính sách retry/backoff provider trong sản phẩm. Công cụ test chạy tuần tự và nghỉ 10 giây giữa câu; lỗi timeout của model vẫn có thể khiến sản phẩm dùng dự phòng.
- Chưa chấm đúng/sai độc lập từng số ở tất cả các output. Các phép tính có thể kiểm chứng lại từ operand; nguồn PDF của mọi câu chưa được đọc lại trong lượt này.

Hướng tiếp theo là hoàn thiện một nhóm chỉ tiêu từ trang PDF tới kết quả, sau khi xử lý mâu thuẫn nguồn. Không dùng số câu bị từ chối giảm đi làm tiêu chí duy nhất: phải kiểm tra giữ nghĩa, đúng số, đúng kỳ, bằng chứng và phần thiếu.

## Tệp bàn giao

- [Output xác nhận cuối](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/OUTPUT_SAU_TINH_CHINH.md).
- [So sánh trước/sau và trace đã trích](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/comparison.json).
- [Patch riêng lượt này](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/changes_this_turn.patch).
- [Kiểm thử hồi quy bổ sung](D:/VSCode/AICHAT_STOCK/backend/ai_chat/tests_request_refinement.py).
- [Log toàn bộ test chatbot](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/tests_ai_chat_final.log).
- [Probe sau sửa](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/validator_probe_after.json).
- [Replay kế hoạch cũ](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/normalization_replay.json).
- [Đối chiếu mã nguồn và Trading Agent](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/source_verification.json).
- [Bản xuất 39 turn HTTP](D:/VSCode/AICHAT_STOCK/output/request_refinement_20260912/backend_turns.json).
