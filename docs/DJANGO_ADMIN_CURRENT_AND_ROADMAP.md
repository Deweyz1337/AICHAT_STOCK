# Django Admin — Hiện trạng & Roadmap nâng cấp

**Ngày lập:** 2026-07-10  
**Phạm vi:** TRADINGWEB backend Django Admin (không bao gồm custom React admin panel)  
**Đối tượng:** dev, ops, support, người vận hành content/AI

Tài liệu này mô tả **admin đang có**, **ranh giới trách nhiệm**, **khoảng trống**, và **các hạng mục nâng cấp** (user management, nâng cấp Premium, debug, policy CMS, phân quyền).

---

## 1. Tóm tắt điều hành

| Câu hỏi | Trả lời |
|---|---|
| Admin là gì? | **Django Admin** server-rendered, không phải React SPA |
| URL | `/api/v1/<ADMIN_SLUG>/` (env `ADMIN_SLUG`, default local: `admin`) |
| Ai vào được? | User `is_staff=True` (+ permission Django); superuser full access |
| Entry từ product UI? | Có — menu user → “Trang quản trị” nếu `is_staff` và có `admin_url` |
| Quản được data thị trường CLAW? | **Không** — market/screener/financial đọc qua `clawdata` (SQL read-only) |
| “Nâng cấp user” nghĩa là gì? | Grant **AI model entitlement** (tier Premium), không phải billing plan riêng |

**Kết luận ngắn:** Admin hiện tại đủ cho ops kỹ thuật (user, policy JSON, AI entitlements/usage). Chưa đủ UX support/CMS: thiếu shortcut grant Premium trên User, OTP debug, invalidate cache policy, dashboard, và role tách bạch.

---

## 2. Kiến trúc & điểm vào

### 2.1 Cấu hình

| Thành phần | Vị trí | Ghi chú |
|---|---|---|
| `ADMIN_SLUG` | `backend/config/settings.py`, `.env*` | Secret slug trên prod (bắt buộc theo deploy docs) |
| `ADMIN_PATH` | `api/v1/{ADMIN_SLUG}/` | Mount path |
| URL mount | `backend/config/urls.py` | `path(settings.ADMIN_PATH, admin.site.urls)` |
| App | `django.contrib.admin` trong `INSTALLED_APPS` | |
| User model | `accounts.User` (`AUTH_USER_MODEL`) | Email login |

### 2.2 Luồng staff từ frontend

```text
User đăng nhập product (JWT)
  → GET /api/v1/auth/me/
  → UserSerializer: is_staff, is_superuser, admin_url
  → UserMenu: nếu is_staff && admin_url → link /{ADMIN_PATH}
  → Browser mở Django Admin (session login staff riêng)
```

| File frontend | Vai trò |
|---|---|
| `frontend/src/components/auth/UserMenu.tsx` | Link “Trang quản trị” / `nav.adminPanel` |
| `frontend/src/lib/store/authStore.ts` | Type `is_staff`, `is_superuser`, `admin_url` |
| `frontend/src/lib/i18n/translations.ts` | i18n label admin panel |
| `backend/accounts/serializers.py` | `get_admin_url()` → `/{ADMIN_PATH}` chỉ khi staff |

**Lưu ý:** React app **không** có route `/admin` hay CMS SPA. Admin là trang Django tách biệt.

### 2.3 Middleware & bảo mật liên quan

| Hạng mục | Hành vi |
|---|---|
| `ApiSessionGateMiddleware` | Áp dụng path bắt đầu `/api/`; admin cũng nằm dưới `/api/v1/...` — khi bật gate, browser admin cần cookie session API hoặc cần exclude path admin |
| Session admin | Django session + CSRF (khác JWT product API) |
| Prod URL | `https://<host>/api/v1/<ADMIN_SLUG>/` — slug không public |

Checklist deploy: `docs/DIRECT_VPS_DEPLOY.md` (mục Admin panel opens…).

---

## 3. Ranh giới: admin quản gì / không quản gì

### 3.1 Admin **có** trách nhiệm

| Domain | Mô tả |
|---|---|
| Users & social login | Tài khoản, staff flags, preferences, Google link |
| Policy content | Category + policy timeline (CMS tối thiểu) |
| AI model profiles & entitlements | Cấu hình tier, grant Premium, audit |
| AI analysis / chat ops | Runs, usage, cost, slim message/tool views |
| Userdata | Watchlist, view history, saved filters |
| Companies ORM (legacy) | ICB + Company — **chủ yếu phụ thuộc FK userdata**, không phải source of truth product |

