# R4 — hướng dẫn bảo trì và mở rộng

Cập nhật: 2026-10-08. Tài liệu này mô tả mã đang có, điểm sửa và cách kiểm chứng. Lịch sử triển khai và bằng chứng từng đợt nằm trong [R4_CONTINUATION_20261008.md](R4_CONTINUATION_20261008.md); thiết kế tổng thể vẫn theo các ADR/kế hoạch R4 trong thư mục này.

**Chỉ dẫn mới nhất của người dùng: tạm gác provider, xây phần xung quanh trước.** Dùng `config.settings_research_sources` cho công việc hiện tại. Profile này không đọc `provider.json`, không tạo synthesizer và từ chối POST tạo job model trước admission. Giữ nguyên các job provider thất bại và khoản giữ ngân sách chưa đối soát của đợt trước. Không reset quota gate, thử model hay sửa cấu hình Chat để chạy luồng nguồn.

## 1. Phạm vi đang sử dụng được

| Luồng | Kết quả | Model | Lưu ở đâu |
|---|---|---|---|
| Fixture độc lập | Báo cáo DEMO tổng hợp, có nhãn fixture | Bộ giả lập | DB R4 fixture |
| Chuẩn bị nguồn thật | Bộ ô số liệu, trích đoạn, vị trí nguồn và phần thiếu | Không gọi | `ResearchPreparation`, DB R4 nội bộ |
| Job nghiên cứu thật | Pipeline có lease, checkpoint, artifact, đối soát | Adapter đã có; đang tạm gác | `ChatResearchRun` và các bảng liên quan |

Bộ nguồn dùng trạng thái `ready`, `partial`, `empty`. `ready` chỉ nói đủ bằng chứng cho các ô/trích đoạn đã yêu cầu. Nó không có `findings`, không phải artifact nghiên cứu, không cấp `answer_state=full`, không xác nhận tính đầy đủ của toàn bộ BCTC.

Giới hạn nguồn hiện tại: policy ghim một phiên bản SSI năm 2025, corpus được duyệt và principal `1`. Kỳ năm, hợp nhất, VND; tối đa hai doanh nghiệp cho mẫu câu hỏi hiện có. Giao diện chọn SSI. Chỉ dùng nguồn có ngày công bố chính thức, đủ quyền và liên kết về Markdown gốc bất biến. Chưa tự mở rộng toàn corpus, graph/R3, dữ liệu hiện tại hoặc nhận định triển vọng.

Acceptance nguồn thật hiện tại: `dividends_paid`, `repayments_of_borrowings`, `margin_lending` có đủ ô/trích đoạn yêu cầu; `net_revenue`, `total_assets` trả `empty` với missing roots còn nguyên. Năm bản đã được lưu/mở lại trong DB nội bộ R4. Trạng thái job/model/economics/quota gate trước và sau giống nhau. Đây là kết quả của policy và dữ liệu đang có, không phải tuyên bố hai chỉ tiêu còn lại không tồn tại trong BCTC.

Kiểm chứng cuối đợt: **138/138** tests trên PostgreSQL/Redis riêng; **119/119** hồi quy Chat/R3 thuần, không DB hoặc R4 runtime; browser nguồn thật và fixture đều qua. Không gọi provider; không có artifact model thật mới. Các bản kiểm chứng và phạm vi riêng nằm trong `output/r4_surrounding_20261008/acceptance_summary.json`.

## 2. Bản đồ mã — sửa ở đâu

Các đường dẫn dưới đây tính từ thư mục gốc repository.

