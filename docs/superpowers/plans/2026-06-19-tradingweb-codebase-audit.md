# TRADINGWEB — Codebase Audit & Tổng hợp phản biện

> **Ngày:** 2026-06-19
> **Phạm vi:** `C:\Users\WE\Projects\TRADINGWEB` (backend Django + DRF, frontend React/Vite)
> **Mục đích:** Ghi lại toàn bộ phát hiện từ hai lượt audit (độc lập + phản biện), đã verify từng claim với codebase thật, kèm bằng chứng `file:dòng` và mức độ chính xác.
> **Quy ước mức độ:** 🔴 Critical · 🟠 High · 🟡 Medium · 🟢 Low · ❌ Sai · ⚠️ Nói quá

---

## 0. Tóm tắt điều hành

Repo: 2159 file tracked, ~54 MB, working tree **sạch** → nghĩa là toàn bộ "rác" dưới đây đã bị commit vào lịch sử git.

Hai lượt audit cho kết quả bổ sung cho nhau:
- **Lượt 1 (độc lập)** phát hiện nhóm **vệ sinh repo / rò rỉ dữ liệu** mà lượt 2 bỏ sót.
- **Lượt 2 (phản biện)** phát hiện nhóm **bug logic runtime + bảo mật auth** chi tiết hơn, nhưng có 2 claim sai hẳn và vài cái nói quá.

**Kết luận:** Báo cáo audit gốc **dùng được, đáng ưu tiên fix**, nhưng **không tin cậy 100%**. Trước khi sửa, phải verify từng claim — đặc biệt 2 cái sai hẳn (OIDC state/nonce, P-3 slice) phải rút ra.

| Khía cạnh | Đánh giá |
|---|---|
| Độ phủ (coverage) | Tốt — bắt được nhiều bug thật (race condition, validator no-op, XSS, insecure cookie, PRNG yếu, rò rỉ dữ liệu) |
| Độ chính xác (precision) | Khá — ~85% claim đúng; 2 sai hẳn + vài nói quá |
| Phân loại mức độ | Trung bình — B-1 bị đẩy lên High, P-3 sai bản chất |
| Bằng chứng (traceability) | Tốt — đa số kiểm chứng được qua `file:dòng` |
| Thiếu sót lớn | Có — báo cáo gốc bỏ qua toàn bộ nhóm dữ liệu/secrets/repo hygiene (Chrome profile, data blob, tmp files) |

---

## 1. Vệ sinh repo & Rò rỉ dữ liệu (NHÓM BỊ BÁO CÁO GỐC BỎ SÓT — nghiêm trọng nhất)

### 🔴 R1. Toàn bộ profile Chrome đã commit vào git
- `.local-run/chrome-debug*/` chứa **1280 file**, trong đó:
  - `Default/Network/Cookies` — cookie phiên đăng nhập
  - `Default/Login Data`, `Login Data For Account` — **mật khẩu đã lưu của trình duyệt**
  - `Default/History`, `Web Data`, `Account Web Data`
- Bất kỳ ai clone repo đều có được dữ liệu duyệt web. Nếu repo từng push remote → **coi như đã lộ** → đổi mật khẩu các tài khoản đã lưu trong Chrome đó.
- **Khắc phục:** `git filter-repo` xóa khỏi lịch sử (không chỉ `rm`), force-push; thêm `.local-run/` vào `.gitignore`.

### 🔴 R2. Dữ liệu crawl khổng lồ commit thẳng vào repo
- `backend/data/fiinprox_trading_stats.jsonl` — **90 MB**
- `backend/data/fiinprox_valuation.jsonl` — **67 MB**
- `backend/data/fiinprox_trading_stats.csv` — 33 MB
- `backend/data/fiinprox_valuation.csv` — 28 MB
- `output/index_backfill/import_index.sql` — **36 MB**
- Git không phù hợp lưu blob dữ liệu cỡ này → phình repo, chậm mọi thao tác clone/checkout.
- **Khắc phục:** chuyển sang git-LFS hoặc lưu ngoài repo (object storage / thư mục ignored), `git rm --cached` + `filter-repo`.