### 3.2 Admin **không** phải source of truth

| Domain | Source thật |
|---|---|
| Screener, company detail, candles, financials, health | CLAW DB qua `backend/clawdata/` |
| Statistics / macro / snapshot / footprint… | CLAW queries |
| UI copy / i18n product | `frontend/src/lib/i18n/translations.ts` |
| About / static marketing | Frontend pages + assets |
| Market data backfill | Scripts / management commands / pipelines |

> **Cảnh báo:** Sửa `companies.Company` / ICB trong Django Admin **không** đồng bộ trang screener/company detail (CLAW). Chỉ dùng khi liên quan FK userdata hoặc dữ liệu legacy có chủ đích.

Xem thêm: `ARCHITECTURE.md`.

---

## 4. Hiện trạng theo app (`admin.py`)

### 4.1 `accounts` — `backend/accounts/admin.py`

| Model | Đăng ký | Khả năng hiện tại |
|---|---|---|
| `User` | Có (`UserAdmin` extends `BaseUserAdmin`) | list: email, username, language, currency, verified, active, joined; filter active/staff/language/verified; Preferences: avatar, language, currency, `email_verified_at` |
| `SocialAccount` | Có | provider, provider_user_id, user, email |
| `OTPCode` | **Không** | Model tồn tại (`accounts_otp`) — không surface admin |

**Thiếu so với support thực tế:**

- Cột / filter AI tier (Premium active)
- Inline entitlements trên User
- Actions: mark verified, grant/revoke Premium, disable account
- OTP readonly để debug “không nhận mã”
- Surface rõ `is_2fa_enabled` / `is_sms_enabled` trên list

### 4.2 `policies` — `backend/policies/admin.py`

| Model | Đăng ký | Khả năng hiện tại |
|---|---|---|
| `PolicyCategory` | Có | code, label VI, color, sort_order |
| `Policy` | Có | id, title VI, category, dates; filter category/date; search id/legal_ref |

**API public (read-only, cache):**

- `GET /api/v1/policies/` — cache ~1h  
- `GET /api/v1/policies/{id}/`  
- `GET /api/v1/policies/categories/` — cache ~6h  

**Import:** `python manage.py import_policies` (fixture `policies/fixtures/policies.json`).

**Thiếu:**

- Widget/biên tập i18n thân thiện (hiện JSONField thô)
- Flag `draft` / `published`
- **Invalidate cache** khi save/delete trong admin
- Workflow review / ownership

> Ghi chú docs lịch sử: `docs/POLICY_CONTENT_SOURCE_PLAN.md` từng mô tả policy như placeholder; **implementation hiện tại đã DB + admin + API**. Cần coi admin Policy là CMS tối thiểu đã ship.

### 4.3 `aiagents` — `backend/aiagents/admin.py` (module admin đầy đủ nhất)

| Model | Mức độ |
|---|---|
| `AiModelProfile` | list/filter tier, provider, active, default, priority |
| `AiModelEntitlement` | grant user↔profile; **ghi audit** on save (granted/updated) |
| `AiEntitlementAuditEvent` | readonly audit trail |
| `AnalysisRun` | list + inline events/usage |
| `AnalysisResult`, `AnalysisUsage`, `LlmModelPrice`, `AnalysisDisclaimerAcceptance`, `AgentMemoryEntry` | register mặc định (ít custom) |
| `ChatSession` | list + message inline |
| `ChatMessage` | **slim** — content truncated, không dump full prompt (privacy K27) |
| `ChatToolCall` | slim args/result preview |
| `ChatUsage` | cost rows + action **Show totals for selected rows** |

**Management commands liên quan (CLI, không phải UI admin):**

- `seed_ai_model_profiles`
- `seed_llm_prices`
- `resolve_ai_memory`

**“Nâng cấp user” hiện tại:**

```text
User
  └── AiModelEntitlement (is_active, starts_at, expires_at, granted_by, notes)
        └── AiModelProfile (tier=low|premium, limits, LLM keys…)
              └── AiEntitlementAuditEvent
```

Frontend đọc qua `ai_model_access` trong `/auth/me/` (`aiagents.entitlements.serialize_access_for_user`).

### 4.4 `userdata` — `backend/userdata/admin.py`

| Model | list_display chính |
|---|---|
| `Watchlist` | user, company, added_at |
| `ViewHistory` | user, company, view_count, viewed_at |
| `SavedFilter` | user, name, created_at |