| Phần | File chính | Trách nhiệm / điểm sửa |
|---|---|---|
| Request/plan/budget/run | `backend/ai_chat/domain/research_contracts.py` | Frozen records, giới hạn cứng, parser strict, hash request; không nới policy version âm thầm |
| Lease/cost | `domain/research_execution.py` | Fencing, allowance, trạng thái chi phí, settlement |
| Bằng chứng/artifact | `domain/research_evidence.py` | Requirement, reference, observation, quyền, finding, manifest |
| Bộ nguồn | `domain/research_preparation.py` | Snapshot bất biến; request/policy hash, hạn dùng, bằng chứng và gap |
| Guard | `application/research/evidence.py` | Admission, quyền hiện tại, citation, khớp text/value, phân biệt đủ/thiếu |
| Chuẩn bị nguồn | `application/research/preparation.py` | Retrieve/admit không model; revalidation và bản văn kiểm tra |
| Mẫu câu hỏi | `application/research/live.py` | `QUESTIONS`, `requirements_for`, compiler và factory server-owned |
| Nguồn thật | `infrastructure/research_sources.py` | Kết nối chỉ đọc, policy, projection→typed cell→raw row→file gốc |
| Job owner | `infrastructure/research_repository.py` | Transaction/lock, admission/outbox, attempts, checkpoint, publication, recovery, status/history |
| Owner bộ nguồn | `infrastructure/research_preparation_repository.py` | Dedup, quota, hash, quyền khi save/read; lịch sử không trả raw source |
| Provider để sau | `infrastructure/research_model.py` | Config riêng, adapter bounded, closed evidence IDs, usage/receipt; không cần sửa để chạy bộ nguồn |
| Queue | `infrastructure/research_transport.py` | Redis stream riêng, delivery/reclaim/ack; DB giữ quyền điều phối |
| Lưu trữ | `research_store/models.py`, `research_store/migrations/` | App label **`ai_chat_research`**, chỉ đăng ký trong profile riêng |
| HTTP | `research_store/views.py`, `backend/config/urls_research_local.py` | Session/CSRF, owner từ server, request strict, phân trang |
| UI độc lập | `research_store/templates/research/local.html` | Chọn nội dung/ngày, chuẩn bị nguồn, mở lại, lịch sử, polling/cancel job |
| Card Chat | `frontend/src/pages/company/ResearchJobCard.tsx` | Có scaffold, chưa mount vào Chat đang phục vụ |
| Settings | `backend/config/settings_research_{test,local,internal,sources,live}.py` | Test/fixture, state-source chung, nguồn riêng và model riêng |

Các đường dẫn ngắn trong bảng thuộc `backend/ai_chat/`. Dữ liệu ứng dụng không được chuyển vào `.env` chính, settings Chat, Trading Agents hoặc app knowledge để tiện chạy R4.

## 3. Chạy phần nguồn không cần provider

Từ `backend`, dùng môi trường Python của repository:

```powershell
$env:R4_SOURCES_ENABLED = 'true'
..\.venv\Scripts\python.exe manage.py migrate --settings=config.settings_research_sources --noinput
..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8002 --settings=config.settings_research_sources
```

Mở `http://127.0.0.1:8002/research`. Dùng tài khoản trong DB R4 nội bộ đã được provision. Nếu tạo DB mới, tạo user trong profile này rồi chạy `provision_research_owner USERNAME --settings=config.settings_research_sources`; cập nhật `principal_ids` trong policy theo PK thật của user sau khi xác nhận phạm vi nguồn được phép. User ID từ request không có thẩm quyền.

| Cấu hình | Giá trị / ý nghĩa |
|---|---|
| `R4_SOURCES_ENABLED=true` | Bật riêng UI/API chuẩn bị nguồn; các giá trị khác giữ gate đóng |
| `R4_LOCAL_DATABASE` | Tùy chọn DB riêng; đường dẫn phải nằm dưới `output/r4_live_20261008/local/` |
| State/auth mặc định | `output/r4_live_20261008/local/research.sqlite3`, thuộc R4 |
| Source policy | `output/r4_live_20261008/source_policy.json`; không chứa API key |
| Warehouse | `R4_KNOWLEDGE_HOST/PORT/DB/USER/PASSWORD`; mặc định loopback `15434` và DB knowledge evaluation đã chỉ định |
| Kết nối nguồn | `default_transaction_read_only=on`, statement timeout 5s, connect timeout 5s; xác minh `SHOW transaction_read_only` |
| Cookies | `r4_live_session`, `r4_live_csrf`; tách cookie Chat và fixture |
| Provider | `RESEARCH_MODEL_CONFIG={}`, `RESEARCH_SOURCE_ONLY_MODE=True`; không đọc file provider |
| Quota bộ nguồn | `RESEARCH_PREPARATION_DAILY_LIMIT=20`, cửa sổ trượt 24h, theo owner; giới hạn cấu hình 1–100 |

