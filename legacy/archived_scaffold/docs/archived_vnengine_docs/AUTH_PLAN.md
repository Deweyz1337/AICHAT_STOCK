# Auth & User Features — Implementation Plan

## Mục tiêu
Thêm hệ thống xác thực (JWT + OAuth Gmail) và các tính năng cá nhân hóa cho user đã đăng nhập, đồng thời giữ nguyên tất cả endpoints hiện tại hoạt động cho guest (không breaking change).

---

## Proposed Changes

### 1. Backend: App `accounts` (Authentication) [NEW]

> [!IMPORTANT]
> App mới `accounts` xử lý toàn bộ Auth. Không chạm vào các app `companies`, `market`, `financials` hiện có.

#### [NEW] [models.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/accounts/models.py)

```python
# Custom User model kế thừa AbstractUser
class User(AbstractUser):
    email = EmailField(unique=True)        # Email là required + unique
    avatar_url = URLField(blank=True)      # Avatar từ OAuth
    preferred_language = CharField(max_length=5, default='vi')
    preferred_currency = CharField(max_length=3, default='VND')
    
    USERNAME_FIELD = 'email'               # Đăng nhập bằng email, không phải username
    REQUIRED_FIELDS = ['username']

class OAuthProvider(Model):
    user = ForeignKey(User)
    provider = CharField()                 # 'google'
    provider_uid = CharField(unique=True)  # Google user ID
    access_token = TextField(blank=True)
    created_at = DateTimeField(auto_now_add=True)
```

#### [NEW] [views.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/accounts/views.py)

| Endpoint | Method | Mô tả |
|----------|--------|-------|
| `/api/v1/auth/register/` | POST | Đăng ký (email, password) |
| `/api/v1/auth/login/` | POST | Đăng nhập → trả access + refresh token |
| `/api/v1/auth/refresh/` | POST | Refresh access token |
| `/api/v1/auth/logout/` | POST | Blacklist refresh token |
| `/api/v1/auth/me/` | GET | Thông tin user hiện tại |
| `/api/v1/auth/me/` | PATCH | Cập nhật profile (language, currency) |
| `/api/v1/auth/google/` | POST | OAuth Gmail login/register |

#### [NEW] [serializers.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/accounts/serializers.py)
- `RegisterSerializer`: validate email unique, password strength
- `LoginSerializer`: email + password + remember_me (bool)
- `UserSerializer`: read profile
- `GoogleAuthSerializer`: validate Google OAuth token

---

### 2. Backend: App `userdata` (User Features) [NEW]

#### [NEW] [models.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/userdata/models.py)

```python
class Watchlist(Model):
    user = ForeignKey(User)
    company = ForeignKey(Company)
    added_at = DateTimeField(auto_now_add=True)
    class Meta:
        unique_together = ('user', 'company')

class ViewHistory(Model):
    user = ForeignKey(User)
    company = ForeignKey(Company)
    viewed_at = DateTimeField(auto_now=True)   # Cập nhật mỗi lần xem
    view_count = IntegerField(default=1)
    class Meta:
        unique_together = ('user', 'company')

class SavedFilter(Model):
    user = ForeignKey(User)
    name = CharField(max_length=100)           # "Cổ phiếu PE thấp"
    filter_params = JSONField()                # {"pe_ratio_max": 10, "exchange": "HOSE"}
    created_at = DateTimeField(auto_now_add=True)
```

#### [NEW] [views.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/userdata/views.py)

| Endpoint | Method | Mô tả |
|----------|--------|-------|
| `/api/v1/user/watchlist/` | GET | Danh sách watchlist |
| `/api/v1/user/watchlist/` | POST | Thêm cổ phiếu (body: `{ticker}`) |
| `/api/v1/user/watchlist/{ticker}/` | DELETE | Xóa khỏi watchlist |
| `/api/v1/user/history/` | GET | Lịch sử xem (mới nhất trước) |
| `/api/v1/user/history/` | POST | Ghi nhận lượt xem (body: `{ticker}`) |
| `/api/v1/user/history/` | DELETE | Xóa toàn bộ lịch sử |
| `/api/v1/user/saved-filters/` | GET | Danh sách bộ lọc đã lưu |
| `/api/v1/user/saved-filters/` | POST | Lưu bộ lọc mới |
| `/api/v1/user/saved-filters/{id}/` | PUT/DELETE | Sửa/xóa bộ lọc |

> Tất cả endpoints `userdata` yêu cầu `IsAuthenticated`.

---

### 3. Backend: Config Changes

#### [MODIFY] [settings.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/config/settings.py)