### 🟠 R3. 43 file rác ở root đã commit
- 22 file `tmp_audit*.sql` + `tmp_audit_raw.sql`, `tmp_check.py`, `tmp_debug_adj.sql`, `tmp_fix_total_value.sql`, `tmp_investigate.sql`, `tmp_reset.sql`, `tmp_verify_*.sql`, `tmp_prop_check.sql`
- `scratch_db_check.sh/.sql`, `scratch_deploy_ic.sh`, `scratch_run_ic.sh`, `scratch_spot_check.sh`, `scratch_unit_probe.sh`
- `patch_vps_rounding.py`, `patch_vps_writers.py`, `repair_refetch.py`, `repair_verify_tick.py`, `batch_repair.py`, `verify_fix.py`, `vpol.py`, `test_db.py`
- `after_phase2.json`, `after_phase3.json`, `baseline_before.json`
- Đây là artifact điều tra/sửa lỗi một lần nhưng bị commit thành lịch sử vĩnh viễn; nhiều file tham chiếu schema/vai trò DB thật → lộ cấu trúc nội bộ.
- **Khắc phục:** xóa/tách, không để lẫn production code.

### 🟠 R4. `output/` (189 file) đã commit
- Toàn bộ probe SQL/JSON của pipeline `ssi_backfill` (`check_*.sql`, `verify_*.sql`, `vps_*.sql`, `import_*.sql`) + `index_backfill/*.json`.
- **Khắc phục:** thêm `output/` vào `.gitignore`, `git rm --cached -r output/`.

### 🟡 R5. `.gitignore` không khớp thực tế
- Có `.env`, `scratch/` nhưng **thiếu** `.local-run/`, `output/`, `tmp_*`, `scratch_*`, `*.jsonl`, `backend/data/*.csv`, `.kiro/`.
- Có comment `# *.json <-- Commented out: unsafe, ignores package.json` — đúng không nên ignore `*.json`, nhưng vì thiếu pattern cụ thể nên `output/*.json` vẫn lọt.
- **Khắc phục:** bổ sung các pattern trên vào `.gitignore`.

### 🟡 R6. `legacy/archived_scaffold/` (83 file) nằm trong repo
- Code scaffold cũ đã lưu trữ nhưng vẫn chiếm chỗ và gây nhầm lẫn khi search.
- **Khắc phục:** tách ra nhánh `archive` riêng hoặc submodule, không nằm trên `main`.

---

## 2. Bảo mật (Security)

### S-1 · 🟠 DEBUG mặc định True — ✅ ĐÚNG
`backend/config/settings.py:44`
```python
DEBUG = get_env_bool('DEBUG', True)
```
Nếu prod quên set `DEBUG=False` → leak stack trace, expose admin, bỏ qua HSTS/SSL/secure cookies.
**Khắc phục:** default `False`, hoặc `raise ImproperlyConfigured` nếu thiếu env var.

### S-2 · 🟠 SECRET_KEY có fallback hardcoded — ✅ ĐÚNG
`backend/config/settings.py:41`
```python
SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-fallback-key')
```
**Khắc phục:** bỏ fallback; `raise` nếu thiếu `SECRET_KEY`.

### S-3 · 🟠 Refresh token cookie `secure=False` cố định — ✅ ĐÚNG (2 chỗ)
`backend/accounts/views.py:268` (login) và `views.py:299` (refresh) — cả hai đều `secure=False`.
Token 30 ngày gửi qua HTTP.
**Khắc phục:** `secure=not settings.DEBUG`.

### S-4 · 🔴 `_temp_tokens` dict module-level KHÔNG TTL — ✅ ĐÚNG, NGHIÊM TRỌNG HƠN BÁO CÁO
`backend/accounts/views.py` — `_temp_tokens[temp_token] = {'user_id':..., 'remember_me':...}`
- Báo cáo nói "không expiry" → **đúng và còn nặng hơn**: dict entry **không có field `expires_at`/`created_at` nào cả** → không có cơ chế expire, chỉ clear khi `pop` khi verify hoặc khi process restart.
- Reset/verify token tồn tại **vô thời hạn** đến khi restart.
**Khắc phục:** lưu vào Redis với TTL 5 phút (đã có `django_redis` sẵn).