SQLite nội bộ chỉ phục vụ kiểm tra tuần tự. Các cam kết khóa đồng thời được kiểm chứng bằng PostgreSQL riêng, không suy ra từ SQLite. Thay profile không tự cấp quyền vào nguồn, không khởi động lại R3 và không ghi warehouse.

## 4. Luồng chuẩn bị nguồn và các điểm kiểm tra

1. HTTP kiểm tra đăng nhập, CSRF, mode và owner hiện tại. JSON tối đa 32 KiB; dùng đúng `research-request/v1`, không thêm principal/model/evidence do client chỉ định.
2. `requirements_for` biên dịch mẫu được phép thành hai root mỗi doanh nghiệp: `metric:<ticker>:<metric>` và `excerpt:<ticker>:<metric>`. Chỉ instant metrics dùng kỳ đầu=cuối là 31/12.
3. Factory tạo source adapter từ policy server; không import adapter provider. Kiểm tra key đã lưu trước retrieve. Cùng key + cùng semantic request trả bản cũ sau revalidation; cùng key + nội dung khác trả `request_conflict`.
4. Kiểm tra quota trước I/O, rồi đọc tối đa 32 candidate mỗi root và 128 bằng chứng toàn bộ. Luồng retrieve/admit có hạn kiểm tra hợp tác 60s; từng truy vấn nguồn chịu timeout 5s. Revalidation cuối khi lưu cũng thực hiện truy vấn chỉ đọc. Đây là endpoint đồng bộ, chưa phải queue job cho chuẩn bị nguồn.
5. Admission kiểm tra nguồn, axes, official publication day <= `as_of`, quyền access/process/persist/raw/derived display, owner/source epochs và exact coverage. Source adapter giữ conflicts thành gap; không chọn một số theo thứ tự hay recency.
6. Snapshot có SHA-256 canonical JSON và hạn dùng tối đa 24h, không dài hơn bất kỳ grant đã nhận. Owner row lock chặn race key/quota khi lưu trên PostgreSQL. Kiểm tra lại owner sau source validation.
7. Mỗi lần mở hoặc replay đều xác minh hash, request binding, policy hash, lifetime, current source grant và source epoch. Nguồn bị thu hồi/thay đổi không được hiển thị. Snapshot đã hết hạn không được gia hạn bằng replay; muốn chuẩn bị lại phải dùng key mới.

Không tạo `ChatResearchRun`, reservation, attempt, settlement hay published research artifact cho thao tác này. Không suy ra “chi phí nguồn bằng 0”: `model_calls=0` chỉ xác nhận không gọi model; DB/file reads vẫn sử dụng tài nguyên. Quota bộ nguồn tính cả kết quả `empty`; replay bản cũ không tăng số bản.

Nếu HTTP bị mất sau khi lưu, gửi lại **cùng** key để nhận bản cũ. UI lưu payload đang gửi và ID cuối cùng theo principal; mở lại kiểm tra quyền từ server. Lưu giữa chừng chỉ có thể lặp các lần đọc nguồn, không lặp tác động provider. Chưa có lease/resume cho từng bước source preparation; nếu chưa lưu thành công thì chuẩn bị lại từ đầu.

## 5. API và phân trang

Tất cả endpoint nằm dưới `/api/v2/ai/`. Endpoint dữ liệu cần session và owner đã provision; POST cần CSRF. Response dữ liệu có `Cache-Control: private, no-store`.

| Endpoint | Hành vi |
|---|---|
| `GET research-capabilities` | `enabled/live_enabled` dành cho tạo báo cáo; `preparation_enabled` riêng cho nguồn. Source profile trả `provider_deferred` nhưng vẫn cho chuẩn bị nguồn |
| `POST research-preparations` | 201 lưu mới; 200 replay; response gồm manifest, hash, source_state, duplicate, model_calls=0, rendered_text |
| `GET research-preparations/<uuid>` | Mở snapshot sau khi kiểm tra lại nguồn và quyền |
| `GET research-preparations?limit=20&before=<uuid>` | Metadata bộ nguồn của owner: câu hỏi, as_of, source_state, thời điểm chuẩn bị, expired |
| `POST research-jobs` | Luồng admission cũ; source profile trả 503 `provider_deferred` trước reserve/job/model |
| `GET research-jobs?limit=20&before=<uuid>` | Metadata job của owner, trạng thái và error_code; không trả draft hay provider credentials |
| `GET research-jobs/<uuid>?after=0` | Snapshot hiện tại và trang sự kiện |
| `POST research-jobs/<uuid>/cancel` | Yêu cầu hủy, tăng cancellation epoch; worker/đối soát hoàn tất sau đó |
| `GET research-jobs/<uuid>/artifact` | Chỉ artifact đã publish, hash/quyền/nguồn/hạn dùng còn đúng |

