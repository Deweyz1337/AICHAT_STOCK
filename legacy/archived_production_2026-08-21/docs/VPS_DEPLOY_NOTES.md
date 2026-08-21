# VPS Deploy — Sự cố thực tế & cách xử lý

Ghi chú các vấn đề gặp phải khi deploy lần đầu lên VPS `trading.panvnstock.com`
(ubuntu@23.142.84.61, app tại `/opt/tradingweb`) và cách khắc phục. Đọc cùng
[`DIRECT_VPS_DEPLOY.md`](./DIRECT_VPS_DEPLOY.md).

> Bối cảnh VPS: Ubuntu 22.04, Postgres 14 chạy native trên `127.0.0.1:5432`, DB
> `openclaw` (dữ liệu CLAW), deploy qua GitHub Actions workflow `deploy-prod.yml`
> (rsync source + chạy `scripts/deploy_direct.sh`). VPS còn chạy nhiều dịch vụ
> khác (openclaw gateway, tailscale Funnel) — không phải máy trắng.

---

## 1. nginx không bind được port 443 vì tailscale chiếm cổng

**Triệu chứng:** `sudo systemctl restart nginx` fail, nginx **chết hẳn** (mất cả
port 80). Log:

```
[emerg] bind() to 0.0.0.0:443 failed (98: Unknown error)
[emerg] bind() to [::]:443 failed (98: Unknown error)
[emerg] still could not bind()
```

**Nguyên nhân:** `tailscaled` đang giữ `[::]:443` và `100.x.x.x:443` cho Funnel.
nginx config (cả bản certbot `--nginx` sinh ra) dùng `listen 443 ssl` =
wildcard `0.0.0.0:443` + `[::]:443`, đụng độ với tailscale → bind fail.

Kiểm tra ai giữ 443:
```bash
sudo ss -tlnp | grep ':443'
# tailscaled ... 100.127.46.15:443 và [::]:443
```

**Cách xử lý:** bind nginx vào **IP nội bộ NAT** thay vì wildcard. Public IP
`23.142.84.61` được NAT vào `10.0.0.206` (xem `ip -4 addr`). Sửa block 443 trong
`/etc/nginx/sites-enabled/tradingweb.conf`:

```nginx
listen 10.0.0.206:443 ssl;     # thay vì: listen 443 ssl;
# XÓA dòng: listen [::]:443 ssl ipv6only=on;   (không có public IPv6)
```

Sau đó `sudo nginx -t && sudo systemctl restart nginx`. Kiểm tra:
```bash
sudo ss -tlnp | grep nginx     # phải thấy 10.0.0.206:443 và :80
```

**Cảnh báo kèm theo — file `.bak` trong `sites-enabled/`:** nginx load **mọi**
file trong `sites-enabled/`, không chỉ `.conf`. Nếu để lại bản backup
(`tradingweb.conf.bak`) ở đó mà nó còn `listen 443` wildcard → nginx vẫn crash.
Luôn để backup ra ngoài thư mục đó.

---

## 2. SSL renew thất bại 404 (cert cấp lần đầu OK)

**Triệu chứng:** `certbot --nginx` cấp cert lần đầu thành công, nhưng
`certbot renew --dry-run` fail:

```
Invalid response from http://trading.panvnstock.com/.well-known/acme-challenge/...: 404
```

**Nguyên nhân:** nginx config trong repo
([`deploy/direct/nginx.tradingweb.conf`](../deploy/direct/nginx.tradingweb.conf))
đã có sẵn block phục vụ challenge từ webroot:

```nginx
location /.well-known/acme-challenge/ { root /var/www/certbot; }
```

Block này **override** server block tạm mà plugin `--nginx` chèn vào khi renew →
certbot đặt file challenge một nơi, nginx tìm ở `/var/www/certbot` → 404.

**Cách xử lý:** dùng **webroot authenticator** khớp với config, đừng dùng
`--nginx`. Sửa `/etc/letsencrypt/renewal/trading.panvnstock.com.conf`:

```ini
authenticator = webroot
installer = nginx
webroot_path = /var/www/certbot,
[[webroot_map]]
trading.panvnstock.com = /var/www/certbot
```

Xác nhận: `sudo certbot renew --dry-run` → "all simulated renewals succeeded".

**Lần deploy mới:** cấp cert lần đầu bằng webroot luôn (đã cập nhật guide §10):
```bash
sudo mkdir -p /var/www/certbot
sudo certbot certonly --webroot -w /var/www/certbot \
    -d trading.panvnstock.com --non-interactive --agree-tos -m admin@panvnstock.com
```
Block HTTPS + redirect phải có sẵn trong nginx config (certbot `certonly` không
tự ghi). **Không bao giờ chạy lại `certbot --nginx`** — nó vừa gây lỗi 404 này,
vừa ghi đè `listen` về wildcard 443 và crash nginx (xem mục 1).

---

## 3. Django migrate — "permission denied for schema market_daily"

