# Security Fix Implementation Plan

## 1. Mục tiêu

Triển khai các bản vá bảo mật thuộc hai nhóm:

- **Bắt buộc trước deploy:** có khả năng ảnh hưởng trực tiếp tới tài khoản, thông tin xác thực, session, secret hoặc production transport.
- **Nên vá sớm:** chưa phải điều kiện chặn deploy, nhưng có thể làm yếu OTP, quota, tính sẵn sàng hoặc quyền sử dụng dịch vụ.

Kế hoạch này dựa trên kết quả Codex Security tạm thời ngày 2026-07-15. Các mục đang chờ validation đầy đủ phải được kiểm tra lại trong lúc triển khai, nhưng không được làm chậm nhóm bắt buộc.

## 1.1. Phạm vi bằng chứng hiện tại

Không được hiểu toàn bộ finding trong repository là finding đã tồn tại trên VPS.

- Repository local đang ở commit `bc0f4e31d06c3244d06dce4aa40081e7ec46391b` và có nhiều thay đổi chưa commit.
- GitHub Action chỉ deploy commit/ref được checkout khi chạy `workflow_dispatch`; thay đổi local chưa commit không thể được deploy bởi workflow này.
- Deployment hiện không lưu `GITHUB_SHA` trên VPS và health endpoint trả version cố định, nên chưa xác định được revision production từ website.
- Chưa có SSH/read-only spot-check trực tiếp bên trong VPS.

| Nhóm bằng chứng | Trạng thái |
|---|---|
| HTTP homepage trả SPA 200 thay vì redirect | Đã xác nhận trực tiếp trên production |
| Google OIDC dùng client ID placeholder | Đã xác nhận trực tiếp trên production |
| HTTPS API cookie flags, API headers và invalid-origin CORS | Đã xác nhận trực tiếp trên production; các control này đang hoạt động |
| 2FA PATCH, OIDC linking, avatar, password policy, refresh lifecycle, rate limit, DEBUG default, premium entitlement | Đã xác minh bằng code trace hoặc reproduction local |
| X-Forwarded-Proto behavior thực tế, environment-file mode, systemd UMask và AI artifact mode | Chưa xác nhận bên trong VPS |
| Các tính năng AI mới/chưa commit | Không được giả định là đã deploy |

Mỗi finding phải được gắn một trong bốn nhãn trước khi đóng:

- `confirmed_on_production`
- `confirmed_in_repo_not_proven_deployed`
- `production_config_only`
- `unknown_requires_vps_spotcheck`

## 2. Nguyên tắc triển khai

- Mỗi workstream có PR và rollback riêng.
- Không thay đổi hợp đồng API ngoài phạm vi cần thiết nếu chưa có migration frontend tương ứng.
- Không kiểm thử bằng tài khoản, OTP, email hoặc dữ liệu thật trên production.
- Test động được chạy bằng tài khoản fixture và dịch vụ mock.
- Secret không xuất hiện trong log, test artifact, commit hoặc GitHub Actions output.
- Bản vá auth phải có negative test chứng minh đường bypass cũ bị từ chối.
- Chỉ deploy production sau khi test local, staging và kiểm tra cấu hình deploy đều đạt.

## 3. Thứ tự thực hiện

| Wave | Nội dung | Mức ưu tiên | Điều kiện triển khai |
|---|---|---|---|
| -1 | Deployment provenance và VPS read-only spot-check | Bắt buộc | Thực hiện trước khi kết luận finding nào đang có trên VPS |
| 0 | HTTPS, proxy trust và production fail-closed | Bắt buộc | Thực hiện đầu tiên |
| 1 | 2FA, OIDC và avatar | Bắt buộc | Sau Wave 0 |
| 2 | Password, refresh session và secret permissions | Bắt buộc | Có thể song song một phần với Wave 1 |
| 3 | Rate limit và resource gate | Bắt buộc | Trước khi mở public traffic |
| 4 | OTP atomicity, identity collision và premium entitlement | Nên vá sớm | Ngay sau deploy an toàn |
| 5 | Saved filters, AnySearch và cache controls | Nên vá sớm | Sau khi validation bổ sung hoàn tất |

