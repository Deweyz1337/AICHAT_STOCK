# Bàn giao nền R4 độc lập với lựa chọn model

Ngày 11/10/2026, Asia/Saigon. Phần nền R4 đã được triển khai và kết thúc vòng kiểm trong phạm vi được giao. Trạng thái bàn giao là **IMPLEMENTED_WITH_DECLARED_VERIFICATION_LIMITS**: chuẩn bị nguồn nhiều mục tiêu, giao diện riêng, bảo toàn dữ liệu v1 và công cụ đánh giá offline đã có; nguồn sống trả HTTP 503, bốn ca Redis chưa chạy và chất lượng model chưa được nghiệm thu.

Codex điều phối ba agent **Luna/max** phụ trách coding và viết test. Tích hợp PostgreSQL có **170 ca đạt và 4 ca bỏ qua vì Redis chưa sẵn sàng**; hồi quy Chat/R3 thuần đạt **119/119**. Giao diện mới đã kiểm bằng dữ liệu tổng hợp. Nghiệm thu toàn bộ R4, model thật và vận hành sản xuất còn cần quyết định và kiểm tiếp theo.

## Các phần đã triển khai

| Thành phần | Kết quả dùng được |
|---|---|
| Chuẩn bị nguồn v2 | Chọn 1–3 mục tiêu trong danh mục năm chỉ tiêu, cho 1–2 doanh nghiệp. Mỗi mục tiêu và doanh nghiệp có yêu cầu giá trị và trích đoạn riêng; tối đa 12 yêu cầu bằng chứng. |
| Compiler nguồn | Máy chủ quyết định kỳ, phạm vi hợp nhất và VND. Không nhận câu hỏi tự do, model, provider, quyền nguồn hoặc chỉ tiêu ngoài danh mục. |
| Lưu và mở lại | Gắn request, hash, policy, thời điểm, bằng chứng và gap vào gói. Đảo thứ tự lựa chọn hoặc đổi mã request vận chuyển không làm đổi hash ngữ nghĩa. Cùng key và nội dung được replay; cùng key với nội dung khác bị chặn. |
| Giao diện riêng | Chọn nhiều mục tiêu, xem trạng thái và gap theo từng mục tiêu × doanh nghiệp, xem nguồn, phục hồi sau reload. Mất phản hồi sau khi server lưu có thể retry đúng key/hash; đọc bị từ chối thì nội dung cũ được xóa. |
| Đánh giá offline | So kết quả có cấu trúc với đáp án có nguồn: binding gói, mục tiêu, doanh nghiệp, kỳ, ngày giới hạn dữ liệu, giá trị, đơn vị, ngữ nghĩa, citation và nghĩa vụ thiếu. |
| Checkpoint | Ghi hash trước/sau của 16 đường dẫn thuộc phạm vi, so 1.356 tệp ngoài quyền sửa. Inventory baseline ban đầu có 1.360 tệp, trong đó bốn đường dẫn trùng nhóm được phép sửa. Công cụ kiểm chỉ đối chiếu; không có rollback tự động. |

Danh mục gồm cổ tức đã trả, tiền trả nợ vay, dư nợ cho vay ký quỹ, doanh thu thuần và tổng tài sản. Ba mục tiêu dòng tiền/doanh thu dùng năm lịch đầy đủ; ký quỹ và tổng tài sản dùng số dư 31/12. Ngày giới hạn dữ liệu không được trước cuối kỳ; ngôn ngữ là tiếng Việt.

Quyền nguồn tiếp tục theo [policy SSI hiện có](D:/VSCode/AICHAT_STOCK/output/r4_live_20261008/source_policy.json). Giới hạn hai doanh nghiệp trong hợp đồng không cấp quyền vào doanh nghiệp thứ hai. Giao diện hiện vẫn gửi SSI năm 2025; các ca hai doanh nghiệp đã kiểm bằng dữ liệu tổng hợp. Corpus và nguồn được phép giữ nguyên.

Giới hạn hiện hữu được giữ: 60 giây chuẩn bị, tối đa 32 candidate cho mỗi yêu cầu bằng chứng, 128 bằng chứng/gói, thời hạn tối đa 24 giờ, 20 gói trong 24 giờ cuốn chiếu và JSON tối đa 32 KiB. Save, replay và read tiếp tục kiểm quyền, policy, phiên bản nguồn và hạn sử dụng.

