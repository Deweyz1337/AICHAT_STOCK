# Kế hoạch triển khai R4 song song với R3

Ngày lập: 05/10/2026, múi giờ Asia/Saigon. Trạng thái: kế hoạch bàn giao sang chat Sol riêng; chat lập kế hoạch dừng ở tài liệu và chỉ dẫn, R4 chưa được bật trong runtime.

Kế hoạch này giao một chat mới dùng Sol 6.1 xhigh điều phối, thiết kế và review; Sol giao GPT 6 Luna max coding, viết test và các công việc khối lượng lớn. Người dùng đã làm rõ rằng chat lập kế hoạch chỉ soạn tài liệu và bàn giao, không thực thi coding. Mục tiêu là xây R4 theo kiến trúc nghiên cứu bất đồng bộ đã có trong tài liệu, đồng thời bảo toàn công việc R3/G2 đang diễn ra. Các mốc dưới đây là thứ tự phụ thuộc, không phải cam kết lịch hoặc bằng chứng đã hoàn thành.

## 1 Mục tiêu và căn cứ

R4 tiếp nhận yêu cầu nghiên cứu, lập kế hoạch hữu hạn, thu thập bằng chứng, tổng hợp bằng LLM, kiểm chứng và công bố báo cáo có phiên bản. Job phải có ngân sách, checkpoint, hủy, phục hồi và trạng thái lưu bền. Backend và kho dữ liệu có thể chạy local; model được gọi qua provider adapter. Chọn model để coding trong kế hoạch này không đồng nghĩa chọn model phục vụ người dùng R4.

Tài liệu chuẩn cần đọc trước khi sửa code:

- [BIG_REFACTOR](../BIG_REFACTOR.md): research path dòng 115–120 và 410–425; capability ladder dòng 216–224; model ownership dòng 824–832; research API/lifecycle dòng 1058–1086; R4 dòng 1503–1508.
- [Decision and Trust Spec](../AI_CHAT_DECISION_AND_TRUST_SPEC.md): plan envelope, execution lease, accepted evidence, closed-evidence finalization và directional acceptance.
- [Runtime runbook](AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md): release train và các thiếu hụt lease, pending quota, DLQ, reserve/settle/refund trước R4.
- [AI Chat handoff](../../../AI_CHAT_HANDOFF.md): ranh giới Chat/Trading Agents và nguồn R1/R2/R3.
- [Checkpoint G2 ngày 05/10](../../G2_CHAT_CHECKPOINT_20261005.md): các thay đổi local và giới hạn dữ liệu hiện tại.
- [Capability catalog](../../../contracts/ai_chat/v2/capability_catalog.v1.json), [economics](../../../contracts/ai_chat/v2/route_economics.v1.json), [evaluation](../../../contracts/ai_chat/v2/eval_manifest.v1.json): nhiều trường vẫn là placeholder hoặc pending.

L1–L3 trong định nghĩa R4 là các cấp Core, Document RAG và Current Evidence; Graph thuộc L5 và release train R3. Do đó nền R4 không phụ thuộc việc hoàn thành toàn bộ R3. Một kết luận cụ thể dùng graph vẫn phải đạt các điều kiện nguồn và coverage của R3.

Không đổi đích R4 thành một công cụ tóm tắt tài liệu đơn thuần. Bản chạy xuyên suốt đầu tiên dùng dữ liệu đã được chấp nhận để chứng minh vòng đời và chất lượng; nguồn hiện hành, triển vọng và các workflow mở rộng được thêm theo các gate riêng. Tên capability mới như research_memo chỉ là lựa chọn cần Sol chốt trong ADR, chưa phải quyết định có sẵn trong tài liệu gốc.

## 2 Trạng thái ban đầu và bảo toàn R3

Checkout được khảo sát là D:/VSCode/AICHAT_STOCK, branch codex/g2-chat-runtime-checkpoint-20261005, HEAD 8d7c2d4 tại thời điểm lập kế hoạch. Có nhiều thay đổi chưa commit thuộc R3/G2. Luôn kiểm tra lại trạng thái trước khi thực thi; không coi HEAD là bản đầy đủ của công việc local.

Các nhóm đang có thay đổi gồm request_normalization.py, routing.py, knowledge.py, các bộ xử lý bảng trong ai_knowledge, settings_chat_g2_test.py, script khởi động G2 và các test tương ứng. Hai file runtime_statement_tables.py và tests_runtime_statement_tables.py đang là file local chưa được theo dõi tại lúc khảo sát. Baseline lưu tại output/r4_parallel_20261005/protected_baseline.json, chỉ ghi đường dẫn và hash, không chứa secret.

