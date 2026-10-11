# Tiếp tục R4 khi provider đang tạm gác

Ngày 11/10/2026, Asia/Saigon. Codex đã tiếp tục điều phối ba agent **gpt-6-luna / max**, review và hoàn thành phần triển khai độc lập với model được chốt trong đợt này. Trạng thái bàn giao là **IMPLEMENTED_WITH_DECLARED_VERIFICATION_LIMITS**. Có bundle bàn giao nguồn bất biến, công cụ diagnostic và bằng chứng kiểm job fixture mới; chưa nghiệm thu toàn bộ R4. Fast/service tier thực tế chưa có metadata xác nhận.

Lượt PostgreSQL riêng chạy 200 ca: **196 PASS, 4 Redis NOT_RUN**, không failure/error và không PostgreSQL skip. Hồi quy Chat/R3 thuần được chọn **119/119 PASS**. Probe warehouse thực thất bại ở bước kết nối; nguồn sống, quyền hiện tại của SSI, model thật và holdout vẫn chưa được xác nhận.

## Phần đã triển khai

[Bundle nguồn](D:/VSCode/AICHAT_STOCK/backend/ai_chat/domain/research_prepared_bundle.py) dùng `research-prepared-bundle/v1`, giữ mã/hash preparation, hash request/policy, phiên bản preparation, kỳ, ngày giới hạn dữ liệu, thời điểm/hạn dùng, ma trận mục tiêu × doanh nghiệp và evidence/provenance. Mỗi cặp có đúng hai nghĩa vụ metric/excerpt, evidence IDs và trạng thái covered/gap. V1 giữ một mục tiêu catalog; v2 giữ 1–3 mục tiêu × 1–2 doanh nghiệp. Không bỏ nghĩa vụ khi thiếu dữ liệu.

DTO frozen và schema strict; hash canonical là kiểm toàn vẹn. Evidence giữ chính xác text/value, source ID/version/hash, locator, kỳ, phạm vi, đơn vị và thời điểm admission. Grant/capabilities không đi vào bundle. Trường provider/model/authority ngoài contract và `model_calls=false` bị từ chối. Hash không nằm trong chính payload được băm.

[Loader](D:/VSCode/AICHAT_STOCK/backend/ai_chat/application/research/prepared_bundle.py) gọi `ResearchPreparationRepository.read()` theo owner, qua kiểm current policy/grants/source epoch/expiry đã có, rồi khớp preparation ID và expected content hash. Nó kiểm lại thời gian sau read và trước return, chặn clock quay lùi và kết quả vượt 60s hoặc hết hạn. Read đồng bộ không thể bị ngắt giữa chừng: guard từ chối kết quả muộn sau khi read trả về; giới hạn truy vấn kho hiện hữu vẫn là 5s.

Gate cố định là `model_selection_and_provider_gate_required`, `model_calls=0`. Bundle là dữ liệu bàn giao trong tiến trình, chưa có endpoint/export hay giao diện sử dụng mới; nó không tạo run, reservation hoặc published research artifact. Parse/hash một bundle đã lưu không chứng nhận quyền ở lần dùng sau. Job tương lai vẫn phải đọc lại theo owner/hash và kiểm policy/grants/epochs/expiry trước model I/O, resume, finalization, publish và artifact read.

[Diagnostic helper](D:/VSCode/AICHAT_STOCK/backend/ai_chat/infrastructure/research_source_diagnostics.py) và [CLI](D:/VSCode/AICHAT_STOCK/scripts/diagnose_r4_source_dependency.py) kiểm lần lượt connect, read-only và bốn relation tĩnh mà adapter dùng. Chỉ target loopback và DB evaluation R4 đã chỉ định; override sang host/DB khác bị từ chối trước kết nối. Timeout kết nối/truy vấn là 5s. Chỉ chạy `SHOW transaction_read_only` và catalog availability; không SELECT hàng nguồn, không ghi warehouse, không fallback DB, không khởi động dịch vụ.

CLI cần `--live-read`; nó lấy đúng assignment cấu hình R4 mà không import settings module rộng hoặc đọc provider/.env/session files. Kết quả chỉ giữ stage, error family và SQLSTATE class hai ký tự đã làm sạch. Lỗi cấu hình/argument cũng không echo dữ liệu nhạy cảm. Probe PASS chỉ xác nhận kết nối/read-only/relations, chưa chứng nhận nguồn, ô số liệu, quyền hoặc chất lượng model.

## Vì sao chưa nối preparation v2 vào job

Job, plan, budget và artifact hiện tại dùng hợp đồng v1. Budget v1 bắt buộc một lượt finalization LLM; chuyển preparation v2 thành request v1 sẽ mất ràng buộc đa mục tiêu và không tạo provenance link trong artifact. Đợt này giữ ranh giới đó. Luồng source-v2 → job/model/artifact còn cần contract request/hash, plan, budget/finalization mode, binding lưu bền, fencing và các kiểm quyền đầy đủ; nó chưa được mở bằng bundle.

## Kết quả kiểm