### S-5 · 🟠 `DEFAULT_PERMISSION_CLASSES = [AllowAny]` — ✅ ĐÚNG
`backend/config/settings.py:232-234` — View mới mặc định public. Khoảng 30+ endpoint trong `clawdata/views.py` còn dùng `permission_classes = []`.
**Khắc phục:** default `IsAuthenticated`; whitelist các endpoint thực sự public.

### S-6 · 🟠 Không throttle trên login/register/OTP — ✅ ĐÚNG
`backend/accounts/views.py:179-226, 413-429` — `RegisterView`/`LoginView`/OTP không có `throttle_classes`.
**Bổ sung ngữ cảnh:** có sẵn `ApiSessionGateMiddleware` rate-limit, nhưng nó in-memory (xem R7) → không đúng với nhiều worker.
**Khắc phục:** `DEFAULT_THROTTLE_CLASSES` + per-IP throttle (dùng Redis).

### S-7 · 🟠 `CommonPasswordValidator` no-op — ✅ ĐÚNG
`backend/accounts/password_validators.py:20-28`
```python
class CommonPasswordValidator:
    def validate(self, password, user=None):
        pass  # ← không làm gì
```
**Khắc phục:** thay bằng `django.contrib.auth.password_validation.CommonPasswordValidator`.

### S-8 · 🟠 Reset password chỉ check `len < 8`, bỏ validator — ✅ ĐÚNG
`backend/accounts/views.py:559-571` — không gọi `validate_password(new_password, user=user)`.
**Khắc phục:** gọi `validate_password()` đầy đủ.

### S-9 · 🟠 XSS qua `dangerouslySetInnerHTML` — ✅ ĐÚNG
`frontend/src/pages/CompanyDetail.tsx:1493, 1591` — render `company?.description` / `company?.history` không sanitize.
**Khắc phục:** `DOMPurify.sanitize()` hoặc render plain text.

### S-10 · 🟡 OTP sinh bằng `random.choices` (không CSPRNG) — ✅ ĐÚNG
`backend/accounts/utils.py:23`
```python
code = ''.join(random.choices(string.digits, k=6))
```
**Khắc phục:** `secrets.choice(string.digits)`.

### S-11 · 🟡 Access token JWT lưu trong Zustand (JS memory) — ✅ ĐÚNG
`frontend/src/lib/store/authStore.ts:24` — `accessToken` trong store → XSS có thể đọc được.
**Khắc phục:** httpOnly cookie hoặc service worker vault (đang dùng refresh trong httpOnly cookie rồi → nên nhất quán cho access).

### S-12 · 🟠 `ProtectedRoute` tồn tại nhưng KHÔNG dùng — ✅ ĐÚNG
`frontend/src/App.tsx` — không import `ProtectedRoute`; `/profile`, `/change-password` (dòng 99, 101) trần, không bảo vệ.
**Khắc phục:** wrap các route cần auth bằng `ProtectedRoute`.

### ❌ S-OIDC-claim · "Google OIDC không kèm state/nonce" — SAI HOÀN TOÀN
Đây là claim sai lớn nhất trong báo cáo gốc. Thực tế:
- `views.py:589-601` sinh `state`, `nonce`, PKCE `verifier`/`challenge`.
- `_set_oidc_cookies` (dòng 117-130) set 3 HttpOnly cookie.
- Callback (dòng 632-641) **validate state** so khớp cookie.
- `_verify_google_id_token` (dòng 174) **check nonce**.
→ OIDC là phần **được làm khá kỹ**. Claim phải rút khỏi báo cáo.

> ⚠️ Vấn đề OIDC **thật** (báo cáo nêu ở B-6, đúng): `_unique_username_from_email` (154-161) + `filter(email).first()` rồi `create_user` **không atomic** → race tạo 2 user trùng email/OIDC. Nên nối B-6 vào đây.

### R7 · 🟠 Rate-limit middleware in-memory — sai với nhiều worker (phát hiện độc lập)
`backend/clawdata/middleware.py:15` — `_requests` là `dict` in-memory. `.env.vps.example` set `GUNICORN_WORKERS=3` → mỗi worker process có dict riêng → `API_RATE_LIMIT_PER_MINUTE=120` thực tế thành 120×3 = 360/phút.
Ngoài ra `middleware.py:77` key = `REMOTE_ADDR:cookie` — sau proxy mọi request cùng `REMOTE_ADDR` (IP proxy/127.0.0.1) → gộp bucket sai hoặc dễ spoof.
**Khắc phục:** chuyển sang Redis (đã có sẵn) + đọc `X-Forwarded-For` từ proxy tin cậy.