Quy tắc phối hợp:

1. Không reset, stash, ghi đè hoặc đưa các thay đổi R3 vào commit R4. Không dừng/restart dịch vụ G2 hay sửa .env trong đợt bàn giao.
2. R4 bắt đầu bằng file/module/test mới, trong phạm vi được giao. Trước khi sửa file dùng chung, Sol xác định chủ sở hữu và một điểm tích hợp duy nhất.
3. Không migrate, ingest, publish graph, reindex hoặc ghi vào PostgreSQL knowledge đang dùng. Dữ liệu R3 thử nghiệm chưa được duyệt không được biến thành nguồn đã công bố cho R4.
4. Unit/contract test dùng dữ liệu tổng hợp và cấu hình test cô lập. Các kiểm tra concurrency/recovery cần PostgreSQL/Redis test riêng; SQLite pass không thay cho bằng chứng này.
5. Nếu cần worktree cho các mốc sau, ghi rõ ref gốc và phần thay đổi local chưa có trong worktree. Dùng nhánh codex/r4-...; không tự sao chép database/secret hoặc toàn bộ output.
6. Kiểm tra hash các file bảo vệ sau mỗi lô. Nếu thay đổi do luồng R3 khác, đọc lại và phối hợp; không tự hoàn nguyên file của họ để làm cho hash khớp.

G2 hiện vẫn G2_NOT_READY. R4 không làm thay đổi trạng thái này. Các lỗi ánh xạ kỳ HPG, nguồn CLAW chưa có, bằng chứng current/latest và completeness chưa xác nhận phải giữ nguyên ý nghĩa thất bại.

## 3 Phân công model và trách nhiệm

| Vai trò | Model yêu cầu | Công việc | Quyền quyết định |
|---|---|---|---|
| Lead R4 | gpt-6.1-sol, xhigh, Fast theo yêu cầu người dùng | Đọc nguồn, chốt ADR/contracts, chia việc, review thiết kế/code/test, tích hợp và cập nhật tiến độ | Sở hữu các điểm tích hợp và quyết định đạt từng mốc trên bằng chứng |
| Implementation | gpt-6-luna, max, Fast theo yêu cầu người dùng | Coding các ticket rõ phạm vi, serializers/adapters, fixtures, test và công việc lặp lại | Không tự mở rộng API, quyền, budget hoặc sửa file ngoài ticket |
| Test volume | gpt-6-luna, max, Fast theo yêu cầu người dùng | Negative cases, fault injection, schema parity, regression catalog và báo cáo kiểm tra | Dùng tiêu chí từ contract; không sửa kỳ vọng để hợp thức hóa implementation |

Công cụ spawn hiện cho đặt model và reasoning effort; không có tham số đặt riêng service tier. Metadata liệt kê priority là tier khả dụng; điều đó chưa xác nhận tier thực tế của từng lượt. Giữ yêu cầu Fast trong bàn giao và báo chính xác điều đã xác minh, không sửa cấu hình tài khoản toàn cục. OpenAI mô tả priority và fast là hai giá trị tương đương cho Fast mode: https://developers.openai.com/api/docs/guides/fast-mode.

Trong một lượt làm việc, chỉ dùng số agent phù hợp slot còn trống. Khi hai Luna làm song song, phải tách file sở hữu: một bên implementation, một bên test/schema/evaluation độc lập. Sol giải quyết bất đồng và review cả hai trước khi tích hợp. Không đổi model đã được người dùng yêu cầu nếu chưa có lý do và thông báo rõ.

## 4 Thiết kế phải giữ

