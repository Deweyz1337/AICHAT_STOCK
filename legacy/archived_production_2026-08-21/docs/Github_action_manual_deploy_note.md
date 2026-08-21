# GitHub Actions Manual Production Deploy Note

**Ngày cập nhật:** 2026-07-14  
**Workflow:** `.github/workflows/deploy-prod.yml` — **Deploy Direct VPS**  
**Phạm vi:** deploy thủ công TRADINGWEB lên VPS bằng `workflow_dispatch`  
**Trạng thái:** chỉ là runbook; không tự động thay đổi VPS

> Không chạy workflow cho đến khi hoàn tất toàn bộ preflight trong tài liệu này. Không chép API key,
> private key, database password hoặc nội dung `/etc/tradingweb/backend.env` vào GitHub issue, log hoặc
> commit.

## 1. Mục tiêu deployment

Production phải tách failure domain như sau:

- Main API Gunicorn: `127.0.0.1:8000`, service `tradingweb-backend`.
- Chatbot REST/SSE Gunicorn: `127.0.0.1:8001`, service `tradingweb-chat`.
- Trading Agents: Celery service `tradingweb-celery-ai`.
- Chatbot không chạy trong Celery và không dùng `AnalysisRun`.
- Trading Agents không chạy trong chat worker.
- Redis dùng chung hạ tầng nhưng namespace/quota riêng.
- PostgreSQL dùng chung database nhưng chat và analysis dùng bảng/lifecycle riêng.

## 2. Hiện trạng VPS cần xử lý ở lần deploy tới

Audit read-only ngày 2026-07-14 cho thấy:

- `tradingweb-backend` đang active tại cổng `8000`.
- `tradingweb-chat.service` chưa được cài/active.
- Chưa thấy Redis lắng nghe tại `127.0.0.1:6379`.
- `/etc/tradingweb/backend.env` chưa có nhóm cấu hình AI Chat mới.
- Nginx live chưa xác nhận có location riêng `/api/v1/ai/chat/` trỏ sang `8001`.

Workflow mới sẽ copy và restart service chat qua `scripts/deploy_direct.sh`, nhưng Nginx live có thể đã
được Certbot chỉnh sửa. Không overwrite mù toàn bộ file Nginx production; merge location/upstream và
kiểm tra bằng `nginx -t` trước khi reload.

## 3. GitHub Environment và Secrets

Repository → **Settings → Environments → production** phải có approval protection phù hợp.

Secrets workflow yêu cầu:

| Secret | Ý nghĩa |
|---|---|
| `VPS_HOST` | Host/IP VPS. |
| `VPS_PORT` | SSH port. |
| `VPS_USER` | User deploy có quyền `sudo`. |
| `VPS_SSH_KEY` | Private deploy key. |
| `VPS_KNOWN_HOSTS` | Host key đã pin; không dùng `StrictHostKeyChecking=no`. |

Kiểm tra public host key qua kênh tin cậy trước khi cập nhật `VPS_KNOWN_HOSTS`.

## 4. Backup bắt buộc

Trước workflow:

```bash
sudo -u postgres pg_dump \
  -d <POSTGRES_DB> \
  -F c \
  -f /var/backups/tradingweb/tradingweb_$(date +%F_%H%M%S).dump
```

Sau đó xác nhận file tồn tại, dung lượng hợp lý và chỉ user vận hành đọc được.

Migration mới đổi Django model state từ `AnalysisDisclaimerAcceptance` thành
`AiDisclaimerAcceptance`; table vật lý vẫn là `ai_disclaimer_acceptances`, không di chuyển hoặc xóa dữ
liệu acceptance.

## 5. Chuẩn bị Redis

Chat admission fail-closed nếu Redis không sẵn sàng. Trading Agents provider capacity cũng dùng Redis
khi limiter được bật.

```bash
sudo apt-get update
sudo apt-get install -y redis-server redis-tools
sudo systemctl enable --now redis-server
redis-cli -u redis://127.0.0.1:6379/0 ping
```