---

# Wave -1 - Deployment Provenance Và VPS Spot-Check

## SEC-000: Xác định chính xác revision và cấu hình đang chạy

**Trạng thái:** chưa có release provenance và chưa spot-check trực tiếp VPS.

**File dự kiến:**

- `.github/workflows/deploy-prod.yml`
- `.github/workflows/vps-security-spotcheck.yml` (mới)
- `backend/core/views.py`
- `backend/core/tests.py`
- `docs/DIRECT_VPS_DEPLOY.md`

**Thực hiện:**

- [ ] Khi deploy, ghi `GITHUB_SHA` vào `/opt/tradingweb/RELEASE_SHA`.
- [ ] Truyền release SHA rút gọn vào runtime hoặc đọc file provenance trong health endpoint.
- [ ] Health response chỉ trả revision, không trả branch secret, environment hoặc filesystem path.
- [ ] Tạo workflow manual `vps-security-spotcheck.yml` dùng cùng GitHub Environment và SSH secrets.
- [ ] Workflow spot-check chỉ chạy lệnh read-only và không restart service, migrate database hoặc sửa permission.
- [ ] Redact toàn bộ secret; chỉ xuất tên setting boolean, mode/owner, hash và trạng thái service.
- [ ] Lưu spot-check artifact kèm workflow run ID, release SHA và timestamp.

**Nội dung spot-check bắt buộc:**

- [ ] `RELEASE_SHA` và SHA của các file auth/deploy trọng yếu.
- [ ] Nginx config thực tế qua `nginx -T`, đã loại certificate/private path không cần thiết.
- [ ] Systemd unit thực tế qua `systemctl cat`.
- [ ] Mode/owner của `/etc/tradingweb/backend.env`, không đọc nội dung.
- [ ] Mode/owner của AI artifact root và một file fixture không nhạy cảm.
- [ ] Giá trị boolean của `DEBUG`, API session gate và các feature flag liên quan; không in secret.
- [ ] Trạng thái/health của backend, chat worker, Celery và Redis.

**Acceptance criteria:**

- Có thể đối chiếu một GitHub Actions run với đúng SHA đang chạy trên VPS.
- Spot-check workflow không có bước ghi file, restart, deploy hoặc database mutation.
- Log không chứa secret value, token, cookie, OTP, database URL hoặc private key.
- Mỗi finding trong báo cáo được phân loại theo bằng chứng production/repository.

---

# Wave 0 - Production Transport Và Fail-Closed

## SEC-001: Chuyển toàn bộ HTTP sang HTTPS

**Liên quan:** DEDUP-044.

**Trạng thái bằng chứng:** `confirmed_on_production`.

**File dự kiến:**

- `deploy/direct/nginx.tradingweb.conf`
- `scripts/deploy_direct.sh`
- `docs/DIRECT_VPS_DEPLOY.md`

**Thực hiện:**

- [ ] Port 80 chỉ phục vụ `/.well-known/acme-challenge/`.
- [ ] Mọi request HTTP còn lại trả `301` hoặc `308` sang cùng host/path trên HTTPS.
- [ ] Không proxy request body HTTP vào Django trước khi redirect.
- [ ] Thêm header HSTS tại HTTPS edge sau khi xác nhận HTTPS hoạt động ổn định.
- [ ] Đảm bảo SPA và API đều nhận các header tối thiểu: HSTS, nosniff, frame protection và referrer policy.

**Acceptance criteria:**

- `http://trading.panvnstock.com/` không còn trả SPA với status 200.
- HTTP login, OTP, media và chat đều redirect trước khi tới upstream.
- HTTPS homepage và API có HSTS nhất quán.
- ACME renewal vẫn hoạt động.

## SEC-002: Không tin X-Forwarded-Proto từ Internet client

**Liên quan:** DEDUP-045, DEDUP-046, DEDUP-047.

**Trạng thái bằng chứng:** code/config path đã xác minh; `unknown_requires_vps_spotcheck` đối với config thực tế đang load.

**File dự kiến:**

- `deploy/direct/nginx.tradingweb.conf`
- `backend/config/settings.py`