- R4 thuộc ai_chat, dùng domain/application/infrastructure boundaries hiện có. ChatResearchRun và PublishedResearchArtifact có vòng đời riêng; ChatTurn chỉ lưu tham chiếu và phần hiển thị đã kiểm chứng.
- Giữ R1/R2/R3 như các nguồn hoặc capability qua port. Không gọi lặp toàn ChatService.run để giả lập research, không gọi private helper theo cách làm mất kiểm chứng.
- Không import aiagents hoặc Trading Agents runtime. Nếu có nhu cầu đọc artifact của sản phẩm đó sau này, phải qua published-artifact contract riêng.
- Plan có version, tập bước cho phép, dependency không có chu trình, giới hạn bước/tool/model/search/token/deadline và phần ngân sách dành cho finalization. Mỗi root obligation phải có bước đáp ứng hoặc lý do chưa đáp ứng.
- Các call planner, synthesis, verifier và retry đều được ghi nhận; không lách max_llm_calls=1 hiện tại bằng cách đổi tên bước. Sol phải chốt phiên bản budget policy trước khi có call thật.
- CandidateObservation, AcceptedEvidence và ProposedFinding là ba trạng thái khác nhau. Model không tự chứng nhận nguồn và không tạo thẩm quyền công bố.
- Số liệu và phép tính dùng operand/Decimal/evidence đã chuẩn hóa. Phân biệt reported cause, suy luận phân tích và giả định kịch bản; có citation không tự chứng minh nhân quả.
- Finalizer dùng tập bằng chứng đã đóng. Cần lấy thêm nguồn thì quay về scheduler với gap có kiểu, chỉ trong số lần/phạm vi/ngân sách được phép.
- Execution có thể được giao lại; publication và settlement phải có hiệu ứng một lần qua transaction/idempotency/fencing. Không hứa provider call exactly-once khi chưa có khả năng đối soát tương ứng.
- Sau timeout không rõ provider đã xử lý hay chưa, lưu usage unknown/pending và áp chính sách retry/đối soát. Không coi unknown cost là zero và không tự refund toàn bộ chi phí đã phát sinh.
- Nguồn, quyền và cancellation epoch được kiểm tra lại trước I/O tốn phí, resume, publish và đọc artifact. Worker cũ không được công bố sau khi lease bị thay thế.
- Artifact bất biến giữ source/plan/policy/model/validator versions, hash, claim-to-evidence map, as_of, limitations và trạng thái thu hồi/hết hạn. Execution completed tách khỏi answer full/partial/insufficient.

## 5 Giao diện giữa R3 và R4

Sol chốt ResearchEvidencePort có adapter tới các port hiện có; R3 không phải viết research orchestration.

| Trường cần giữ | Ý nghĩa |
|---|---|
| obligation_id và entity_id/ticker | Bằng chứng phục vụ đúng mục tiêu và đúng thực thể |
| source_kind và source_version/release_id | Phân biệt structured, document, graph, web; pin nguồn dùng trong job |
| evidence_id và locator | Truy được document/chunk/page/table/cell/edge khi tương ứng |
| reporting_period và period_kind | Không nhập nhằng quý, lũy kế và năm cùng ngày kết thúc |
| known_as_of và valid_from/valid_to | Phân biệt mốc biết thông tin và hiệu lực quan hệ |
| scope/unit/value | Bảo toàn cơ sở số liệu, đơn vị và giá trị |
| coverage và completeness | none/partial/exact/error có nghĩa riêng; danh sách thiếu không thành tập rỗng đầy đủ |
| authorization/source status | Kiểm tra quyền hiện tại, publication và revocation; không tin nhãn accepted do client gửi |
| typed failure và provenance | Phân biệt thiếu nguồn, nguồn cấm, dependency lỗi và request không được hỗ trợ |

Trong thời gian R3 phát triển, dùng adapter giả có contract để kiểm tra orchestration; kết quả phải ghi rõ fixture. Kết nối R3 thực sau khi release và dữ liệu mục tiêu được phép sử dụng. Research job có thể trả phần factual đã được kiểm chứng cùng khoảng trống graph; không tự suy ra cạnh hoặc completeness.

## 6 Các mốc thực hiện

| Mốc | Đầu ra | Phụ thuộc | Tiêu chí kết thúc |
|---|---|---|---|
| P0 Contract và ranh giới | ADR R4; schema request/plan/job/event/evidence/finding/artifact/budget; ví dụ hợp lệ và không hợp lệ; baseline bảo vệ | Tài liệu và code hiện tại | Sol review; không bật route; schema/domain/test thống nhất |
| P1 Vòng đời thuần domain | State machine, kế hoạch hữu hạn, cancellation/deadline, checkpoint input/output contract và adapter giả | P0 | Các transition bất hợp lệ, request conflict, thiếu evidence và budget bị chặn bằng test |
| P2 Persistence và recovery | ResearchRun/StepAttempt/Checkpoint/Outbox/Event/Usage/Artifact models và migration thêm mới; repository; lease/fencing/sweeper/DLQ | P1 | Fault injection qua ranh giới DB/queue/call/checkpoint/publish; không mất job, không publish/settle trùng |
| P3 Pipeline bằng chứng và model | Adapter R1/R2; R3 tùy coverage; provider port; synthesis có cấu trúc; validator và renderer báo cáo | P1, P2; nguồn đủ điều kiện | Một nghiên cứu nhiều bước thực sự, nhận định quan trọng có căn cứ; model không tự tính số hay bổ sung nguồn giả |
| P4 API và giao diện | Research endpoints trả 202; auth/quota/budget admission; thẻ job, trạng thái, hủy, mở lại, xem báo cáo/nguồn | P0 có thể làm contract/client trước; tích hợp sau P2/P3 | Rời trang/reload/mất mạng không mất job; chat vẫn dùng được; artifact draft không truy cập như published |
| P5 Đánh giá nội bộ | Research runner, dữ liệu chuẩn đã review, tập giữ riêng, regression R1/R2/R3, đo queue/time/cost | P2–P4 | Đủ bằng chứng acceptance; không tính refusal/gated response là nghiên cứu thành công |
| P6 Nguồn hiện hành và triển vọng | Trusted current-evidence adapter, freshness/dedup/source policy, pillars/scenarios/counter-evidence và discourse gate | P5 và gate nguồn | Bật từng capability theo manifest riêng; thiếu pillar thì NO_DIRECTIONAL, giữ factual hợp lệ |

