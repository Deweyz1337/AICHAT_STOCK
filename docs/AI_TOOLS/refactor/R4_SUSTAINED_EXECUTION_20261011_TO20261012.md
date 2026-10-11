# R4 — triển khai và kiểm chứng liên tục đến 13:00 ngày 12/10/2026

Trạng thái hiện tại: **ĐANG THỰC HIỆN**. Tài liệu này là nhật ký điều phối, chưa phải kết luận nghiệm thu toàn bộ R4.

Người dùng đã yêu cầu tiếp tục build theo kế hoạch, kiểm thử, commit nếu cần và bổ sung hai subagent Sol/xhigh. Yêu cầu tiếp theo xác định thời điểm làm việc tối thiểu là **13:00 ngày 12/10/2026, Asia/Saigon**, tức **06:00 UTC**. Nếu phần coding hoàn tất trước mốc, công việc chuyển sang các phép kiểm có ý nghĩa về lỗi, quyền, tải, đồng thời, phục hồi và đối chiếu bằng chứng. Không lặp cùng phép kiểm trên dữ liệu bất biến để tạo số lượng.

Luna/max phụ trách coding và viết test. Sol/xhigh phụ trách thiết kế, review và kiểm chứng độc lập. Lead giữ quyết định phạm vi, checkpoint, review, điều phối và commit. Việc chọn model cho agent coding không chọn model sản phẩm R4.

## Baseline và các giới hạn vẫn giữ

Hai vòng nền trước được lưu tại [nền độc lập với model](R4_MODEL_INDEPENDENT_FOUNDATION_20261011.md) và [vòng tiếp tục](R4_MODEL_INDEPENDENT_CONTINUATION_20261011.md). Các báo cáo và bằng chứng đầu ra của hai vòng này được giữ nguyên. Mã nền chỉ được sửa khi có phạm vi sở hữu và preimage mới; hash mã trước đây vẫn mô tả phiên bản đã kiểm lúc đó, không phải mã sau sửa.

R3/Gói 2–4 giữ baseline bàn giao đã chốt. Các phép kiểm hồi quy chọn lọc không thay thế nghiệm thu R3 toàn bộ, không biến lỗi deadline hoặc phần chưa kiểm thành PASS. Không stage các thay đổi R3 đang có vào commit R4.

Provider thật vẫn **DEFERRED**. Nghiệm thu model thật, tập giữ riêng và nghiệm thu toàn bộ R4 vẫn **NOT_RUN**. Không đọc/xuất secret, reset gate/quota, gọi provider trả phí bằng suy đoán, ghi knowledge DB, ingest/reindex hoặc khởi động lại dịch vụ dùng chung.

## Việc đang triển khai

1. Sửa một lỗi fencing được hai reviewer xác nhận: output của attempt thuộc lease có authorization/policy epoch cũ phải bị loại, kể cả caller đã lấy authority hiện tại và owner vẫn được phép. Usage và chi phí xác nhận vẫn cần được lưu. Luna viết hồi quy cho cả hai epoch.
2. Loại phụ thuộc thư mục output chưa được Git lưu khỏi các kiểm tra clean checkout. Các runner chỉ tạo thư mục đã kiểm containment và reparse từng thành phần. Thư mục tạm của test phải riêng và nằm trong vị trí được phép; lỗi môi trường được giữ lại trong bằng chứng.
3. Nối preparation với durable job bằng request/plan/receipt/artifact phiên bản 2 và binding do server tạo. Binding giữ preparation ID, content hash, native request hash/schema, source policy hash và bundle hash. Không downcast yêu cầu nhiều mục tiêu sang v1 hoặc bỏ các mục tiêu/thực thể/gap.
4. Giữ chế độ `closed_evidence_selection` với đúng một finalization LLM trong ngân sách v1 hiện hữu. Các fixture dùng double và usage mô phỏng được đánh dấu rõ. Không bổ sung chế độ zero-model để tự mở continuation gate hoặc ghi nhận nghiệm thu model thật.
5. Kiểm quyền, policy/source epoch, thời gian và expiry mới tại admit, resume, trước/sau finalization, publish và đọc artifact. Receipt/checkpoint phục hồi chỉ được dùng sau khi binding và nguồn hiện tại được đối chiếu. Publication và settlement cần một hiệu ứng; unknown usage giữ khoản treo theo hợp đồng.

## Bằng chứng hiện có trong lượt này

Thư mục điều phối: [output/r4_sustained_20261011_to20261012](../../../output/r4_sustained_20261011_to20261012/).