---

## 3. Lỗi runtime (Bugs)

### B-1 · ⚠️ `ORDER BY (...) {order}` f-string SQL — ĐÚNG nhưng NÓI QUÁ mức độ
`backend/clawdata/moneyflow_queries.py:367, 436-459`
```python
order = 'DESC' if direction == 'buy' else 'ASC'
cursor.execute(f"""... ORDER BY (...) {order} ...""", [...])
```
- `order` là hằng số tĩnh từ if/else, **không phải user input** → hiện tại an toàn, không inject được.
- Là **code smell / mìn chậm**: sửa sau mà nhét biến động vào sẽ thành injection. Nên xếp **Medium**, không High.
- Cùng pattern: `factor_ic/loader.py:114,167,213`, `factor_ic_queries.py:52,130,226`, `moneyflow_queries.py:360,438`.
**Khắc phục:** 2 SQL tĩnh chọn bằng if/else, hoặc `WHERE`/`ORDER BY` cố định + params.

### B-2 · 🟠 view_count read-modify-write race — ✅ ĐÚNG
`backend/userdata/views.py:67-73`
```python
obj, created = ViewHistory.objects.get_or_create(..., defaults={'view_count':1})
if not created:
    obj.view_count += 1
    obj.save()
```
**Khắc phục:** `F('view_count') + 1` trong transaction.

### B-3 · 🟡 `Company.objects.get(ticker=...)` không try/except → 500 — ✅ ĐÚNG
`backend/userdata/views.py:29, 66`
**Khắc phục:** `get_object_or_404`.

### B-4 · ⚠️ `load_panel` truy cập `panels['close']` không check → KeyError — CÓ THỂ ĐÚNG, CHƯA CHỨNG MINH ĐỦ
`backend/clawdata/factor_ic/loader.py` ~dòng 250 (`all_dates = panels['close'].index`).
- Báo cáo không chỉ rõ `load_panel` có early-return khi thiếu `close` hay không. Tôi không thấy guard rõ ràng → **có khả năng đúng nhưng cần kiểm tra thêm**, không nên khẳng định chắc.

### B-5 · 🟡 `_yoy` trả None khi `abs(prev) < 1` — ✅ ĐÚNG
`backend/clawdata/big_snapshot_queries.py:39-43`
```python
def _yoy(cur, prev):
    if cur is None or prev is None or abs(prev) < 1:
        return None
    return cur / prev - 1
```
Earnings < 1 (tỷ VND) bị coi missing.
**Khắc phục:** dùng epsilon hoặc so sánh với 0 sau scale.

### B-6 · 🟠 OIDC user creation không atomic — ✅ ĐÚNG (xem S-OIDC-claim)
`backend/accounts/views.py:693-711` — `filter().first()` rồi `create` không `get_or_create`/`transaction.atomic` → `IntegrityError` 500 khi race.
**Khắc phục:** `get_or_create` + catch `IntegrityError` (hoặc `update_or_create` cho `SocialAccount` như đã dùng).

### B-7 · 🟡 Hardcode 2025/2024 — ✅ ĐÚNG, có ngữ cảnh
`backend/clawdata/big_snapshot_queries.py:66-69`
```python
end_2025 = by_month.get((2025, 12))
end_2024 = by_month.get((2024, 12))
year_2025 = end_2025[1] / end_2024[1] - 1 if ... else None
```
Có thể chủ ý (năm tài chính cố định), nhưng **sẽ lỗi/không cập nhật khi sang 2026**. Báo cáo xếp Medium hợp lý.

### B-8 · 🟡 `compute_factor_ic.py:287` nhãn `rank_ic_mean` = `ir_stats['ic_mean']` — CÓ CƠ SỞ, CHƯA CHẮC
Dòng `'rank_ic_mean': ir_stats['ic_mean']` đúng là ghi nhãn có thể gây nhầm Pearson vs rank IC. Cần xem `ir_stats` thực ra tính gì mới kết luận chắc — báo cáo khẳng định hơi nhanh.