Kết quả phải là `PONG`. Không expose Redis ra public interface/security group.

## 6. Cập nhật `/etc/tradingweb/backend.env`

Đối chiếu `.env.vps.example`, không copy đè secrets đang có. Tối thiểu bổ sung:

```env
GUNICORN_CHAT_WORKERS=2
GUNICORN_CHAT_TIMEOUT=300

REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/1

AI_CHAT_ENABLED=false
AI_CHAT_GLOBAL_INFLIGHT=2
AI_CHAT_CONCURRENT_FREE=1
AI_CHAT_CONCURRENT_PREMIUM=2

AI_LLM_GLOBAL_INFLIGHT=4
AI_LLM_CHAT_INFLIGHT=2
AI_LLM_TRADINGAGENTS_INFLIGHT=2
AI_LLM_CAPACITY_LEASE_TTL_SEC=1200
AI_LLM_CAPACITY_RETRY_DELAY_SEC=15
AI_LLM_CAPACITY_RETRY_MAX=40
```

Giữ `AI_CHAT_ENABLED=false` trong lần deploy đầu. Chỉ bật sau khi service, Redis, routing, migration và
smoke test đều đạt.

Ý nghĩa provider pool:

- Tối đa 4 lifecycle LLM toàn hệ thống.
- Chatbot giữ tối đa 2 slot.
- Trading Agents giữ tối đa 2 slot.
- Một sản phẩm không thể chiếm toàn bộ quota của sản phẩm kia.
- Trading Agents task chờ/retry khi pool đầy; Chatbot trả `CHAT_BUSY` để user thử lại.

Điều chỉnh các số này chỉ sau load test và đối chiếu provider rate limit.

## 7. Chuẩn bị Nginx trước workflow

Production cần upstream chat và location riêng tương đương
`deploy/direct/nginx.tradingweb.conf`:

```nginx
upstream tradingweb_chat_upstream {
    server 127.0.0.1:8001;
}

location ^~ /api/v1/ai/chat/ {
    proxy_pass http://tradingweb_chat_upstream;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Connection "";
    proxy_set_header Authorization $http_authorization;

    proxy_buffering off;
    proxy_cache off;
    chunked_transfer_encoding on;
    proxy_read_timeout 330s;
    proxy_send_timeout 330s;
}
```

Location này phải đứng trước location `/api/` tổng quát. Với HTTPS/Certbot, giữ nguyên certificate,
redirect và TLS directives hiện có.

```bash
sudo nginx -t
sudo systemctl reload nginx
```

Không reload nếu `nginx -t` fail.

## 8. Chạy workflow thủ công

1. Mở GitHub repository.
2. Chọn **Actions**.
3. Chọn **Deploy Direct VPS**.
4. Chọn **Run workflow**.
5. Chọn đúng branch/commit đã nghiệm thu.
6. Kiểm tra commit SHA lần cuối.
7. Approve environment `production` nếu GitHub yêu cầu.
8. Theo dõi từng step; không rerun mù nếu migration hoặc service restart thất bại.

Workflow thực hiện:

1. Checkout commit.
2. Kiểm tra GitHub secrets.
3. Pin SSH known hosts.
4. Rsync release vào `/opt/tradingweb`.
5. Chạy `scripts/deploy_direct.sh`.
6. Cài Python dependencies và vendored TradingAgents.
7. Build frontend.
8. Chạy Django migrations và seed model profiles.
9. Collect static.
10. Chạy Django deploy check.
11. Cài/restart main API, dedicated chat và Celery services.
12. Kiểm tra/reload Nginx.
13. Health-check cổng `8000`, `8001` và chat path.

## 9. Kiểm tra ngay sau workflow

```bash
sudo systemctl status tradingweb-backend --no-pager
sudo systemctl status tradingweb-chat --no-pager
sudo systemctl status tradingweb-celery-ai --no-pager
sudo systemctl status redis-server --no-pager

sudo ss -ltnp | grep -E ':8000|:8001|:6379'
curl -fsS http://127.0.0.1:8000/api/v1/core/health/
curl -fsS http://127.0.0.1:8001/api/v1/core/health/
```