- Prerequisite checkpoint có 5 đường dẫn sở hữu và 1.522 đường dẫn trong inventory bảo vệ ban đầu; 5 overlap được cấp quyền bằng preimage, nên tập bảo vệ hiệu lực là 1.517 đường dẫn.
- Checkpoint pure v2 có 6 đường dẫn mới và 1.519 đường dẫn bảo vệ; 5 đường dẫn prerequisite được ghi rõ là đang do Luna sửa đồng thời và được bảo vệ theo checkpoint riêng.
- Reviewer đã lập danh sách 93 tệp nền R4 mới có dependency closure riêng; các thay đổi tracked dùng chung/R3 bị loại khỏi danh sách. Chưa commit ở thời điểm tạo nhật ký này.
- Probe chỉ đọc trên loopback cố định 15434 cho kết quả PostgreSQL `no_response` và TCP `connection_refused`. Probe không đọc hàng dữ liệu hoặc xác nhận quyền nguồn; kết quả không chứng minh trạng thái toàn kho, catalog hay mật khẩu. Nghiệm thu dữ liệu thật vẫn chưa chạy.
- Docker daemon query thất bại; chưa chứng minh runtime Redis riêng khả dụng. Các kiểm Redis phải giữ skip/NOT_RUN đến khi có broker cô lập thật. Không dùng mock hoặc SQLite để thay bằng chứng PostgreSQL/Redis.

Kết quả prerequisite đã được lead kiểm: lượt PostgreSQL riêng `67dd509687644a9397ac164e3ef5c11d` chạy 202 test, **198 PASS, 4 Redis skip, 0 failure/error, 0 PostgreSQL skip**, thời gian test 7,569 giây. Cluster đã bị dọn, cổng 52077 đã đóng. 39 test focused đạt nằm trong tập 198 này, không cộng thêm thành 237. Guard chính thức xác nhận 5 owned postimages và 1.517 đường dẫn bảo vệ hiệu lực đều khớp. Receipt tại `prerequisites/root_review_attempt001.json`; chưa nâng Redis/source/model/holdout thành PASS.

Hai lỗi của quá trình kiểm được ghi rõ: lượt focused đầu báo sáu lỗi quyền ghi thư mục tạm AppData và đã sửa vị trí tạm, nhưng log raw đầu không được giữ; receipt giới hạn là `prerequisites/verification_limit_attempt001.json`. Lượt khởi động PostgreSQL đầu do lead đặt sai cấp thư mục output đã bị guard từ chối trước khi chạy test hoặc tạo service; lỗi và cách sửa cấu hình launcher được lưu tại `prerequisites/pg_launch_attempt001.json`. Không tính các lượt lỗi này thành PASS.

## Mốc triển khai lúc 21:44 ngày 11/10/2026

Commit đầu của nền R4 là `d0133331c27badfa4e862f009fc09ac4d329f07a`, gồm đúng 93 tệp đã được review, parent `8d7c2d4d8dfb020be2ce2305c0fc8f807623ce14`. Lead đối chiếu từng blob với danh sách stage và xác nhận không có thay đổi R3, dữ liệu output hoặc secret. Lệnh commit đã kết thúc với exit 0; chưa push. Receipt scope/blob là `review/git_commit_verify_attempt001.json`.

Kiểm whitespace của commit có một lỗi định dạng đã có ở ADR R4 dòng 107: một dòng trống mới ở cuối tệp. Raw log được giữ tại `review/git_stage_check_attempt001.log`. Lead giữ nguyên bytes tài liệu lịch sử và ghi giới hạn này; kiểm whitespace không được ghi PASS.

Hợp đồng pure prepared-job v2 đã được lead chạy độc lập: **27 test PASS**, không dùng DB hoặc gọi nguồn/provider qua mạng. Sáu owned postimages và 1.519 đường dẫn bảo vệ đều khớp ở checkpoint P0. Kết quả tại `prepared_v2/pure_root_verification_attempt001.log`, `p0_checkpoint_verify.json` và `p0_root_review_attempt001.json`. Các kiểm storage v2 và harness ở mốc này còn là scaffold, không tính là nghiệm thu lưu bền.

Phase 2 bắt đầu theo `durable_v2/checkpoint.json`: 10 đường dẫn sở hữu, tám có preimage và hai tệp mới. Tập inventory bảo vệ ban đầu có 1.554 đường dẫn; bảy overlap có preimage hợp lệ, nên tập bảo vệ hiệu lực là 1.547. Luna build sở hữu sáu đường dẫn application/repository; Luna acceptance sở hữu hai module test và một runner; lead sở hữu nhật ký này. Phạm vi là repository và pipeline prepared-v2 trong tiến trình kiểm thử, cùng kiểm lỗi, quyền, đồng thời và phục hồi trên PostgreSQL riêng. Chưa nối HTTP v2, worker v2, UI chính hoặc provider thật.