**Thực hiện:**

- [ ] Xóa map giữ lại giá trị `$http_x_forwarded_proto` từ client.
- [ ] Với direct VPS, đặt `X-Forwarded-Proto $scheme`.
- [ ] Nếu sau này có load balancer, chỉ tin header từ IP/proxy được xác định rõ.
- [ ] Giữ `SECURE_PROXY_SSL_HEADER` chỉ khi Nginx luôn ghi đè header.
- [ ] Thêm test cấu hình chứng minh header client không thể đổi trạng thái secure của request.

**Acceptance criteria:**

- HTTP request có `X-Forwarded-Proto: https` vẫn bị redirect ở edge.
- Login, OTP và chat không thể được xử lý qua plaintext.
- HTTPS request vẫn được Django nhận diện là secure.

## SEC-003: Production settings phải fail-closed

**Liên quan:** DEDUP-026.

**Trạng thái bằng chứng:** reproduction local đã xác nhận default fail-open; giá trị production thực tế cần spot-check.

**File dự kiến:**

- `backend/config/settings.py`
- `.env.prod.example`
- `.env.vps.example`
- `scripts/deploy_direct.sh`
- `.github/workflows/deploy-prod.yml`

**Thực hiện:**

- [ ] Đổi mặc định `DEBUG` thành `False`.
- [ ] Khi production, dừng startup nếu thiếu `SECRET_KEY`, database credentials hoặc origin bắt buộc.
- [ ] Dừng deploy nếu `DEBUG=True`.
- [ ] Chạy `manage.py check --deploy --fail-level WARNING` hoặc check tương đương có chọn lọc.
- [ ] Không dùng Django fallback secret trên production.

**Acceptance criteria:**

- Bỏ biến `DEBUG` vẫn cho kết quả `False`.
- Production có `DEBUG=True` không thể deploy/start.
- Thiếu secret bắt buộc tạo lỗi rõ ràng nhưng không in giá trị secret.

---

# Wave 1 - 2FA, OIDC Và Upload

## SEC-004: Chỉ cho phép thay đổi 2FA qua flow OTP

**Liên quan:** DEDUP-001.

**Trạng thái bằng chứng:** `confirmed_in_repo_not_proven_deployed`.

**File dự kiến:**

- `backend/accounts/serializers.py`
- `backend/accounts/views.py`
- `backend/accounts/tests.py`
- `frontend/src/pages/Profile.tsx`

**Thực hiện:**

- [ ] Loại `is_2fa_enabled` khỏi field writable của profile serializer.
- [ ] Tạo hoặc giữ endpoint chuyên biệt cho enable/disable 2FA.
- [ ] Disable 2FA chỉ thành công sau OTP đúng, chưa hết hạn và đúng purpose.
- [ ] Không dựa vào frontend để bảo vệ state transition.

**Acceptance criteria:**

- PATCH `/api/v1/auth/me/` với `is_2fa_enabled=false` bị bỏ qua hoặc trả 400.
- OTP sai/hết hạn không thay đổi trạng thái 2FA.
- Flow hợp lệ trên UI vẫn hoạt động.

## SEC-005: Ngăn OIDC account pre-hijacking

**Liên quan:** DEDUP-019, DEDUP-020.

**Trạng thái bằng chứng:** logic repository đã xác minh; OIDC placeholder là `confirmed_on_production`; linking behavior production chưa được thử.

**File dự kiến:**

- `backend/accounts/views.py`
- `backend/accounts/models.py`
- `backend/accounts/tests.py`
- `.env.example`
- `.env.vps.example`

**Thực hiện:**

- [ ] Callback Google bắt buộc `email_verified == true`.
- [ ] Không tự động liên kết Google identity với tài khoản local chỉ dựa trên email.
- [ ] Tài khoản local đã tồn tại phải đăng nhập hoặc thực hiện flow xác nhận liên kết.
- [ ] Ràng buộc social identity theo `issuer + subject`, không theo email thay đổi được.
- [ ] Giữ state, nonce, PKCE, issuer và audience validation.
- [ ] Thay placeholder production Google client ID/secret bằng cấu hình thực tế ngoài repository.