**Triệu chứng:** bước `[4/9] Run backend migrations` của deploy script fail:

```
psycopg.errors.InsufficientPrivilege: permission denied for schema market_daily
CREATE TABLE "django_migrations" ...
MigrationSchemaMissing: Unable to create the django_migrations table
```

**Nguyên nhân (vấn đề kiến trúc, không phải bug vặt):**
- App ban đầu cấu hình dùng role `claw_readonly` (chỉ đọc) cho mọi thứ.
- `claw_readonly` **không CREATE được** ở schema nào, và `search_path` của role
  bắt đầu bằng `market_daily` → Django thử tạo bảng ở đó → bị từ chối.
- Nhưng Django có nhiều app **cần ghi DB**: `auth`, `sessions`, `admin`,
  `token_blacklist`, `accounts` (user/OTP/social login), `companies`, `userdata`
  (watchlist/lịch sử/filter). Một role read-only không thể vừa migrate vừa chạy
  runtime.
- May mắn: `clawdata` đọc CLAW bằng **raw SQL, không có model/migration**, và mọi
  truy vấn đều **schema-qualified** (`equity_core.stock_profile`...). Nên migrate
  KHÔNG đụng bảng CLAW, và `search_path` không cần chứa schema CLAW.

**Cách xử lý (đã áp dụng 2026-06-11) — schema riêng + role ghi:**

Chạy bằng postgres superuser:
```sql
-- 1. Schema riêng cho bảng app của Django (tách khỏi dữ liệu CLAW)
CREATE SCHEMA IF NOT EXISTS tradingweb_app AUTHORIZATION tradingweb_writer;

-- 2. writer kế thừa toàn bộ quyền SELECT của CLAW (gồm cả equity_ratios,
--    core_macro, public, tradingweb_ref mà writer không có trực tiếp)
GRANT claw_readonly TO tradingweb_writer;

-- 3. writer login được + đặt password (trước đó là nologin)
ALTER ROLE tradingweb_writer LOGIN PASSWORD '<password-mạnh>';

-- 4. search_path: bảng app trước, public sau
ALTER ROLE tradingweb_writer SET search_path = tradingweb_app, public;
```

Rồi đổi `/etc/tradingweb/backend.env`:
```ini
POSTGRES_USER=tradingweb_writer
POSTGRES_PASSWORD=<password ở bước 3>
```

Kết quả: `migrate` tạo ~32 bảng Django trong `tradingweb_app`, **0 bảng rò sang
schema CLAW**. Runtime dùng cùng role `tradingweb_writer` — ghi được
session/user/watchlist vào `tradingweb_app`, đọc CLAW qua quyền kế thừa.

**Lưu ý:** đừng đổi `POSTGRES_USER` về lại `claw_readonly`. Khi bootstrap DB mới,
chạy 4 lệnh trên TRƯỚC khi `migrate`.

> **Password thật** của `tradingweb_writer` nằm trong `/etc/tradingweb/backend.env`
> trên VPS (quyền `640 root:www-data`) — không lặp lại ở đây để tránh đưa secret
> vào git history. Lấy bằng: `sudo grep '^POSTGRES_PASSWORD=' /etc/tradingweb/backend.env`.

---

## 4. Build frontend fail — TS2554 (sai số tham số)

**Triệu chứng:** bước `[3/9] Install and build frontend` fail ở `tsc -b`:

```
src/lib/policyTimeline/data.ts(605,...): error TS2554: Expected 4 arguments, but got 5.
```

**Nguyên nhân:** một lời gọi helper `L(vi, en, cn, tw)` (4 tham số) bị truyền 5 —
do còn sót lại một bản dịch tiếng Anh cũ bên cạnh bản mới khi cập nhật nội dung.

**Cách xử lý:** xóa tham số English trùng, giữ bản khớp với các ngôn ngữ khác.
Verify bằng `npx tsc -b` rồi `npx vite build` trước khi push.

**Phòng ngừa:** lỗi này lẽ ra CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml))
phải bắt được (job frontend chạy `npm run build`). Đảm bảo **CI xanh** trước khi
merge/push vào `main` — đừng push thẳng code chưa qua CI.

---

## Checklist nhanh khi deploy lên VPS này

- [ ] nginx 443 bind `10.0.0.206`, KHÔNG wildcard, KHÔNG IPv6 (tailscale giữ 443)
- [ ] Không để file `.bak` trong `/etc/nginx/sites-enabled/`
- [ ] SSL dùng certbot **webroot**, không `--nginx`
- [ ] `POSTGRES_USER=tradingweb_writer`, schema `tradingweb_app` đã tạo
- [ ] CI xanh trước khi push `main`
- [ ] UFW mở 80/443 (`sudo ufw allow 80/tcp; sudo ufw allow 443/tcp`)
- [ ] DNS `trading.panvnstock.com` trỏ về `23.142.84.61` trước khi chạy certbot