Các phép kiểm Phase 2 phải xác nhận quyền hiện tại trước khi dùng receipt phục hồi, giới hạn expiry sau thao tác chờ, receipt ghim đúng run/attempt/binding, và usage/chi phí xác nhận vẫn được lưu đúng một lần sau khi quyền hoặc lease bị thu hồi. Output không được lưu hoặc công bố khi quyền hiện tại không còn hợp lệ. Cổng sản phẩm mặc định vẫn từ chối trước hiệu ứng; test-double được bật bằng cấu hình kiểm thử rõ ràng và ghi provenance riêng.

Review bản source Phase 2 đầu tiên có trạng thái `CHANGES_REQUESTED_SOURCE_MUTABLE`, tại `durable_v2/root_review_inprogress_attempt001.json`. Đây là phát hiện qua đọc mã, chưa phải số lượng test runtime thất bại. Các điểm sửa gồm thứ tự canonical của toàn bộ bằng chứng gốc, fence nguồn sau chờ khóa, clock không đi lùi, admission/dispatch đúng thời hạn, chi phí đã biết sau lỗi validation và phục hồi giữa publication/settlement. Sol còn tìm thấy lỗi chuyển stage, checkpoint có thể ghi giảm usage, allocation receipt chưa ghim đúng plan, load receipt của run khác chưa được kiểm đầy đủ ở ranh giới lưu final output, và việc gia hạn quyền hiện tại có thể làm từ chối artifact bất biến còn hạn. Những điểm này phải có hồi quy trước khi chốt Phase 2; không ghi PASS từ việc compile.

Review P4 kế tiếp đã có bằng chứng pure về lỗi entity chứa dấu `:` ở renderer và parser, cùng review tĩnh về stale report/lost admission response ở thẻ chưa mount. Tài liệu tại `review/P4_PURE_FAULT_OBSERVATIONS_20261011_attempt001.json` và `P4_INDEPENDENT_PREREQUISITE_DESIGN_20261011_attempt001.json`. Browser/API đầu-cuối cho các thay đổi này chưa chạy, source chưa được sửa theo ticket P4.

Một boolean trong receipt kiểm bootstrap cũ mô tả quá mức việc dùng junction thật: bốn ca thực tế đều `NOT_RUN`. Lead giữ receipt gốc và làm rõ tại `review/junction_evidence_clarification_attempt001.json`. Probe mới lần đầu bị sandbox từ chối tạo junction; raw lỗi được giữ. Probe riêng sau đó qua auto-review đã tạo và gỡ đúng junction của mình, đích/sentinel giữ nguyên. Việc này chỉ chứng minh prerequisite khả dụng; bốn phép kiểm guard với junction thật vẫn chưa chạy, không tự chuyển thành PASS.

## Lượt PostgreSQL prepared-v2 đầu ngày 11/10/2026

Hai review source và acceptance attempt002 đạt `READY_FOR_PG` với sáu source và ba tệp test/runner khớp hash. Biên bản chung `durable_v2/frozen_source_and_tests_attempt002.json` ghim đúng 31 pure, 31 PostgreSQL prepared-v2 và 202 baseline, tổng 264. Guard ghi nhận 10 owned và 1.547 protected đều khớp. `READY_FOR_PG` chỉ có nghĩa đủ điều kiện chạy; không phải kết quả runtime.

Lượt PostgreSQL mới `5821789feae34cd2a1ff916700bb261e` chạy **264 test: 232 PASS, 25 error, 3 failure, 4 Redis skip**, không có PostgreSQL skip. Thời gian test 12,716 giây; process exit 1. Log raw và summary giữ nguyên tại `durable_v2/postgres_runs/5821789feae34cd2a1ff916700bb261e/`. Stop PostgreSQL PASS, cổng đã đóng và cluster riêng đã dọn. Không đổi lượt này thành PASS sau khi sửa.

Đối chiếu đầu tiên cho thấy decorator `override_settings` của Django tạo `UserSettingsHolder` với `SETTINGS_MODULE=None`, làm cổng test-double từ chối ngay dù launcher đã dùng đúng profile riêng. Hai fixture v1 còn dùng deadline mặc định ngày 05/10 nhưng gọi admission với thời điểm synthetic ngày 08/10. Lead chuyển quyền sửa duy nhất module acceptance cho Luna để sửa cấu hình và thời gian fixture; cổng sản phẩm, sáu tệp source và runner tiếp tục đóng băng. Cần review và một lượt PostgreSQL mới để xác nhận các nhánh sâu hơn; chưa quy toàn bộ lỗi cho fixture hoặc tuyên bố source đã đạt runtime.