Kiểm tra Nginx routing:

```bash
curl -i -H 'Host: trading.panvnstock.com' \
  http://127.0.0.1/api/v1/ai/chat/quota/
```

`200`, `401` hoặc `403` là dấu hiệu route đã tới Django; `502` là lỗi upstream/service.

Kiểm tra migration:

```bash
cd /opt/tradingweb/backend
/opt/tradingweb/.venv/bin/python manage.py showmigrations aiagents
/opt/tradingweb/.venv/bin/python manage.py check --deploy
```

## 10. Bật Chatbot sau smoke test

Sau khi mọi kiểm tra trên đạt:

```bash
sudoedit /etc/tradingweb/backend.env
# AI_CHAT_ENABLED=true

sudo systemctl restart tradingweb-chat
sudo systemctl restart tradingweb-backend
```

Main backend cũng restart vì capabilities endpoint có thể được phục vụ bởi cổng `8000`; chat turn vẫn
chỉ chạy trên cổng `8001` qua Nginx.

## 11. Smoke test isolation

Thực hiện đồng thời:

1. Tạo một Trading Agents AnalysisRun test.
2. Mở hai account/browser session và gửi hai chat turn.
3. Gọi một API thông thường không liên quan AI.

Kỳ vọng:

- API thông thường vẫn phản hồi bình thường.
- Chat process nằm ở service `tradingweb-chat`, không phải Celery.
- AnalysisRun chỉ xuất hiện trong `ai_analysis_runs`.
- Chat chỉ ghi `ai_chat_*` tables.
- Redis có key `chat:*` và `ai:llm:*`; không có key collision.
- Chat không tạo AnalysisRun/result JSON.
- Trading Agents không ghi ChatSession/ChatMessage.
- Khi provider pool đầy, chat nhận `CHAT_BUSY`, Celery task chờ/retry thay vì hai sản phẩm làm cạn
  provider quota.

Kiểm tra logs không chứa prompt, API key hoặc backend URL:

```bash
sudo journalctl -u tradingweb-chat --since '15 minutes ago' --no-pager
sudo journalctl -u tradingweb-celery-ai --since '15 minutes ago' --no-pager
```

## 12. Rollback

Nếu lỗi code nhưng migration tương thích:

1. Đặt `AI_CHAT_ENABLED=false`.
2. Restart `tradingweb-chat` và `tradingweb-backend`.
3. Redeploy commit ổn định trước đó qua workflow.
4. Không tự rollback migration nếu chưa đánh giá dữ liệu.

Nếu dedicated chat service gây lỗi nhưng main API ổn:

```bash
sudo systemctl stop tradingweb-chat
```

Giữ Chatbot disabled; Trading Agents và main website tiếp tục hoạt động.

Nếu migration gây lỗi dữ liệu:

1. Dừng main/chat/Celery services.
2. Lưu log và trạng thái migration.
3. Restore PostgreSQL backup đã tạo trước deploy.
4. Deploy lại commit trước.

Không dùng `git reset --hard` trên VPS như một cơ chế rollback production.

## 13. Release checklist

- [ ] Commit SHA đã được review.
- [ ] CI backend/frontend pass.
- [ ] Database backup đã tạo và xác minh.
- [ ] Redis active, không public.
- [ ] `backend.env` có chat worker timeout và provider pools.
- [ ] Nginx có dedicated chat upstream, buffering off, timeout 330s.
- [ ] GitHub production secrets đầy đủ và known-host pin đúng.
- [ ] Workflow thành công.
- [ ] Main API `8000` healthy.
- [ ] Chat worker `8001` healthy.
- [ ] Celery healthy.
- [ ] Migration/check deploy pass.
- [ ] Isolation smoke test pass.
- [ ] Log không lộ secret/URL/prompt.
- [ ] Chỉ sau đó mới bật `AI_CHAT_ENABLED=true`.