Đủ support nhẹ; chưa aggregate / privacy tooling.

### 4.5 `companies` — `backend/companies/admin.py`

| Model đăng ký | Ghi chú |
|---|---|
| `ICBLevel1` … `ICBLevel5` | hierarchy i18n names |
| `Company` | ticker, exchange, names, ICB, active |

**Models tồn tại nhưng không register admin:** `Article`, `Tag`, `CompanyOwnership`, `CompanySubsidiary`, `CompanyShareholder` (legacy / unused product path).

### 4.6 Không có `admin.py`

| App | Lý do / hệ quả |
|---|---|
| `clawdata` | Read-only market API — không admin CRUD |
| `core` | Health/utils — chưa có ops admin surface |

---

## 5. Ma trận quản lý website (hiện tại)

| Domain website | Qua Django Admin? | Cách vận hành thực tế |
|---|---|---|
| Market / Screener / Statistics / Macro / Snapshot | Không | CLAW + scripts |
| Company pages (product) | Không (ORM ≠ CLAW) | `clawdata` |
| Policy timeline | **Có** | Admin + `import_policies` + public API |
| Users / staff | **Có** | UserAdmin |
| AI Premium access | **Có** (model riêng) | `AiModelEntitlement` |
| AI cost / chat / analysis ops | **Có** | aiagents admin |
| Watchlist / history | **Có** | userdata admin |
| About / brand / UI strings | Không | frontend code/assets |

---

## 6. Điểm mạnh hiện tại

1. URL admin có thể secret hóa (`ADMIN_SLUG`).
2. Staff entry từ product UI có i18n + test `admin_url` (`accounts.tests`).
3. AI ops tương đối chín: entitlement audit, chat cost totals, message slim (privacy).
4. Policy đã DB-backed + public API + import command.
5. Không mở CRUD market CLAW qua admin (tránh ghi nhầm source of truth).

---

## 7. Khoảng trống (gap analysis)

### 7.1 Cao — ảnh hưởng support / hiểu sai ops

| Gap | Chi tiết |
|---|---|
| User chưa là “support console” | Grant Premium nằm app AI riêng; thiếu inline/actions trên User |
| Policy cache | Sửa admin có thể không thấy trên site tới khi hết TTL cache |
| Companies admin gây hiểu nhầm | Có thể tưởng sửa Company = sửa product data |
| Không RBAC nghiệp vụ | Mọi staff dễ bị superuser; chưa group `support` / `ai_ops` / `policy_editor` |

### 7.2 Trung bình — debug & CMS

| Gap | Chi tiết |
|---|---|
| OTP không admin | Khó debug deliver/verify (cần surface readonly + mask) |
| Policy JSON UX | Biên tập viên non-dev dễ vỡ JSON / thiếu key i18n |
| Không draft/publish | Mọi record policy đều public API |
| Analysis/Chat bare models | Một số model register mặc định, UX filter/failed runs chưa tối ưu |
| API session gate vs admin path | Cần verify/exclude khi bật `API_SESSION_GATE_ENABLED` |

### 7.3 Thấp — nice-to-have

| Gap | Chi tiết |
|---|---|
| Không dashboard index | Users 7d, premium active, failed runs 24h, chat cost 24h |
| Không export CSV users/entitlements | |
| Article/Tag dead surface | Model còn, không admin/API product |
| Docs policy plan lệch implementation | Cần sync với hiện trạng DB+admin |

---

## 8. Roadmap nâng cấp (trong Django Admin)

Mục tiêu: **không bắt buộc React admin panel**; nâng Django Admin thành console ops/support đủ dùng.

### Phase A — Support + nâng cấp user (ưu tiên cao)

**Mục tiêu:** Support xử lý user và Premium trong 1–2 click.

| # | Hạng mục | Chi tiết triển khai gợi ý | File chính |
|---|---|---|---|
| A1 | `UserAdmin` list/filter nâng cấp | Cột: staff, 2FA, AI tier hiện tại, verified; filter Premium / unverified / 2FA | `accounts/admin.py` |
| A2 | Inline entitlements trên User | CRUD/view `AiModelEntitlement` ngay change form User | `accounts/admin.py` (+ import models aiagents) |
| A3 | Actions User | Mark email verified; Grant Premium N days; Revoke Premium; Enable/Disable account | `accounts/admin.py` |
| A4 | `granted_by` / notes | Default actor = `request.user`; notes bắt buộc khi grant (khuyến nghị) | `aiagents/admin.py` + actions |
| A5 | OTP admin readonly | Mask code; filter purpose/used/expired; **không** cho tạo OTP tay | `accounts/admin.py` |
| A6 | Policy cache invalidation | `save_model` / `delete_model` / action “Clear policy cache” | `policies/admin.py` |