## Phiên bản và model

Hợp đồng mới dùng `research-preparation-request/v2`, snapshot `research-preparation/v2` và response `research-preparation-response/v2`. [Schema v2](D:/VSCode/AICHAT_STOCK/contracts/ai_chat/research/v2/research_preparation.schema.json) và parser giữ tập trường đã chốt. V2 từ chối trường JSON trùng lặp, kể cả schema bị lặp để che phiên bản.

V1 giữ nguyên JSON, hash và nội dung render; giới hạn vẫn bốn yêu cầu bằng chứng. Năm manifest thật ngày 08/10 được đọc lại bằng code hiện tại và khớp hash trong [đối chiếu seed](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/diagnostic_seed_review.json). History giữ định dạng v1, với nhãn gói v2 bằng tiếng Việt do server tạo. Hành vi parser v1 được bảo toàn.

V2 chỉ đi vào endpoint chuẩn bị nguồn. Nó được chuyển thành `ResearchRequest` cũ ở chỗ lấy nguồn/xét bằng chứng, rồi giữ request v2 gốc trong snapshot. Endpoint tạo job, compiler model và hợp đồng job v1 giữ nguyên. Không có migration mới; card R4 chưa được gắn vào Chat chính.

Kiểm giao diện nguồn tổng hợp lưu hai gói và ghi **0** job, reservation, attempt, checkpoint, outbox, usage, event, artifact, settlement và provider gate. Cấu hình model rỗng, module model không được nạp trong tiến trình nguồn. Đợt này không gọi provider R4 thật, không thử lại quota, không thay trạng thái model đã có và không ghi warehouse. Test model trong suite dùng doubles.

## Kết quả kiểm

| Kiểm tra | Kết quả | Phạm vi và bằng chứng |
|---|---|---|
| Tích hợp R4 trên PostgreSQL riêng | 170 PASS; 4 Redis NOT_RUN | 13 module, 174 ca được liệt kê; 170 đạt, 4 skip, 0 failure/error, 0 ca PostgreSQL bị skip. [Run cuối](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/postgres_runs/468888a8d17044f396dd81953183b334/summary.json). Nguồn/provider doubles nằm trong suite. |
| Hai module mới | Mỗi module 18 ca đạt | Nhiều mục tiêu và evaluator/checkpoint; đã nằm trong 170 ca PostgreSQL, không cộng lần nữa. Lượt SQLite và pure riêng cũng có receipts. |
| Chat/R3 thuần | PASS 119/119 | Không DB/provider hoặc R4 runtime trong suite được chọn. [Kết quả](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/coexistence_summary.json). Đây là hồi quy phần được chọn, không nâng trạng thái nghiệm thu R3 đã bàn giao. |
| Discovery test mới | PASS | Module storage mới bỏ qua an toàn khi app R4 chưa đăng ký. [Receipt](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/new_test_discovery.json). |
| Giao diện tổng hợp | PASS | Chọn 0/4 mục tiêu bị chặn trước POST; mất response sau commit rồi retry đúng key/hash; replay, reload, restore v1, history, denied-read clearing và gap hai doanh nghiệp. [Receipt](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/ui_acceptance_synthetic.json). |
| Gói hiển thị hai doanh nghiệp | PASS trong test tổng hợp | Package domain hợp lệ, roundtrip/schema qua: empty, 0 evidence, 4 yêu cầu và 4 gap. [Gói kiểm](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/ui_controlled_two_entity_package_synthetic.json). |
| Nguồn SSI thật trong vòng này | Lượt đọc lỗi 503; kiểm dương tính NOT_RUN | `dependency_error` từ warehouse chỉ đọc. [Receipt riêng](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/ui_acceptance_real.json). Kết quả tổng hợp không thay thế kiểm nguồn thật. |
| Redis riêng | NOT_RUN, 4 ca skip | Docker Engine pipe không khả dụng; không có Redis riêng để chạy. Bằng chứng Redis ngày 08/10 vẫn là lịch sử. |
| Schema, syntax, Django, migration drift | PASS | V1/v2 request/package/response hợp lệ; Python/JS syntax qua; không drift model/migration. [Coding receipt](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/R4_CODING_QUICK_CHECK_20261011.md), [profile checks](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/profile_checks.json). |
| Model thật, chi phí, độ trễ, chất lượng nghiên cứu | NOT_RUN | Provider còn tạm gác; chưa có output model, holdout độc lập, kiểm prose, causal hoặc outlook. |