Hai lịch sử dùng keyset theo `(timestamp, UUID)` giảm dần, giới hạn 1–50. `next_cursor=null` là hết trang; UUID làm cursor phải thuộc owner đang đăng nhập. Bản mới được thêm giữa hai lần lấy trang không làm lặp/mất các bản cũ hơn boundary. Lịch sử chỉ là metadata; trạng thái quyền nguồn mới nhất chỉ được xác nhận lúc mở bản. Không dùng lịch sử như chứng nhận một snapshot còn hợp lệ.

Sự kiện job: tối đa 128 mỗi trang. **`sequence` là sự kiện cuối đã trả**, không phải toàn bộ head. `latest_sequence` là head trong DB; `has_more=true` yêu cầu tiếp tục lấy `after=sequence`, kể cả job đã terminal. Không nhảy `after` lên `latest_sequence` khi còn backlog. Cursor vượt head trả 400. UI riêng đã xử lý drain; khi mount/tái sử dụng card Chat phải giữ quy tắc này.

Request ví dụ (không đưa keys/owner/policy vào JSON):

```json
{
  "schema_version": "research-request/v1",
  "request_id": "YOUR_NEW_UUID", "idempotency_key": "YOUR_NEW_UUID",
  "question": "Tóm tắt cổ tức đã trả và trích đoạn nguồn.",
  "entity_ids": ["SSI"], "as_of": "2026-10-08",
  "period_start": "2025-01-01", "period_end": "2025-12-31",
  "answer_kind": "factual_memo", "horizon_months": null,
  "locale": "vi", "timezone": "Asia/Ho_Chi_Minh"
}
```

Shapes được khai báo trong `contracts/ai_chat/research/v1/research_evidence.schema.json`: `preparation`, `preparation_response`, `preparation_history`, `job_history`, `status`. Schema chỉ chứng nhận hình dạng; guard quyết định quyền, nguồn và ý nghĩa.

## 6. Thêm câu hỏi hoặc nguồn mới

**Thêm metric/câu hỏi:** thêm mapping vào `QUESTIONS`, quyết định year/instant; kiểm tra compiler roots/budget, `metric_terms` và quy tắc coordinate trong `bind_cell`. Không đổi nhãn R1 rồi coi projection là nguồn. UI lấy lựa chọn câu hỏi từ mapping server. Thêm unit cases cho đúng/sai row, cột năm trước, đơn vị, consolidated, ngày công bố và conflict; chạy acceptance chỉ đọc với nguồn gốc của metric mới. Nếu metric không có bằng chứng đạt chuẩn thì giữ `empty/partial`.

**Thêm phiên bản nguồn:** policy phải ghim version→SHA-256, đúng corpus/principal và processing rights. Kiểm tra official publication day của chính phiên bản; không dùng ingestion date/`known_as_of` nội bộ thay ngày công bố. Corpus có 1.103 active/published/accepted versions không đồng nghĩa tất cả có đủ clock/rights. Đợt hiện tại chỉ một phiên bản được ghim.

**Hai dạng tọa độ đang đọc:** note-table dùng `table_contract.raw_markdown` với typed row/column; statement-page dùng parent/page và typed `source_line`. Đều phải chứng minh ô thô, normalized Decimal, row/column meaning, kỳ và source page. Margin còn yêu cầu carrying amount, closing position và loan-table family. Markdown gốc nằm trong workspace, <=10 MiB, bytes SHA khớp; page phải xuất hiện trong tài liệu. CRLF chỉ được chuẩn hóa khi so text, không thay bytes hash.