---

## 4. Hiệu năng (Performance)

### P-1 · 🟠 `max_page_size = 20000` — ✅ ĐÚNG, đúng mức
`backend/core/pagination.py:11`
**Khắc phục:** hạ xuống ~500-1000. (Lớp `LargePagination` đã có `max_page_size=500` đúng chuẩn.)

### P-2 · ⚠️ Big Snapshot nhiều round-trip — ĐÚNG nhưng mô tả mơ hồ
`backend/clawdata/big_snapshot_queries.py:1156-1188` — `fetch_big_snapshot` gọi ~9 sub-query nối tiếp trong 1 cursor.
- Báo cáo nói "60s timeout" gây hiểu lầm: `statement_timeout='60s'` là **per-statement**, không phải tổng. Vấn đề thật là **9 round-trip nối tiếp** trong 1 request.
**Khắc phục:** tách endpoint, cache, materialized view.

### ❌ P-3 · "Load tất cả công ty rồi slice `[:30]`" — SAI BẢN CHẤT
`big_snapshot_queries.py:776` dùng **SQL `ORDER BY vs.market_cap DESC` + `DISTINCT ON`** trong CTE, **không** fetch-all-rồi-slice. Chỗ `[:30]` duy nhất (dòng ~845, "limit to top 30 per sector") là slice **sau khi đã group theo ICB** — logic partition theo sector, **không thể đẩy xuống 1 câu SQL LIMIT đơn giản** như báo cáo khuyên. Khuyến nghị sửa không áp dụng được. Claim phải rút.

### P-4 · 🟡 `health_scoring` tính industry ranking — CÓ THỂ ĐÚNG, CHƯA CHỨNG MINH ĐỦ
`backend/clawdata/health_scoring.py:684-937` — báo cáo nói "tính 2 lần → O(n²)". Tôi thấy `_compute_percentile` được gọi cho current + previous (dòng 611, 619), đúng là gọi 2 lần nhưng trên cùng `peer_values`. Có thể đúng, nhưng cần profile cụ thể để khẳng định O(n²).

### P-5 · 🟡 `_fetch_flow_trend` scan toàn bộ không date range — ✅ ĐÚNG
`backend/clawdata/moneyflow_queries.py:331-345` — `SELECT ... FROM equity_trading_stats` không `WHERE trading_date >= %s`, không LIMIT.
**Khắc phục:** add `WHERE trading_date >= %s` (ví dụ 1 năm gần nhất).

### P-6 · 🟡 Frontend không server-side pagination — CÓ CƠ SỞ
`useStocks.ts`, `StockTable.tsx:543-697` — `overscanCount={50}`. Cần kiểm tra xem API đã trả về bao nhiêu (P-1 cho phép 20000) → nếu frontend fetch gần hết thì đúng là vấn đề.

---

## 5. Chất lượng code (Code Quality) — ✅ đa phần đúng

| Claim | Trạng thái | Bằng chứng |
|---|---|---|
| Duplicate helpers `_blank_to_none`, `_date_to_string`, `_number_to_float` ở 8 module | ✅ Đúng | lặp trong nhiều file `*_queries.py` |
| `writers.py` vs `psycopg_writers.py` duplicate logic | ✅ Đúng | |
| Dead code trong `factor_ic` (neutralize, quintile_metrics, commented imports) | ✅ Đúng | |
| Nhiều `as any` trong frontend | ✅ Đúng | |
| File backup `StockTable.tsx.backup` trong repo | ✅ Đúng | `frontend/src/components/screener/StockTable.tsx.backup` |
| `format_large_number` mất Decimal precision | ✅ Có cơ sở | |
| `UserSerializer` expose `is_staff`/`is_superuser` | ✅ Đúng | `authStore.ts` interface có `is_staff`/`is_superuser` |
| VN30 tickers hardcode | ✅ Đúng | |
| Duplicate logic fetch index-group | ✅ Có cơ sở | |
| Một số management commands dry-run chưa implement write path | ✅ Có cơ sở | 13 management command + `probe_*.py` |