Các DB giao diện dùng tên UUID mới dưới thư mục local mà profile nguồn cho phép, không dùng DB R4 mặc định. Server UI đã dừng. PostgreSQL run cuối được dừng, cổng đóng và cluster được dọn trong phạm vi đã xác minh. Không có container Redis được tạo.

## Nguồn SSI và hai phần còn thiếu

Trạng thái dưới đây tái sử dụng [receipt nguồn thật ngày 08/10](D:/VSCode/AICHAT_STOCK/output/r4_surrounding_20261008/real_sources_acceptance.json). Năm preparation lịch sử đã hết hạn ngày 09/10; chúng không cấp quyền đọc hiện tại. Vòng 11/10 chưa xác nhận lại nguồn sống do lỗi 503.

| Mục tiêu SSI 2025 hợp nhất | Bằng chứng lịch sử | Giá trị và nghĩa đã nhận |
|---|---|---|
| Cổ tức/lợi nhuận đã trả cho chủ sở hữu | ready | -2.075.375.509.000 VND, kỳ năm 2025 |
| Trả gốc vay | ready | -355.617.052.463.529 VND, kỳ năm 2025 |
| Cho vay ký quỹ | ready | 38.616.232.016.646 VND, giá trị ghi sổ cuối 31/12/2025 |
| Doanh thu thuần | empty | Thiếu cả giá trị và trích đoạn đạt admission |
| Tổng tài sản | empty | Thiếu cả giá trị và trích đoạn đạt admission |

[Audit gap](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/source_gap_audit.json) ghi nhận văn bản gốc có ứng viên tổng tài sản 94.049.979.396.183 VND. Hai dòng doanh thu có tên/phạm vi khác nhau: cộng doanh thu hoạt động và doanh thu thuần hoạt động kinh doanh chứng khoán. Chúng vẫn là ứng viên ngoài admission; không được nhập bằng chứng hoặc đổi trạng thái empty. Receipt hiện có chưa trace chính xác nguyên nhân hai ca bị thiếu.

Ký quỹ trong seed là **giá trị ghi sổ**, không thay bằng giá trị hợp lý hoặc tổng cho vay gồm ứng trước. Những phân biệt này được khóa trong ngữ nghĩa gold.

## Đánh giá offline

[Seed năm ca](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/diagnostic_seed.json) có mã gói, content/request/policy/receipt hash, kỳ, ngày giới hạn dữ liệu, hạn sử dụng và citation được phép. Tất cả là **diagnostic đã được sử dụng trong phát triển**, không phải holdout độc lập. [Protocol](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/evaluation_protocol.json) nêu phạm vi đó.

Evaluator so decimal chính xác, đơn vị, trục dữ kiện, số claim, citation, binding và gap. Gold sai kỳ/đối tượng/trạng thái bị từ chối; gold doanh thu chưa rõ định nghĩa không được có scalar hoặc ready. Input giới hạn 4 MiB, 256 ca và 64 claim mỗi kết quả; duplicate keys và dữ liệu malformed bị chặn.

Exit 0 là MATCH có cấu trúc; exit 2 là MISMATCH; input lỗi của lượt gọi hợp lệ trả exit 3. Chất lượng model, quyền hiện tại và nghiệm thu holdout độc lập luôn **NOT_RUN**. Hash hay nhãn provenance tự khai không trở thành chứng nhận quyền hoặc chất lượng.

[Fixture tổng hợp](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/synthetic_recorded_fixture.json) khớp năm ca; bảy biến thể sai đều MISMATCH: giá trị, đơn vị, locator/hash nguồn, kỳ, binding gói, thêm claim vào empty và bỏ ca. [Self-check CLI](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/evaluator_cli_selfcheck.json) giữ mã thoát và kết quả. Đây là kiểm công cụ, chưa dùng output LLM.