**Acceptance criteria:**

- Claim email chưa verified bị từ chối.
- Google callback với email trùng tài khoản local chưa liên kết không tự đăng nhập tài khoản đó.
- Social account đã liên kết bằng issuer/subject vẫn đăng nhập bình thường.
- Không ghi authorization code, token hoặc client secret vào log.

## SEC-006: Chuẩn hóa avatar thành ảnh an toàn

**Liên quan:** DEDUP-002.

**Trạng thái bằng chứng:** `confirmed_in_repo_not_proven_deployed`; không upload payload lên production.

**File dự kiến:**

- `backend/accounts/views.py`
- `backend/accounts/models.py`
- `backend/accounts/tests.py`
- `deploy/direct/nginx.tradingweb.conf`

**Thực hiện:**

- [ ] Decode file bằng Pillow và gọi verify/load trên ảnh thực.
- [ ] Chặn ảnh vượt giới hạn pixel, byte và dimension.
- [ ] Re-encode sang JPEG/WebP/PNG do server chọn.
- [ ] Tạo filename ngẫu nhiên phía server; không giữ extension từ client.
- [ ] Loại metadata không cần thiết.
- [ ] Media response có `nosniff`; cân nhắc domain media riêng sau này nếu cần.

**Acceptance criteria:**

- HTML bytes khai báo `image/jpeg` bị từ chối.
- File hợp lệ được lưu bằng định dạng và extension do server kiểm soát.
- Không có file `.html`, `.svg` hoặc active content trong avatar storage.

---

# Wave 2 - Password, Session Và Secret Permissions

## SEC-007: Dùng đầy đủ password policy

**Liên quan:** DEDUP-021, DEDUP-022, DEDUP-023.

**Trạng thái bằng chứng:** reproduction local và code trace đã xác nhận.

**File dự kiến:**

- `backend/accounts/password_validators.py`
- `backend/accounts/serializers.py`
- `backend/accounts/views.py`
- `backend/accounts/tests.py`
- `frontend/src/pages/ForgotPassword.tsx`
- `frontend/src/pages/ChangePassword.tsx`

**Thực hiện:**

- [ ] Thay no-op common password validator bằng validator chuẩn của Django.
- [ ] Gọi `validate_password(new_password, user)` trong reset và change password.
- [ ] Chuẩn hóa lỗi validation giữa registration/reset/change.
- [ ] Chỉ dùng frontend validation cho UX; server vẫn là nguồn quyết định.

**Acceptance criteria:**

- `password` và `12345678` bị từ chối nhất quán.
- Password hợp lệ vẫn đăng ký, reset và thay đổi thành công.
- Reset token không bị consume khi password mới không đạt policy.

## SEC-008: Thu hồi session sau reset/change password

**Liên quan:** DEDUP-010, DEDUP-011.

**Trạng thái bằng chứng:** token lifecycle trong repository đã xác minh; chưa dùng session production.

**File dự kiến:**

- `backend/accounts/views.py`
- `backend/accounts/models.py` hoặc session model mới nếu cần
- `backend/accounts/tests.py`

**Thực hiện tối thiểu:**

- [ ] Blacklist toàn bộ outstanding refresh token của user sau reset/change password.
- [ ] Không ảnh hưởng tới access token quá thời hạn 15 phút hiện tại, trừ khi bổ sung session version.
- [ ] Làm refresh rotation thành thao tác consume-and-issue nguyên tử.
- [ ] Từ chối replay refresh token sau khi đã rotate.

**Không làm trong wave này:**

- Không cần UI quản lý từng thiết bị.
- Không cần hệ thống session microservice.

**Acceptance criteria:**

- Refresh token cấp trước reset/change password không thể mint access token mới.
- Hai refresh request đồng thời chỉ có một request tạo session thay thế hợp lệ.
- Logout hiện tại vẫn hoạt động.

## SEC-009: Bảo vệ production environment file

**Liên quan:** DEDUP-048.

**Trạng thái bằng chứng:** deployment docs/config có default không an toàn; mode file thực tế là `unknown_requires_vps_spotcheck`.