Review fix004 tiếp tục yêu cầu sửa: wrapper nguồn của ca slow-read thiếu `.policy` và `validate_access` mà repository thật cần, nên ca này vẫn chưa đi đến lỗi grant dự kiến. Hai negative subcase cấu hình cũng bị che bởi `SETTINGS_MODULE=None` ở override lồng nhau. Ca rollback reservation đã được tăng yêu cầu: phải quan sát run/reservation/outbox và hai event trước fault, rồi gặp đúng `source_expired` và rollback về không có hàng.

Probe pure độc lập còn xác nhận lỗi so sánh thời gian với cùng một `ZoneInfo` ở thời điểm DST fold: 06:10Z sang 05:50Z bị chấp nhận dù lùi 20 phút; chiều đi tới bị từ chối. Đây là lỗi của hợp đồng clock nhận mọi datetime có timezone, chưa phải bằng chứng sự cố production; clock UTC đang dùng không bị ảnh hưởng. Bảy ca pure có ba mâu thuẫn được giữ tại `durable_v2/clock_dst_observation_20261011_attempt001.json` và log. Lead cho Luna sửa duy nhất ranh giới clock trong `prepared_job.py` sang UTC và thêm một method hồi quy cùng sửa setup/adapter test nêu trên. Inventory dự kiến mới là 202 + 32 + 31 = 265; chưa chạy thì không ghi đạt.

## Lượt PostgreSQL 265 và quyết định phục hồi

Hai Sol review bản chốt mới với inventory 265 (202 baseline, 32 pure, 31 PG prepared) và guard 10 owned/1.547 protected khớp. Lượt `e6357418c7ed4a73b9558c4cc19c79ef` chạy **265 test, 258 báo ok, một error, hai failure, bốn Redis skip**, 18,233 giây, không có PG skip. Đây vẫn là FAIL. Log và summary nằm trong `durable_v2/postgres_runs/e6357418c7ed4a73b9558c4cc19c79ef/`; cluster đã dọn, cổng đóng, stop PASS. Không cộng số báo ok của các lượt thất bại với nhau thành một tập nghiệm thu.

Hai failure là sai mốc lease của fixture: pipeline dùng lease 120 giây, nhưng ca receipt-confirmed thử phục hồi ở giây 31, còn ca selection lỗi thử ở giây 1. Trả `None` khi lease đang bận là hợp lệ, không chứng minh receipt đã được phục hồi hoặc bước model đã bị gọi lại. Các ca này phải chứng minh lượt gọi đang bận không thay đổi trạng thái, rồi chạy recovery sau lease expiry nhưng trước deadline 180 giây, giữ nguyên deadline/usage/allocation và kiểm receipt được dùng lại đúng một lần. Ca selection lỗi phải đóng attempt set bằng thao tác terminal hợp lệ trước khi yêu cầu settlement; usage đã biết không đồng nghĩa settlement đã sẵn sàng.

Error còn lại là thứ tự xử lý completed: source đã hết hạn làm acquisition lỗi trước khi pipeline đến nhánh đối soát chi phí riêng. Lead cho phép thêm preflight chỉ dành cho job native-v2 completed: kiểm cổng test, khóa và định danh owner/run/request/plan, dùng đối soát chi phí theo định danh hiện hữu, trả không có artifact và không đọc nguồn hoặc gọi synthesizer. Ledger của đúng owner có thể được đóng sau thay đổi quyền theo hợp đồng economics hiện hữu; quyền này không cho phép trả dữ kiện nguồn. Acquisition, artifact read và publication replay vẫn phải giữ fence quyền và expiry hiện tại.

Ca completed đang cố tình patch `settle` thành không làm gì trong publication vốn atomic để mô phỏng thiếu settlement. Vì vậy ca này kiểm hợp đồng sửa chữa economics, không phải bằng chứng về một cửa sổ crash thực tế giữa publication/settlement trong bản mới. Các kiểm OS process loss native-v2 riêng vẫn thuộc kế hoạch P5 và chưa chạy.

## Chốt runtime prepared-v2 lúc 23:42 ngày 11/10/2026