**Graph/R3:** thêm một source port riêng sau release/coverage gate R3; không dùng graph hoặc metadata annotation như grant. Kết quả phải đi qua consumer admission hiện có. Đợt này không sửa source/publish/migration của R3.

**Provider về sau:** chỉ bổ sung qua `ResearchSynthesisPort`/factory live và config R4 riêng. Model chọn IDs trong bằng chứng đã đóng; server dựng fact từ observation, không cho model chứng nhận text/value mới. Giữ cap input/output, one-call/no auto retry, safe usage receipt, quota gate và unknown-cost hold. Không tự đổi policy `r4-internal-hard-caps/v1`; schema/domain/test phải thay cùng nhau nếu cần một version mới. Chưa bật lại provider chỉ để kiểm tra các phần trong tài liệu này.

## 7. Job, phục hồi và ngân sách — giữ nguyên khi mở rộng

Job admission lưu run/reservation/outbox trong một transaction. Worker acquire/renew lease có epoch; prepare attempt giữ allocation trước effect; mark dispatched trước I/O. Receipt confirmed còn bền sau crash được reuse thay vì gọi provider lại. Checkpoint chỉ chấp nhận bước có durable confirmed output. Validating→publishing→completed chỉ sau xác minh artifact và current source rights.

Cancellation hoặc owner/source epoch đổi sẽ chặn output/publication, nhưng không xóa usage thực đã biết. Chi phí `unknown` không được biến thành `not_sent` hoặc confirmed-zero. Refund chỉ sau attempt set đóng và đủ receipt. `internal_credit` là quota nội bộ; không phải hóa đơn provider. Hai job provider thất bại cũ vẫn giữ pending hold; chuẩn bị nguồn không tác động chúng.

Outbox có thể giao lặp; lease fencing chặn effect lặp. Recovery có số lần/batch bound và DLQ; Redis stream dùng namespace riêng. Chưa chứng nhận scheduler/capacity/retention production. Dùng `research_fixture_worker` cho fixture, `research_worker` chỉ cho live model profile khi đã có điều kiện chạy lại provider. Không chạy worker model trong source profile.

`research_worker.validate_mode` từ chối source profile trước khi tạo repository, recover hoặc dispatch. Guard này bảo vệ job model cũ khi chọn nhầm settings, ngoài guard ở HTTP/factory. Khi thêm profile mới, kiểm tra cả ba điểm này, không chỉ nút UI.

## 8. Kiểm thử không cần provider

Từ `backend`, kiểm tra guard/API với nguồn giả có kiểm soát:

```powershell
..\.venv\Scripts\python.exe manage.py test ai_chat.tests_research_preparation ai_chat.tests_research_api --settings=config.settings_research_test --noinput
..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings_research_test
```

SQLite sẽ skip hai ca preparation concurrency. Để xác minh khóa, recovery, delivery bằng dịch vụ thật dùng harness riêng từ repository root:

```powershell
$env:R4_TEST_OUTPUT_ROOT = 'D:\VSCode\AICHAT_STOCK\output\r4_surrounding_20261008'
.\.venv\Scripts\python.exe scripts/check_r4_persistence.py
node scripts/check_r4_sources_ui.cjs
node scripts/test_r4_ui.cjs
```

Harness PostgreSQL 17 tạo cluster/port/role/DB mới dưới output; Redis dùng image đã có, container/port/namespace riêng và dừng dịch vụ mình tạo trong finally. Nó không kết nối DB knowledge. Provider tests dùng doubles, không gọi model thật. Browser sources dùng DB R4 mới nhưng đọc nguồn SSI thật với read-only warehouse đang có; server chặn mọi gọi provider qua requests. Chrome/Playwright có sẵn, không tải browser.

Browser nguồn kiểm tra admission, replay, reload, history, ngày trước công bố giữ gap, mở lại và POST job model bị chặn. Ca denied-read UI là HTTP 403 có kiểm soát; backend kiểm tra revocation thực trên source double. Không biến các ca này thành acceptance model/holdout/toàn corpus.

Hồi quy Chat/R3 thuần chạy không DB, không `.env`, không R4 runtime; bổ sung test `ai_chat.tests_list_operation_scope`. Các module storage test R4 phải `SkipTest` trước khi import models nếu app riêng chưa đăng ký. Tham khảo harness `output/r4_surrounding_20261008/check_coexistence.py` của đợt này.