**Định nghĩa “nâng cấp user” (product):**

```text
Grant AI Premium
  = tạo/cập nhật AiModelEntitlement(is_active=True, model_profile.tier=premium, expires_at=…)
  + AiEntitlementAuditEvent(event_type=granted|updated|revoked)
  → /auth/me ai_model_access phản ánh tier mới
```

Acceptance Phase A:

- [ ] Staff support grant Premium 30 ngày từ User list/detail mà không cần biết tên model nội bộ
- [ ] Revoke Premium có audit
- [ ] OTP debug được (masked) khi user báo không nhận mail
- [ ] Sửa Policy → public API không còn stale quá TTL nhờ invalidate

---

### Phase B — Debug AI & reliability

| # | Hạng mục | Chi tiết |
|---|---|---|
| B1 | `AnalysisRunAdmin` | Filter failed; highlight `error_code` / `error_message`; link `task_id` |
| B2 | Stuck runs | Action cancel (superuser) khi worker chết — chỉ khi có contract an toàn |
| B3 | `ChatUsage` ops | Preset 24h/7d; aggregate by tenant/model (action hoặc custom view) |
| B4 | `LlmModelPrice` | Fieldsets rõ, help_text ảnh hưởng costing |
| B5 | Health / flags surface | Read-only panel: `AI_CHAT_ENABLED`, redis/celery ping (nếu bật AI), health endpoint summary |
| B6 | Requeue run (optional) | Chỉ sau khi task idempotency rõ |

Acceptance Phase B:

- [ ] Ops tìm failed analysis 24h trong < 1 phút
- [ ] Ước lượng chat cost theo selection/date range
- [ ] Biết nhanh AI feature đang on/off mà không SSH đọc `.env` (ít nhất trên staging)

---

### Phase C — Policy CMS & phân quyền

| # | Hạng mục | Chi tiết |
|---|---|---|
| C1 | Policy publish flag | `status` hoặc `is_published`; API public chỉ `published` |
| C2 | i18n editing | Field phẳng `title_vi`… hoặc JSON widget tốt hơn + validation đủ vi/en/cn/tw |
| C3 | Seed Django Groups | `support`, `ai_ops`, `policy_editor` (+ permissions) | command mới |
| C4 | Companies legacy banner | `ModelAdmin` description / disabled add nếu không cần | `companies/admin.py` |
| C5 | Export policy | Admin action export JSON selected |

**Gợi ý Groups:**

| Group | Được làm |
|---|---|
| `support` | View/edit user giới hạn, verify email, OTP view, userdata view |
| `ai_ops` | Entitlements, runs, chat usage, prices, profiles |
| `policy_editor` | Policy + PolicyCategory only |
| Superuser | Toàn quyền — hạn chế số lượng |

Acceptance Phase C:

- [ ] Policy draft không lộ public API
- [ ] Support không cần superuser để làm việc hàng ngày
- [ ] Policy editor không đụng AI cost tables

---

### Phase D — Ops dashboard & export

| # | Hạng mục | Chi tiết |
|---|---|---|
| D1 | Custom admin index | Cards: new users 7d, premium active, failed runs 24h, chat cost 24h |
| D2 | CSV export | Users, entitlements |
| D3 | Ops notes (optional) | Model nội bộ ghi postmortem ngắn |
| D4 | Dev-only tools | Chỉ `DEBUG` hoặc superuser: clear cache local, fake grant — **không** bật impersonate prod |

---

## 9. Việc **không** làm trong Django Admin (trừ khi đổi kiến trúc)

| Ý tưởng | Lý do |
|---|---|
| CRUD market/CLAW data qua admin | Sai source of truth; dùng pipeline/scripts |
| Full React admin SPA (giai đoạn này) | Phase A–C đủ nếu team nhỏ; React chỉ khi non-dev biên tập dày |
| Impersonate user trên production | Rủi ro bảo mật / compliance |
| Billing Stripe full | Chưa có domain billing trong codebase hiện tại |
| Khôi phục Article CMS legacy | Không gắn product path active |

---

## 10. Bảo mật & privacy (giữ khi nâng cấp)