```diff
 INSTALLED_APPS = [
     ...
+    'rest_framework_simplejwt',
+    'rest_framework_simplejwt.token_blacklist',
     ...
+    'accounts.apps.AccountsConfig',
+    'userdata.apps.UserdataConfig',
 ]

+AUTH_USER_MODEL = 'accounts.User'

 REST_FRAMEWORK = {
     ...
     'DEFAULT_PERMISSION_CLASSES': [
-        'rest_framework.permissions.AllowAny',
+        'rest_framework.permissions.AllowAny',  # Giữ nguyên: Guest vẫn xem được tất cả
     ],
+    'DEFAULT_AUTHENTICATION_CLASSES': [
+        'rest_framework_simplejwt.authentication.JWTAuthentication',
+    ],
 }

+# JWT Settings
+from datetime import timedelta
+SIMPLE_JWT = {
+    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
+    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),     # Default (không Remember Me)
+    'ROTATE_REFRESH_TOKENS': True,
+    'BLACKLIST_AFTER_ROTATION': True,
+    'AUTH_HEADER_TYPES': ('Bearer',),
+}
+# Remember Me: override REFRESH_TOKEN_LIFETIME to 30 days (handled in LoginView)
```

> [!NOTE]
> `DEFAULT_PERMISSION_CLASSES` vẫn là `AllowAny` — tất cả API hiện tại không bị ảnh hưởng. Chỉ các endpoints trong `userdata` mới set `IsAuthenticated` riêng.

#### [MODIFY] [urls.py](file:///Users/phanhieu/Desktop/Môn%20học/Projects/E-Commerce/VNEngine/backend/config/urls.py)

```diff
 path('api/v1/', include([
     ...
+    path('auth/', include('accounts.urls')),
+    path('user/', include('userdata.urls')),
 ])),
```

---

### 4. Backend: Dependencies

```diff
# requirements.txt hoặc pip install
+djangorestframework-simplejwt>=5.3
+google-auth>=2.0
+google-auth-oauthlib>=1.0
```

- `djangorestframework-simplejwt`: JWT access/refresh token, blacklist
- `google-auth`: Xác thực Google OAuth token phía server

---

### 5. Backend: OAuth Gmail Flow

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant G as Google

    FE->>G: Redirect to Google OAuth
    G->>FE: Authorization code
    FE->>BE: POST /api/v1/auth/google/ {code}
    BE->>G: Exchange code → user info (email, name, avatar)
    alt User exists with this Google ID
        BE->>FE: Return JWT pair (access + refresh)
    else New user
        BE->>BE: Create User + OAuthProvider
        BE->>FE: Return JWT pair (access + refresh)
    end
```

---

### 6. Backend: Remember Me Flow

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend

    FE->>BE: POST /api/v1/auth/login/ {email, password, remember_me: true}
    alt remember_me = true
        BE->>FE: Refresh Token TTL = 30 days
    else remember_me = false
        BE->>FE: Refresh Token TTL = 1 day
    end
    Note over FE: Access Token luôn = 15 minutes
```

---

### 7. Frontend: Auth Integration (Tổng quan)

> [!IMPORTANT]
> Plan này chỉ phác thảo frontend. Chi tiết implementation sẽ được lên plan riêng khi bắt đầu frontend phase.

| Component | Mô tả |
|-----------|-------|
| `authStore` (Zustand) | Lưu access token, user info, login/logout/refresh actions |
| `apiClient` (axios interceptor) | Tự động gắn Bearer token, auto-refresh khi 401 |
| `LoginPage` | Form email/password + Remember Me checkbox + Google Sign-In button |
| `RegisterPage` | Form đăng ký |
| `ProtectedRoute` | Wrapper redirect về Login nếu chưa auth |
| `WatchlistPanel` | Hiển thị + quản lý watchlist |
| `SavedFiltersDropdown` | Dropdown load/save bộ lọc |

---

### 8. Dependency Graph (cập nhật)

```
core (no dependencies)
  ↑
  ├─── companies (depends on: core)
  ↑         ↑
  │         ├─── market (depends on: companies, core)
  │         ├─── financials (depends on: companies, core)
  │         └─── userdata (depends on: companies, accounts)  ← NEW
  └─── accounts (depends on: core)                          ← NEW
```

---

## Verification Plan

### Automated Tests

**Chạy tests:**
```bash
cd /Users/phanhieu/Desktop/Môn\ học/Projects/E-Commerce/VNEngine/backend
python manage.py test accounts userdata --verbosity=2
```

**Test cases cho `accounts/tests.py`:**
- Register: thành công, email trùng, password yếu
- Login: thành công, sai password, remember_me thay đổi refresh TTL
- Refresh: token hợp lệ, token hết hạn, token đã blacklist
- Logout: blacklist refresh token
- Google OAuth: token hợp lệ → tạo user mới, token hợp lệ → đăng nhập user cũ, token không hợp lệ → 401
- Me: GET trả profile, PATCH cập nhật language/currency, không có token → 401

**Test cases cho `userdata/tests.py`:**
- Watchlist: thêm, xóa, thêm trùng → lỗi, không auth → 401
- History: ghi nhận, xem lại đúng thứ tự, xóa, không auth → 401
- SavedFilter: CRUD đầy đủ, không xem được filter của user khác, không auth → 401

### Manual Verification
- Đăng ký tài khoản mới qua Swagger UI (`/api/docs/`)
- Đăng nhập và kiểm tra token trả về
- Dùng token để gọi `/api/v1/user/watchlist/`
- Xác nhận tất cả API cũ (`/api/v1/companies/`, `/api/v1/candles/`...) vẫn hoạt động không cần token