**File dự kiến:**

- `scripts/deploy_direct.sh`
- `docs/DIRECT_VPS_DEPLOY.md`
- `deploy/direct/*.service`

**Thực hiện:**

- [ ] Tạo `/etc/tradingweb/backend.env` với owner/group xác định và mode `0600` hoặc `0640`.
- [ ] Deployment kiểm tra mode/owner trước khi restart.
- [ ] Không source production secrets trước bước cài dependency.
- [ ] Không in file hoặc environment ra log.

**Acceptance criteria:**

- User local ngoài owner/group không đọc được file.
- Các systemd service vẫn đọc được environment.
- Deploy thất bại nếu permission rộng hơn policy.

## SEC-010: Bảo vệ AI artifacts trên filesystem

**Liên quan:** DEDUP-050.

**Trạng thái bằng chứng:** deployment default đã xác minh; effective UMask và file mode trên VPS chưa xác nhận.

**File dự kiến:**

- `deploy/direct/tradingweb-celery-ai.service`
- `scripts/deploy_direct.sh`
- `backend/aiagents/runtime.py`

**Thực hiện:**

- [ ] Thêm `UMask=0077` cho AI worker.
- [ ] Tạo artifact root bằng mode `0700` hoặc `0750`.
- [ ] File kết quả mới có mode `0600`.
- [ ] Chạy migration permissions cho artifact hiện có bằng script idempotent.

**Acceptance criteria:**

- Tài khoản local không thuộc nhóm không thể đọc artifact.
- Nginx tiếp tục chặn `/media/aiagents/`.
- Worker vẫn có quyền đọc/ghi cần thiết.

---

# Wave 3 - Rate Limit Và API Resource Gate

## SEC-011: Thay rate-limit identity có thể giả mạo

**Liên quan:** DEDUP-024, DEDUP-025.

**Trạng thái bằng chứng:** đã reproduction local; cần release SHA để biết implementation này có trên VPS hay chưa.

**File dự kiến:**

- `backend/clawdata/middleware.py`
- `backend/config/settings.py`
- `backend/clawdata/tests.py`
- `deploy/direct/nginx.tradingweb.conf`

**Thực hiện tối thiểu:**

- [ ] Không coi cookie tùy ý là danh tính hợp lệ nếu không có chữ ký/server record.
- [ ] Dùng Nginx `limit_req` theo IP cho public API hoặc Redis counter dùng chung.
- [ ] Loại module-global dictionary không có giới hạn.
- [ ] Thiết lập TTL và cardinality bound cho counter.
- [ ] Tách bootstrap/session cookie khỏi mục đích authentication.

**Acceptance criteria:**

- Đổi cookie liên tục không reset request allowance.
- Nhiều Gunicorn worker cùng dùng một quota.
- Sau TTL, key được xóa khỏi storage.
- Health/bootstrap có quota riêng để không bị tự khóa.

---

# Wave 4 - Các Bản Vá Nên Thực Hiện Sớm

## SEC-012: Atomic OTP attempt và send throttle

**Liên quan:** DEDUP-003 đến DEDUP-008.

**Trạng thái bằng chứng:** transaction gap đã xác minh trong repository; chưa chạy concurrency test với production PostgreSQL.

**File dự kiến:**

- `backend/accounts/utils.py`
- `backend/accounts/views.py`
- `backend/accounts/models.py`
- `backend/accounts/tests.py`

**Thực hiện:**

- [ ] Dùng transaction + `select_for_update`, conditional update hoặc atomic counter.
- [ ] Kiểm tra, tăng attempt và consume OTP trong cùng transaction.
- [ ] Send cooldown cũng dùng atomic admission.
- [ ] Giữ riêng purpose và user binding.
- [ ] Đổi OTP generator sang `secrets` trong cùng PR vì chi phí thấp, dù không phải lỗi khẩn cấp.

**Acceptance criteria:**

- N request đồng thời không vượt quá số attempt cấu hình.
- Một OTP chỉ consume thành công một lần.
- Hai send request đồng thời chỉ tạo/gửi một OTP trong cooldown.