Không sửa cache shared frontend để chạy build. Nếu cần typecheck/bundle card về sau và gặp EPERM, dùng `--tsBuildInfoFile` và `--outDir` trong `output/...`; tham khảo log và lệnh của đợt live trước. Đợt nguồn này dùng Django template, chưa mount card vào Chat.

## 9. Checkpoint và rollback

Checkpoint mới tại `output/r4_surrounding_20261008/`, tạo **trước** khi sửa phần ứng dụng. `checkpoint.json` ghi pre/post hash, các file R4 sở hữu và hash nguồn được bảo vệ; backup không chứa DB, session hay API key. Checkpoint đợt trước giữ nguyên.

```powershell
.\.venv\Scripts\python.exe scripts/check_r4_surrounding_checkpoint.py --verify
# Chỉ chạy khi muốn rollback nguồn của đợt này:
.\.venv\Scripts\python.exe scripts/check_r4_surrounding_checkpoint.py --rollback
```

Rollback kiểm tra toàn bộ post hash trước bất kỳ lần ghi nào, từ chối nếu có sửa mới, rồi khôi phục/xóa đúng file nguồn trong manifest. Không xóa đệ quy, không reset Git tree, không chạm file R3 hay runtime DB. Dừng server R4 trước rollback. Migration 0005 là bảng mới riêng; rollback nguồn không xóa bảng/bản dữ liệu và không đảo migration để tránh mất snapshot. Nếu cần rollback DB thì tạo backup riêng và xử lý migration trong một yêu cầu cụ thể.

Không dùng manifest đợt cũ để ghi đè đợt mới. Với thay đổi tiếp theo, tạo checkpoint mới có danh sách ownership rõ ràng; nếu hash từ chối thì xem diff và rebase thay đổi, không tắt guard. Workspace có nhiều thay đổi R3 từ trước nên không commit toàn bộ bằng một thao tác chung.

## 10. Chẩn đoán và việc tiếp theo

| Dấu hiệu | Kiểm tra / hành động |
|---|---|
| `research_gated` | Đúng profile, biến opt-in và fixture/live modes không xung đột |
| `authentication_required` / `authorization_changed` | Session của DB R4, active user, owner.allowed, auth/policy epochs; không sửa epoch bằng JSON |
| `source_forbidden` | Policy có/parse được, principal/corpus/version/hash và current rights; không hiển thị lại snapshot cũ |
| `source_changed` | Hash manifest, policy hoặc source epoch; tạo bản mới sau khi rà soát, không sửa manifest tại chỗ |
| `source_expired` | Hạn 24h và grants; key mới để chuẩn bị lại, không gia hạn bản cũ |
| `empty/partial` | Kiểm tra official day/as_of, exact axes và conflicts; missing IDs vẫn phải giữ |
| `preparation_quota` | 20 bản/24h theo owner; replay đúng key trước, không tự nâng quota để bypass |
| `dependency_error` / `deadline_exceeded` | Warehouse loopback, timeout và số candidate; giữ read-only, không chuyển sang DB Chat |
| `provider_deferred` | Trạng thái mong đợi của source profile; tiếp tục chuẩn bị nguồn |
| Job terminal nhưng thiếu events | Drain `has_more` từ `sequence`; không dùng head làm cursor |

Bằng chứng acceptance ở `output/r4_surrounding_20261008/`: logs PostgreSQL, browser/ảnh UI, real source package, coexistence và checkpoint. Đọc `acceptance_summary.json` để phân biệt tests, doubles, nguồn thật và số model calls.

Sau đợt này, mở rộng kiểm tra clock/rights/cell cho từng nguồn và thêm holdout độc lập; nếu nhu cầu source preparation vượt endpoint đồng bộ thì thiết kế queue/lease riêng với quota/retention. Tích hợp card vào main Chat cần kiểm tra auth/CSRF/cursor, nguồn hiện tại và positive model/cost/latency acceptance khi provider được tiếp tục. Các phần release P0–P6 chưa đủ không được chứng nhận bằng thành công fixture hoặc bộ nguồn.