1. **Chat/Analysis admin:** tiếp tục slim — không surface full prompt/tool payload trên list/detail công khai nội bộ rộng.
2. **OTP:** mask hoặc ẩn code; readonly; không admin-create OTP thay user.
3. **`ADMIN_SLUG`:** secret trên prod; không commit slug thật.
4. **Staff flags trên API:** `is_staff` / `is_superuser` expose cho UI link — chấp nhận được; không expose permission matrix chi tiết nếu không cần.
5. **Audit:** mọi grant/revoke Premium / verify thủ công / disable user nên có actor + timestamp (LogEntry Django + entitlement audit).
6. **ApiSessionGate:** document hoặc exclude admin path khi bật gate trên prod.

---

## 11. File map tham chiếu

```text
backend/config/settings.py                 ADMIN_SLUG, ADMIN_PATH
backend/config/urls.py                     mount admin.site.urls
backend/accounts/admin.py                  User, SocialAccount (+ roadmap OTP, actions)
backend/accounts/models.py                 User, OTPCode, SocialAccount
backend/accounts/serializers.py            admin_url, is_staff, ai_model_access
backend/policies/admin.py                  Policy CMS
backend/policies/views.py                  public read + cache
backend/policies/management/commands/import_policies.py
backend/aiagents/admin.py                  AI ops / entitlements / chat usage
backend/aiagents/entitlements.py           serialize access + audit helper
backend/userdata/admin.py                  watchlist / history / filters
backend/companies/admin.py                 legacy ICB / Company
frontend/src/components/auth/UserMenu.tsx  link admin panel
docs/DIRECT_VPS_DEPLOY.md                  deploy checklist admin URL
docs/LOCAL_DEV_RUNBOOK.md                  Chat usages smoke note
ARCHITECTURE.md                            CLAW vs admin boundaries
```

Env examples: `.env.example`, `.env.prod.example`, `.env.vps.example` → `ADMIN_SLUG`.

---

## 12. Gợi ý thứ tự PR

| PR | Nội dung | Phụ thuộc |
|---|---|---|
| PR1 | A5 OTP readonly + A6 policy cache invalidate | Không |
| PR2 | A1–A4 User support console + grant/revoke Premium | PR1 optional |
| PR3 | B1, B3, B4 AI debug/cost | PR2 optional |
| PR4 | C3 groups seed + C4 companies banner | PR2 khuyến nghị |
| PR5 | C1–C2 policy publish + i18n UX | Có thể song song PR4 |
| PR6 | D1 dashboard | Sau khi metrics query ổn định |

Mỗi PR nên có:

- Test admin action / permission (Django `AdminSite` / client staff)
- Ghi chú runbook ngắn trong PR body (ai dùng, click path nào)

---

## 13. Definition of Done (admin “đủ tốt” cho giai đoạn hiện tại)

Admin được coi là **đủ cho ops/support** khi:

1. Support **grant/revoke AI Premium** và **verify email** từ User admin có audit.
2. Debug được OTP (masked) và failed AI runs cơ bản không cần DB shell.
3. Sửa Policy **hiện đúng trên site** (cache invalidate hoặc publish flow rõ).
4. Ít nhất 2 group staff không-superuser làm việc được (`support`, `ai_ops` hoặc `policy_editor`).
5. Companies/CLAW boundary được cảnh báo rõ trong UI admin.
6. Chat admin **không** lộ full conversation content.

Chưa yêu cầu: React admin, billing, CLAW write UI, full CMS media.

---

## 14. Liên quan / docs khác

| Doc | Liên quan |
|---|---|
| `ARCHITECTURE.md` | API shell, CLAW source of truth |
| `docs/DIRECT_VPS_DEPLOY.md` | `ADMIN_SLUG`, checklist admin URL |
| `docs/LOCAL_DEV_RUNBOOK.md` | Chat usages admin smoke |
| `docs/POLICY_CONTENT_SOURCE_PLAN.md` | Lịch sử quyết định policy source (cần đọc kèm §4.2) |
| `docs/AI_TOOLS_CHATBOT_DESIGN.md` | Chat cost / admin rollups design notes |
| `TRADINGAGENTS_INTEGRATION_CONTEXT.md` | Entitlement admin, premium grant notes |

---

## 15. Lịch sử tài liệu

| Ngày | Thay đổi |
|---|---|
| 2026-07-10 | Bản đầu: audit hiện trạng + roadmap Phase A–D (user, upgrade Premium, debug, policy, roles) |