P0/P1 và chuẩn bị test/UX contract có thể làm ngay song song R3. P2 không phụ thuộc chất lượng graph. P3/P5 chỉ cần chờ R3 cho nhóm câu hỏi thực sự dùng graph. Chưa định lịch theo ngày khi chưa đo khối lượng và môi trường; mỗi mốc ghi ngày bắt đầu/kết thúc thực tế trong status.

## 7 Lô đầu tiên giao Sol và Luna

Lô khởi động tại chat Sol riêng là P0 và phần P1 thuần domain: tạo một contract triển khai được, code nền nhỏ có test, rồi Sol review để xác định chính xác bước P2 tiếp theo. Chat lập kế hoạch không thực hiện lô này. Các mốc P2–P6 là backlog tiếp nối của chat Sol, không được ghi hoàn thành khi mới nhận việc. ADR đi kèm là bản đề xuất để Sol mới kiểm tra; chưa có implementation/test hay nghiệm thu cho các contract đó.

1. Sol đọc kế hoạch, xác nhận baseline, lập ADR với các quyết định chưa thống nhất: news là nguồn/capability riêng; memo capability hay skill hiện có; tính budget toàn job; answer state khác run state; job API riêng và tham chiếu ChatTurn.
2. Sol chốt contract tối thiểu và ticket có file ownership trước khi Luna coding. Các kiểu dự kiến: ResearchRequest, ResearchBudget, ResearchPlan/Step, ResearchRunState, ResearchEvidenceReference, ResearchFinding, ResearchArtifactManifest.
3. Luna implementation viết domain types/validators/state transitions mới, chỉ thư viện chuẩn và abstractions cần thiết. Không tạo engine tổng quát, plugin runtime hoặc framework mới.
4. Luna test viết test từ các ví dụ/giới hạn nghiệp vụ độc lập: scope/horizon, giá trị budget, dependency/cycle, allowed transitions, completeness, evidence reference, duplicate/request hash semantics. Có negative cases gây sai nghĩa, không chỉ test serialize round-trip.
5. Sol kiểm tra tính đầy đủ, review code, chạy test phù hợp và sửa qua ticket Luna khi cần. Ghi rõ phần unit-testable và phần chưa được chứng minh trước persistence/integration.
6. Bàn giao lại status với danh sách file, lệnh và kết quả kiểm tra, rủi ro còn mở và ticket P2 đầu tiên. Không commit/push hay bật capability trong lô đầu.

Phạm vi file mới được đề xuất cho lô đầu (Sol có thể điều chỉnh trong phạm vi additive):

- backend/ai_chat/domain/research_contracts.py
- backend/ai_chat/application/research/ với validators/state policy cần thiết
- backend/ai_chat/tests_research_contracts.py và tests_research_lifecycle.py
- contracts/ai_chat/research/v1/ cho schema và fixture tách biệt catalog đang phục vụ
- docs/AI_TOOLS/refactor/ADR_R4_ASYNC_RESEARCH_20261005.md
- docs/AI_TOOLS/refactor/R4_PARALLEL_STATUS_20261005.md

Không chỉnh models.py, migrations, urls.py, views.py, service.py, factory.py, catalog.py, routing.py, request_normalization.py hoặc frontend serving trong lô khởi động. Những file đó được Sol lập ticket tích hợp ở các mốc sau với diff hẹp và regression riêng.

## 8 Ngân sách và trải nghiệm sử dụng

Giai đoạn nội bộ dùng quota/credit mô phỏng nếu chưa có bảng giá được chấp nhận, nhưng vẫn thực thi hard caps về token/call/time và ghi usage thật khi có provider call. Các test lô đầu không cần gọi API LLM. Trước call thật, dùng cấu hình riêng R4, không lấy key/model của Trading Agents và không in secret.