## SEC-013: Ngăn collision giữa email và username

**Liên quan:** DEDUP-012.

**Trạng thái bằng chứng:** ORM/data-constraint path đã xác minh; cần audit dữ liệu VPS trước migration.

**File dự kiến:**

- `backend/accounts/serializers.py`
- `backend/accounts/backends.py`
- `backend/accounts/tests.py`
- migration kiểm tra dữ liệu nếu cần

**Thực hiện:**

- [ ] Username mới không được trùng case-insensitive với email hiện có.
- [ ] Email mới không được trùng case-insensitive với username hiện có.
- [ ] Login backend xử lý ambiguity có kiểm soát thay vì để `MultipleObjectsReturned`.
- [ ] Chạy audit dữ liệu trước khi thêm constraint/migration.

**Acceptance criteria:**

- Không thể tạo collision mới.
- Tài khoản có dữ liệu collision cũ vẫn có kế hoạch khắc phục.
- Login không trả 500 khi có dữ liệu mơ hồ.

## SEC-014: Revalidate premium entitlement trên mỗi lượt chat

**Liên quan:** DEDUP-028.

**Trạng thái bằng chứng:** code path đã xác minh; tính năng/revision đang chạy trên VPS chưa xác định.

**File dự kiến:**

- `backend/aiagents/chat_views.py`
- `backend/aiagents/chat_services.py`
- `backend/aiagents/entitlements.py`
- `backend/aiagents/tests_chat_api.py`

**Thực hiện:**

- [ ] Resolve entitlement hiện tại trước mỗi provider-backed turn.
- [ ] Không coi `ChatSession.model_profile_key/model_tier` là authorization state.
- [ ] Khi entitlement hết hạn, downgrade hoặc yêu cầu chọn model hợp lệ.
- [ ] Có cơ chế invalidation khi admin revoke entitlement.

**Acceptance criteria:**

- Session premium cũ không dùng model premium sau expiry/revoke.
- Session owner và tenant isolation vẫn được giữ.
- Free session không bị gián đoạn ngoài thay đổi model hợp lệ.

---

# Wave 5 - Resource Và Availability Hardening Sớm

Các mục trong wave này cần hoàn tất validation trước khi merge nhưng đã đủ cơ sở để chuẩn bị implementation.

## SEC-015: Giới hạn saved filters

**Liên quan:** DEDUP-027, validation chưa hoàn tất tại thời điểm lập kế hoạch.

**File dự kiến:**

- `backend/userdata/models.py`
- `backend/userdata/serializers.py`
- `backend/userdata/views.py`
- `backend/userdata/tests.py`

**Thực hiện:**

- [ ] Giới hạn số filter trên mỗi user.
- [ ] Giới hạn kích thước/depth của JSON.
- [ ] Thêm pagination cho list endpoint.
- [ ] Trả lỗi 400/413 rõ ràng khi vượt giới hạn.

## SEC-016: Giới hạn response từ AnySearch/LLM provider

**Liên quan:** DEDUP-033, DEDUP-040, DEDUP-041; validation chưa hoàn tất.

**File dự kiến:**

- `backend/aiagents/anysearch_client.py`
- `backend/aiagents/chat_llm.py`
- `backend/aiagents/tests.py`
- `backend/aiagents/tests_chat.py`

**Thực hiện:**

- [ ] Streaming read với hard byte limit.
- [ ] Giới hạn decoded/decompressed bytes.
- [ ] Timeout tổng ngoài connect/read inactivity timeout.
- [ ] Chặn JSON depth/row count vượt ngưỡng.
- [ ] Hủy request và giải phóng worker khi vượt budget.

## SEC-017: Chuẩn hóa cache key và giới hạn query cost

**Liên quan:** DEDUP-042, DEDUP-043; validation chưa hoàn tất.

**File dự kiến:**

- `backend/clawdata/cache.py`
- `backend/clawdata/views.py`
- `backend/clawdata/queries.py`
- `backend/clawdata/tests.py`

**Thực hiện:**