Lượt thứ ba `bb2b4f7ceb8a410aa36eff5c285d4210` chạy **265 test: 260 báo ok, một error, không failure, bốn Redis skip**, 18,931 giây. Error nằm ở setup foreign-owner của một ca completed: PostgreSQL sequence chưa tiến sau fixture tạo user với PK 1, nên insert tự sinh đụng PK 1. Các nhánh foreign-owner và corrupt-plan còn lại của ca đó chưa chạy trong lượt thất bại này. Luna sửa duy nhất fixture sang PK 2; hai Sol đối chiếu đúng một thay đổi này trước lượt mới. Log, review và trạng thái FAIL của lượt thứ ba được giữ nguyên.

Lượt mới `0dd011069fe44cf2817dd690f0a6815e` trên PostgreSQL riêng chạy **265 test: 261 PASS, không failure/error, bốn Redis skip, không PostgreSQL skip**, 18,527 giây, process exit 0. Tổng inventory là 202 baseline + 32 pure + 31 prepared-v2 PostgreSQL; các tập focused trước nằm trong tổng này, không cộng thêm. Toàn bộ 31 ca PG prepared đã chạy, gồm phần foreign-owner/corrupt-plan vừa bị chặn bởi lỗi fixture. Receipt và log tại `durable_v2/postgres_runs/0dd011069fe44cf2817dd690f0a6815e/`. Stop PASS, cluster riêng đã dọn; cổng riêng 52540 được kiểm lại độc lập.

Trạng thái nghiệm thu của lượt là **PARTIAL_REDIS_NOT_RUN**: PostgreSQL cho phạm vi foundation prepared-v2 đạt, Redis vẫn chưa chạy. Những số báo ok ở ba lượt FAIL không được gộp thành kết quả của lượt đạt; một số ca của lượt đầu từng dừng ở cổng cấu hình, nên chữ ok trong log đầu không chứng minh các nhánh sâu tương ứng. Ba lượt FAIL giữ nguyên lịch sử và nguyên nhân.

Bản được kiểm có native request/plan/receipt/artifact v2, binding server, fence quyền/nguồn/clock/lease, ledger usage xác nhận và publication/settlement, nhưng pipeline vẫn chạy trong tiến trình kiểm với nguồn và model double. Source thật, model thật, tập giữ riêng, Redis, HTTP positive v2, worker native-v2, main Chat và OS process loss native-v2 chưa được nghiệm thu. Ca junction thật trong runner mới đã chạy; bốn ca junction của runner nền cũ vẫn NOT_RUN. Ca completed economics vẫn dùng setup thiếu settlement nhân tạo, không chứng minh crash gap thực tế.

Probe đóng cổng độc lập lần đầu nhận lỗi socket không có mã refusal, được giữ **UNKNOWN_OTHER_SOCKET_ERROR** tại `post_pg_port_probe_attempt001.json`; assertion của probe báo lỗi và không nâng thành PASS. Lần sau dùng `connect_ex` ghi mã Windows 10061, xác nhận **connection refused** tại `post_pg_port_probe_attempt002.json`. Cluster path không còn tồn tại. Cả hai receipt được giữ nguyên.

Lead chốt postimage/guard mới sau cập nhật nhật ký rồi stage đúng 12 đường dẫn P0/P2. Commit kế tiếp chỉ dành cho phạm vi này, không kèm output, secret hay thay đổi R3. Sau commit, công việc tiếp tục P4 API provider-deferred, thẻ UI chưa mount và native entity axes; P5 phải bổ sung tải, tuổi thọ, thu hồi quyền và process loss thật trên tài nguyên kiểm riêng đến mốc yêu cầu.

## Tiếp tục và chốt kết quả

Goal của chat đang active. Lịch tiếp tục gắn với chat đã được tạo, ID `ti-p-t-c-r4-n-13-gi-ng-y-12-th-ng-10`, đến mốc 13:00 ngày 12/10/2026. Các lượt tiếp tục phải đọc checkpoint, kiểm công việc/agent hiện có và tránh tạo job hoặc agent trùng. Trạng thái không đổi không cần thông báo lặp lại; kết quả, lỗi quan trọng và việc cần người dùng phải được thông báo.

Trước commit, lead đối chiếu danh sách stage, kết quả kiểm và diff; chỉ commit mã/docs R4 đủ dependency, không commit dữ liệu, session/provider files hoặc toàn bộ output. Không push bằng suy đoán.

Tại thời điểm bàn giao, báo cáo phải nêu thay đổi thực tế, commit, phép kiểm và số lượng đúng, lỗi đã giữ, cleanup, phần chưa chạy và giới hạn nghiệm thu. Không ghi full R4 PASS khi chưa có source/model/holdout. Goal chỉ được đánh dấu complete khi mục tiêu có thời hạn đã thực sự hoàn tất và công việc yêu cầu trong phạm vi đã được bàn giao.