Trước chạy nghiên cứu, UI thể hiện phạm vi, as_of, giới hạn và estimate do server cung cấp. Sau admission, job tiếp tục độc lập với kết nối trình duyệt. Trạng thái hiển thị là các bước công việc; không hiển thị chain-of-thought hoặc factual draft chưa kiểm chứng. Cancel requested khác cancelled. Snapshot server là nơi đối chiếu cuối khi event bị mất hoặc reconnect.

Bản báo cáo gồm kết quả theo từng mục tiêu, dữ kiện nền, suy luận có bằng chứng, điểm phản biện, giả định/kịch bản khi được phép, hạn chế và nguồn. Những phần không đủ dữ liệu giữ trạng thái riêng. Không thêm buy/sell/hold, mục tiêu giá hoặc kết luận chắc chắn ngoài hợp đồng sản phẩm gốc.

## 9 Bộ kiểm tra nghiệm thu

| Nhóm | Ca kiểm tra có ý nghĩa | Bằng chứng cần lưu |
|---|---|---|
| Routing và contract | Lookup không bị biến thành research; hỗn hợp giữ đủ mục tiêu; gate-off không gọi provider | Input, plan, admission outcome và call count |
| Evidence và số liệu | Sai kỳ/quý/năm/scope/unit/entity; thiếu toán hạng; graph partial; nguồn xung đột/thu hồi | Gold độc lập, accepted/rejected claims và lý do |
| Synthesis | Phân biệt fact/inference/assumption; phản biện; missing pillar; citation giả hoặc không hỗ trợ claim | Findings có cấu trúc, rubric người review và validator result |
| Job | Duplicate admission/delivery, crash, checkpoint resume, stale worker, cancel ở từng stage, expiry | State/event/attempt trace và artifact count |
| Economics | Reserve cạnh tranh, retry usage, unknown provider outcome, settle/refund reconciliation | Ledger với invariants và cost status |
| Access | Người khác đọc status/artifact/citation; quyền đổi lúc queued/running/read | Test không lộ nội dung/metadata có quyền hạn chế |
| UI | Reload/đóng tab/mất mạng, cancel pending, history và artifact hội tụ | E2E thực tế theo endpoint research |
| Coexistence | R4 tải cao không chiếm hết capacity R1–R3; protected diff không bị ghi đè | Đo queue/latency, regression và baseline comparison |

Hard-zero trên tập nghiệm thu: accepted numeric fact sai, material claim thiếu căn cứ, rò quyền, publish/settle trùng, late worker publish sau cancel, unknown cost thành zero. Đây là ngưỡng của bộ kiểm thử, không phải lời bảo đảm rằng production không bao giờ có lỗi.

J01–J06 của Natural160 hiện là contract/gate cases; giữ bản gate-off và viết positive research cases có nguồn chuẩn riêng. J07–J12 vẫn là trust regression. Runner research phải hiểu job_id, polling/events và artifact; runner chat-turn hiện tại không đủ. Tập đã dùng sửa code phải tách khỏi holdout; mẫu tổng hợp không được ghi là corpus/live evidence.

Mục tiêu enqueue acknowledgement <= 2 giây và completion p95 <= 120 giây lấy từ target spec để đo, chưa là SLA đã đạt. Luôn báo queue wait, worker, end-to-end và cost riêng. Không dùng test SQLite hoặc mock provider để kết luận concurrent production readiness.

## 10 Điều kiện tích hợp và mở capability

Sol chỉ kết luận một mốc đạt khi có artifact/code/test tương ứng và review. Khi cần đổi contract dùng chung, cập nhật ADR, schema, consumer và regression cùng một đơn vị review; không đổi ngầm fixture hoặc số liệu nguồn.

Việc mở R4 nội bộ cần ít nhất durable execution, budget/cancel/recovery, source admission, artifact authorization và positive research acceptance. Public/paid release là quyết định riêng theo tài liệu gốc; không suy ra từ yêu cầu triển khai local này. Feature flags mặc định off và có kill switch riêng R4.

Các vấn đề bên ngoài như thiếu nguồn hoặc chưa có PostgreSQL/Redis test được ghi rõ là dependency. Tiếp tục các phần độc lập; không nới gate để vượt blocker và không yêu cầu người dùng xác nhận lại việc coding/test đã được giao.

Status phải luôn ghi: mốc đang làm, model/effort đã dùng, Fast đã xác minh hay chưa, file ownership, test đã chạy, phần chưa kiểm chứng, protected baseline comparison và công việc kế tiếp. Không tuyên bố R4 hoàn tất dựa trên việc đã tạo plan hoặc agent đã tiếp nhận.