- [ ] Cache key chỉ gồm query parameter có ý nghĩa đã allowlist.
- [ ] Reject unknown parameters thay vì đưa vào cache key.
- [ ] Giới hạn `offset`, `limit` và query complexity.
- [ ] Không cache payload quá kích thước quy định.
- [ ] Tách Redis cache khỏi Celery broker/result nếu production hiện đang dùng chung instance/db và blast radius đáng kể.

---

# 6. Test Plan Tổng Hợp

## Backend

- [ ] Chạy `backend/accounts/tests.py`.
- [ ] Chạy `backend/userdata/tests.py`.
- [ ] Chạy `backend/clawdata/tests.py`.
- [ ] Chạy các test AI liên quan.
- [ ] Bổ sung PostgreSQL integration test cho transaction/race; không chỉ dùng SQLite.
- [ ] Cấp quyền tạo test database cho role test riêng, không cấp cho production role.

## Frontend

- [ ] Login password thường.
- [ ] Login có 2FA.
- [ ] Google OIDC success/error/link flow.
- [ ] Forgot password và change password.
- [ ] Profile enable/disable 2FA.
- [ ] Avatar upload hợp lệ và file giả mạo.

## Deployment/Staging

- [ ] Release SHA trên health khớp GitHub Actions run được chọn.
- [ ] VPS spot-check artifact đã được review và không chứa secret.
- [ ] HTTP luôn redirect tại edge.
- [ ] Client không spoof được forwarded scheme.
- [ ] Cookie vẫn `Secure`, `HttpOnly`, `SameSite=Lax`.
- [ ] Invalid CORS origin không có ACAO.
- [ ] `backend.env` và AI artifact permissions đạt policy.
- [ ] Google redirect dùng client ID thật và callback staging đúng.
- [ ] Không gửi email/OTP thật ngoài mailbox test.

## Negative Tests Bắt Buộc

- [ ] Profile PATCH không đổi được 2FA.
- [ ] Google email trùng local account không tự link.
- [ ] Avatar HTML giả MIME bị từ chối.
- [ ] Refresh token cũ không dùng được sau reset.
- [ ] Cookie rotation không reset rate limit.
- [ ] Concurrent OTP không vượt attempt/cooldown.
- [ ] Premium session cũ không vượt entitlement hiện tại.

---

# 7. Rollout Và Rollback

## Rollout

1. Thêm release provenance và chạy VPS read-only spot-check.
2. Đối chiếu release SHA, file hash và effective config với repository.
3. Deploy Nginx transport changes và xác nhận certificate/redirect.
4. Deploy production fail-closed checks.
5. Deploy account/OIDC/avatar changes lên staging.
6. Chạy migration/audit identity nếu có.
7. Deploy session, password và permission changes.
8. Deploy rate limiting với ngưỡng quan sát trước khi siết.
9. Deploy các wave resource/AI sau khi hoàn tất validation.

## Rollback

- Nginx: giữ config trước đó nhưng không rollback về phục vụ SPA qua HTTP; sửa lỗi HTTPS trực tiếp.
- OIDC: có feature flag tạm tắt Google login thay vì quay lại auto-link không an toàn.
- Rate limit: điều chỉnh ngưỡng hoặc bypass nội bộ có kiểm soát, không quay lại cookie tùy ý.
- Permission migration: rollback service config không được nới file secret thành world-readable.
- Database migration: luôn có backup và dry-run query kiểm tra collision trước khi áp dụng constraint.

---

# 8. Definition Of Done

Một mục chỉ được đánh dấu hoàn tất khi:

- [ ] Code review và security review đều đạt.
- [ ] Positive test và negative test đều đạt.
- [ ] Không có secret hoặc dữ liệu người dùng trong test artifacts.
- [ ] Staging verification đạt với cấu hình gần production.
- [ ] Có rollback rõ ràng.
- [ ] Tài liệu deploy và env example được cập nhật.
- [ ] Release SHA và GitHub Actions run được ghi nhận.
- [ ] Finding được gắn nhãn production/repository/unknown theo bằng chứng.
- [ ] Kết quả Codex Security được chạy lại cho file/path đã sửa.
- [ ] Production smoke test chỉ dùng thao tác an toàn và tài khoản test được phê duyệt.