---

## 6. Bảng tổng hợp độ tin cậy (verified)

| Mức | Đúng | Sai hẳn | Nói quá/chưa đủ |
|---|---|---|---|
| Security | S-1, S-2, S-3, S-4, S-5, S-6, S-7, S-8, S-9, S-10, S-11, S-12, R7, B-6 | S-OIDC-claim (state/nonce) | — |
| Runtime | B-2, B-3, B-5, B-7 | — | B-1 (mức), B-4 (chưa chứng minh), B-8 (chưa chắc) |
| Performance | P-1, P-5 | P-3 (slice) | P-2 (mô tả), P-4 (chưa chứng minh), P-6 (có cơ sở) |
| Repo hygiene | R1–R6 (báo cáo gốc bỏ sót) | — | — |
| Code quality | tất cả | — | — |

---

## 7. Top ưu tiên sửa ngay (đã hiệu đính)

**Khối 1 — Bảo mật dữ liệu (gấp, có thể đã lộ nếu push remote):**
1. R1: xóa Chrome profile khỏi lịch sử git → đổi mật khẩu tài khoản đã lưu.
2. R2: `git rm` + LFS cho `fiinprox_*.jsonl/.csv`.
3. R3, R4: dọn root rác + `output/`.
4. R5: bổ sung `.gitignore`.

**Khối 2 — Auth/Password (xác nhận đúng, nghiêm trọng):**
5. S-1, S-2: DEBUG default False + bỏ SECRET_KEY fallback.
6. S-3: refresh cookie `secure=not DEBUG`.
7. S-4: `_temp_tokens` → Redis TTL 5 phút.
8. S-7, S-8: validator no-op + reset password gọi `validate_password()`.
9. S-10: OTP `secrets.choice`.
10. S-12: áp dụng `ProtectedRoute` cho `/profile`, `/change-password`.
11. S-9: `DOMPurify` cho `CompanyDetail`.

**Khối 3 — Runtime/Perf (xác nhận đúng):**
12. B-2: `F('view_count')+1`.
13. B-3: `get_object_or_404`.
14. B-6: OIDC `get_or_create` + `transaction.atomic`.
15. P-1: `max_page_size` hạ xuống ~500-1000.
16. R7: rate-limit middleware sang Redis + forwarded IP.

**Không sửa (claim sai):**
- ❌ S-OIDC-claim: OIDC state/nonce/PKCE đã đúng — đừng đụng vào trừ phần atomic (B-6).
- ❌ P-3: slice `[:30]` là partition theo sector hợp lý — đừng refactor thành LIMIT đơn giản.

---

## 8. Phụ lục: lệnh kiểm chứng nhanh

```bash
# Repo size & junk
git ls-files | wc -l
git ls-files .local-run/ | wc -l          # → 1280 (Chrome profile)
git ls-files output/ | wc -l              # → 189
git ls-files | grep -E "^(tmp_|scratch_|patch_vps_|repair_)" | wc -l  # → ~43

# Large blobs
git ls-files -z | xargs -0 du -k | sort -rn | head

# Security defaults
sed -n '40,46p' backend/config/settings.py
grep -n "secure=False" backend/accounts/views.py

# No-op validator
sed -n '20,28p' backend/accounts/password_validators.py

# f-string SQL (note: currently safe — constant interpolation)
git grep -nE "execute\(f['\"]" -- "backend/**/*.py" | grep -v migrations

# ProtectedRoute usage (expect: none)
git grep -n "ProtectedRoute" -- "frontend/src/App.tsx"
```

---

## 9. Ghi chú phương pháp

- Mỗi claim đều được đối chiếu trực tiếp với `file:dòng` bằng `git grep` / `sed` / `Read`.
- Hai lượt audit độc lập được cross-check: claim nào chỉ xuất hiện ở 1 lượt mà không verify được → đánh dấu ⚠️.
- Mức độ được hiệu chỉnh so với báo cáo gốc dựa trên bằng chứng kỹ thuật (ví dụ B-1 từ High → Medium vì không có user input).
- File này chỉ là bản ghi — để thực sự sửa, cần từng task riêng (xem mục 7) và có commit/PR riêng cho từng khối để dễ rollback.