## Lỗi đã xử lý và dấu vết giữ lại

Review đã sửa lỗi UI gộp gap hai doanh nghiệp vào doanh nghiệp đầu tiên. Lượt cuối hiển thị riêng cả hai và dùng package domain hợp lệ. Mock ban đầu chưa nhất quán trạng thái, rồi một lượt harness sửa locator bị timeout; ảnh/receipt/log được giữ với suffix `attempt1` và `attempt2_failed`, trước lượt cuối PASS.

Lượt PostgreSQL trong môi trường hạn chế bị từ chối loopback trước khi chạy test. Lượt được cho phép kết nối đã chạy test thành công nhưng parser summary cũ đọc sai định dạng `7.414s`, khiến runner báo FAIL. Parser đã sửa; run cuối có mã mới và kết quả 170 đạt/4 skip. [Tám ca accounting](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/redis_status_accounting_selfcheck.json) xác nhận lỗi/timeout không được ghi Redis PASS. Summary và log trước giữ nguyên trong `postgres_runs`.

Lệnh migration đầu tiên dùng sai app label, thoát 2; lượt đúng `ai_chat_research` xác nhận không drift. Hai log được giữ trong profile checks. Lỗi 503 nguồn thật và Redis chưa sẵn sàng vẫn là giới hạn đang mở.

Lượt checkpoint đầu báo PROTECTED_DIFF vì inventory toàn bộ baseline gồm bốn đường dẫn đã được phân quyền sửa ngay từ đầu. Utility đã tách bốn đường dẫn đó sau khi xác minh preimage trùng với ownership; 1.356 đường dẫn ngoài quyền sửa vẫn được so nguyên baseline. Manifest/hash ban đầu giữ nguyên; biên nhận lỗi được lưu với suffix `attempt1_owned_overlap`. Sau sửa utility cuối, [18 test evaluator/checkpoint](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/checkpoint_overlap_selfcheck.json) được chạy riêng lại và qua; PostgreSQL không chạy lại vì code nghiệp vụ nghiên cứu giữ nguyên.

## Bảo toàn baseline và bàn giao

[Checkpoint trước thay đổi](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/checkpoint.json) giữ ownership 16 đường dẫn sau các lần mở rộng được ghi nhận: năm tệp hiện hữu sửa và mười một tệp tạo mới. Agent coding sở hữu contract/compiler/snapshot/repository/API/UI/schema; agent test sở hữu test nhiều mục tiêu và browser harness; agent audit sở hữu evaluator, test, CLI, checkpoint utility và runner PostgreSQL; Codex sở hữu báo cáo, review và chốt bằng chứng.

Đối chiếu cuối ở [postimage report](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/postimage_report.json) và [checkpoint verify](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/checkpoint_verify.json). Baseline được bảo vệ gồm code R3, policy nguồn, DB R4 mặc định, acceptance/checkpoint cũ và hồ sơ bàn giao R3. Credentials/database chỉ được so hash, không sao lưu hoặc hiển thị nội dung. Git HEAD vẫn `8d7c2d4d8dfb020be2ce2305c0fc8f807623ce14`; không tạo commit, push hoặc triển khai.

[Biên nhận chung](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/FINAL_HANDOFF.json) giữ kết quả, giới hạn và mã lượt kiểm. [Manifest](D:/VSCode/AICHAT_STOCK/output/r4_foundation_model_independent_20261011/HANDOFF_MANIFEST.json) gắn hash các artifact bàn giao.

Bước tiếp theo cần lựa chọn riêng: khôi phục warehouse/Redis để kiểm nguồn sống và queue; chọn model để kiểm tương thích, chất lượng, chi phí và độ trễ; hoặc mở rộng nguồn/định nghĩa chỉ tiêu với quyền và bằng chứng mới. Nghiên cứu tự do, causal/outlook, holdout độc lập, tải/retention sản xuất và gắn vào Chat chính còn cần kiểm và quyết định tiếp theo. Đợt nền hiện tại kết thúc ở trạng thái bàn giao với các giới hạn trên.