| Kiểm tra | Kết quả và phạm vi |
|---|---|
| PostgreSQL riêng, 15 module | 196 PASS + 4 Redis NOT_RUN. [Run mới](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/postgres_runs/52754635fd604cd29ed688a1d549aec2/summary.json); 200 ca, 0 failure/error, 0 PostgreSQL skip. |
| Bundle mới | 8 test methods PASS, nhiều subcase: v1/v2 matrix, partial/empty, schema/hash, binding, owner/rights/policy/second entity/source epoch/expiry, slow read và clock rollback, archive không cấp quyền và không model-side effects. Đã nằm trong 196 ca trên. |
| Diagnostic mới | 18 test methods PASS: stages, readonly/cleanup, redaction, target rejection và CLI opt-in/invalid config. Đã nằm trong 196 ca trên. |
| Schema/provenance review độc lập | [6 ví dụ qua](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/bundle_schema_and_provenance_review.json): năm snapshot v1 lịch sử đã hết hạn và một v2 tổng hợp hai doanh nghiệp. Chỉ kiểm projection/schema/roundtrip/hash; không gọi loader/admission hay xác nhận quyền hiện tại. |
| Hồi quy Chat/R3 thuần được chọn | [119/119 PASS](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/coexistence_summary.json); không DB/provider/R4 runtime. Trạng thái nghiệm thu R3 trước vẫn giữ nguyên. |
| Job fixture v1 trong browser | [PASS](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/ui-fixture-7366eb16-b32a-4446-9feb-aa4e4112e122/receipt.json): authenticated 202 admission, worker, polling/events, artifact, reload, cancel/recovery. Dữ liệu DEMO tổng hợp; 0 provider/model thật, không knowledge. Không chứng minh job v2 hoặc nghiên cứu model. |
| Probe dependency thật | [FAIL tại connect](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/source_dependency_live_probe.json), exit 2; read-only/relations NOT_RUN. Lượt đã được phép truy cập loopback, không chỉ thử trong sandbox hạn chế. |
| Redis | 4 ca NOT_RUN; Docker daemon không khả dụng. Không dùng Redis chia sẻ hay kéo image. |
| Model thật/holdout/chất lượng/chi phí/độ trễ | NOT_RUN; provider tiếp tục tạm gác. |

SQLSTATE của lỗi connect là null và error family unknown. Đã xác định được stage thất bại, chưa đủ bằng chứng phân biệt network/port/timeout/xác thực. Không tự kết luận mật khẩu sai, thiếu table hoặc warehouse đã mất dữ liệu. Lỗi 503 nguồn ở đợt trước chưa được giải quyết.

Root đã xem ảnh fixture hoàn tất. Trạng thái job và artifact hiển thị đúng, có nhãn tổng hợp. Danh sách lịch sử trong ảnh trước reload vẫn giữ trạng thái đã lấy trước đó; cập nhật qua làm mới/reload. Không có bằng chứng đồng bộ lịch sử tự động ngay khi job đổi trạng thái.

Các service test đã dừng: PostgreSQL được stop, cổng đóng, cluster riêng được dọn theo containment guard; không tạo Redis container. [Cleanup UI](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/ui_cleanup_check.json) xác nhận không listener cổng đã ghi nhận và không còn server fixture profile. DB UI dùng UUID mới trong thư mục local được profile cho phép; không dùng DB R4 mặc định.

## Lỗi và giới hạn giữ nguyên

Hai lần UI lỗi được giữ riêng: `ui-fixture-4f8c6b18-dcb7-45fa-b63e-0409abe4771e` không kết nối được server trong sandbox; `ui-fixture-9cddaa27-5f27-4e82-bcdf-8f10b198ef25` harness chờ chi tiết đang đóng. Lượt cuối dùng UUID mới, qua kiểm. Hai lệnh review của root có assertion/attribute sai trong script kiểm (nhận diện biểu thức đường dẫn và tên helper); receipts attempt1/attempt2 được giữ. Review cuối xác nhận output path, 200 methods và sáu guard/accounting functions giống AST runner gốc. Không sửa expectation để hợp thức hóa lỗi nghiệp vụ.

SSI lịch sử vẫn ba mục tiêu ready và hai mục tiêu empty (doanh thu thuần, tổng tài sản); năm preparation đã hết hạn ngày 09/10. Raw source candidates chưa được admission và nguyên nhân hai gap chưa trace đầy đủ. Lượt connect FAIL không cấp quyền hoặc bằng chứng mới để thay các trạng thái này. Test source/model doubles không thay cho nguồn sống hoặc model thật.

## Bảo toàn và bàn giao

[Checkpoint](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/checkpoint.json) được lập trước coding, với 10 đường dẫn NEW được phân quyền và 1.457 đường dẫn hiện hữu bảo vệ. Codex sở hữu báo cáo/review; agent coding sở hữu DTO/loader/schema; agent test sở hữu module bundle/harness UI; agent audit sở hữu diagnostic/test/CLI/runner. Mọi thay đổi đợt này là thêm mới, không sửa tệp nguồn hiện hữu. [Contract](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/CONTRACT_AND_OWNERSHIP.json) ghi đầy đủ scope và điều kiện.

[Postimage report](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/postimage_report.json) và [verify](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/checkpoint_verify.json) chốt hash sau thay đổi. Handoff nền trước, code R3/R4 hiện hữu, policy nguồn và DB R4 mặc định nằm trong inventory bảo vệ. Credentials/database chỉ so hash, không sao lưu/hiển thị nội dung. HEAD giữ `8d7c2d4d8dfb020be2ce2305c0fc8f807623ce14`; không commit, push, triển khai hoặc mở R4 trong Chat chính.

[Biên nhận chung](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/FINAL_HANDOFF.json) và [manifest artifact](D:/VSCode/AICHAT_STOCK/output/r4_continuation_model_independent_20261011/HANDOFF_MANIFEST.json) giữ kết quả và hash. Phần độc lập với provider được chốt trong contract đã hoàn thành; kiểm nguồn sống/Redis, lựa chọn model, positive research acceptance, holdout, nguồn hiện hành/triển vọng và vận hành sản xuất vẫn còn điều kiện chưa đạt theo kế hoạch.
