# VNEngine Production Setup End-to-End (Checklist + Commands)

This guide is for setting up VNEngine production from zero to deploy, then operating it safely.

Target stack in this repo:
- Docker Compose: `docker-compose.prod.yml`
- Deploy scripts: `scripts/deploy_prod.sh`, `scripts/deploy_from_ci.sh`
- Deploy workflow: `.github/workflows/deploy-prod.yml`
- CI workflow: `.github/workflows/ci.yml`
- Domain example: `vnengine.xyz`
- Server user example: `vnenginexyz`
- Server app path example: `/home/vnenginexyz/vnengine.xyz`

---

## 0) Prerequisites

On VPS:
- Ubuntu LTS
- Docker + Docker Compose plugin installed
- Ports open: `22`, `80`, `443`
- DNS A record points `vnengine.xyz` to VPS IP

On local machine:
- Git
- SSH client (`ssh`, `scp`)

---

## 1) Server user and project folder

SSH to VPS, then:

```bash
whoami
id
mkdir -p /home/vnenginexyz
cd /home/vnenginexyz
```

If repo not cloned yet:

```bash
git clone git@github.com:<your-org-or-user>/VNEngine.git vnengine.xyz
cd /home/vnenginexyz/vnengine.xyz
```

If repo already exists:

```bash
cd /home/vnenginexyz/vnengine.xyz
git fetch origin
git checkout main
git pull --ff-only origin main
```

---

## 2) Prepare production env file

```bash
cd /home/vnenginexyz/vnengine.xyz
cp .env.prod.example .env.prod
nano .env.prod
```

Must set real values:
- `SECRET_KEY`
- `DEBUG=False`
- `ALLOWED_HOSTS=vnengine.xyz,www.vnengine.xyz,127.0.0.1,localhost`
- `CORS_ALLOWED_ORIGINS=https://vnengine.xyz,https://www.vnengine.xyz`
- `CSRF_TRUSTED_ORIGINS=https://vnengine.xyz,https://www.vnengine.xyz`
- `ADMIN_SLUG` (example: `ops-9f3k-admin`)
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `EXCHANGERATE_API_KEY`
- `RESEND_API_KEY`
- `RESEND_FROM_EMAIL=noreply@vnengine.xyz`

Generate secure secrets:

```bash
echo "SECRET_KEY=$(openssl rand -hex 32)"
echo "POSTGRES_PASSWORD=$(openssl rand -base64 24 | tr -d '\n')"
```

Important:
- Do not keep placeholder values like `replace-with-*`.
- `RESEND_FROM_EMAIL` must be exactly one valid email (not duplicated string).

---

## 3) First deploy

```bash
cd /home/vnenginexyz/vnengine.xyz
bash scripts/deploy_prod.sh
```

Health check:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
curl -I https://vnengine.xyz/api/v1/core/health/
```

Expected: API returns `HTTP 200` and JSON health payload.

---

## 4) Optional: bind nginx only to localhost (shared VPS hardening)

If VPS hosts multiple apps/reverse-proxy layers, bind internal nginx port:

```bash
cd /home/vnenginexyz/vnengine.xyz
grep -n '127.0.0.1:18080:80' docker-compose.prod.yml || sed -i 's/"80:80"/"127.0.0.1:18080:80"/' docker-compose.prod.yml
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build nginx
```

Internal tests:

```bash
curl -I http://127.0.0.1:18080
curl -s http://127.0.0.1:18080/api/v1/core/health/
```

---

## 5) Restore database from local SQL dump (if production DB is empty)

### 5.1 Create UTF-8 dump on local machine

Use plain SQL dump:

```bash
pg_dump -U <local_user> -d <local_db> --encoding=UTF8 -F p -f backup.sql
```

### 5.2 Upload to VPS

Run from local machine (PowerShell):

```powershell
scp "C:\path\to\backup.sql" vnenginexyz@<VPS_IP>:/home/vnenginexyz/backup.sql
```

### 5.3 Restore on VPS

```bash
cd /home/vnenginexyz/vnengine.xyz
docker compose --env-file .env.prod -f docker-compose.prod.yml stop backend

# drop and recreate public schema
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -lc \
'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"'

# restore (remove unsupported line from newer dumps)
sed '/^SET transaction_timeout =/d' /home/vnenginexyz/backup.sql | \
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -lc \
'export PGCLIENTENCODING=UTF8; psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

docker compose --env-file .env.prod -f docker-compose.prod.yml up -d backend nginx
```

### 5.4 Validate restored data

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -lc \
'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT COUNT(*) AS companies FROM companies;"'
```

If count > 0, data is loaded.

---

## 6) Media files (avatars)

Compose already has persistent volume `backend_media` mounted to `/app/media`.

Quick check:

```bash
cd /home/vnenginexyz/vnengine.xyz
docker compose --env-file .env.prod -f docker-compose.prod.yml exec backend ls -lah /app/media
```

If you need avatar migration from old server/local, sync files into this path inside backend container:
- `/app/media/avatars/...`

---

## 7) Setup daily crawl cron (if `scripts/crawl_daily.sh` exists on server)

```bash
mkdir -p /home/vnenginexyz/vnengine.xyz/logs
crontab -e
```

Example (17:00 Asia/Ho_Chi_Minh, Mon-Fri):

```cron
CRON_TZ=Asia/Ho_Chi_Minh
0 17 * * 1-5 /usr/bin/flock -n /tmp/vnengine_daily_crawl.lock /home/vnenginexyz/vnengine.xyz/scripts/crawl_daily.sh >> /home/vnenginexyz/vnengine.xyz/logs/crawl_daily.log 2>&1
```

Verify:

```bash
crontab -l
```

---

## 8) Setup GitHub Actions deploy (CI/CD)

### 8.1 Create CI SSH key (local machine)

PowerShell:

```powershell
ssh-keygen -t ed25519 -C "gha-vnengine-deploy" -f "$env:USERPROFILE\.ssh\id_ed25519_ci_vnengine"
```

Files created:
- Private key: `~/.ssh/id_ed25519_ci_vnengine`
- Public key: `~/.ssh/id_ed25519_ci_vnengine.pub`

### 8.2 Add public key to VPS user

On VPS:

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
nano ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

Paste full public key line (`ssh-ed25519 AAAA... comment`).

Verify:

```bash
grep -n "gha-vnengine-deploy" ~/.ssh/authorized_keys
```

### 8.3 Add GitHub repo secrets

In GitHub repo `Settings > Secrets and variables > Actions`, add:
- `VPS_HOST` = VPS IP/domain
- `VPS_PORT` = `22`
- `VPS_USER` = `vnenginexyz`
- `VPS_SSH_KEY` = full private key block (`-----BEGIN OPENSSH PRIVATE KEY----- ...`)
- `VPS_KNOWN_HOSTS` = output of:

```bash
ssh-keyscan -p 22 <VPS_IP>
```

### 8.4 Trigger and verify workflow

Workflow file: `.github/workflows/deploy-prod.yml`
- Auto runs on push to `main`
- Can run manually via `Run workflow`

CI workflow file: `.github/workflows/ci.yml`
- Runs on `push` and `pull_request` to `main`
- Jobs:
  - `Frontend (lint + build)`
  - `Backend (tests)`

If run fails with `scripts/deploy_from_ci.sh: No such file or directory`, ensure workflow first pulls latest code on VPS (already fixed in current `main`).

---

## 9) Post-deploy smoke test checklist

```bash
cd /home/vnenginexyz/vnengine.xyz
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
curl -I https://vnengine.xyz/
curl -I https://vnengine.xyz/api/v1/core/health/
```

Browser checks:
- Home page loads
- Stock overview API returns data (not redirect loop)
- Login works
- OTP send works
- Admin opens at `https://vnengine.xyz/api/v1/<ADMIN_SLUG>/` (staff user only)

If using branch protection on `main`, set required checks to:
- `Frontend (lint + build)`
- `Backend (tests)`

---

## 10) Common failures and quick fixes

### `bash scripts/deploy_prod.sh: No such file or directory`
- You are in wrong directory.
- Fix: `cd /home/vnenginexyz/vnengine.xyz`

### Backend unhealthy with `DisallowedHost: 127.0.0.1:8000`
- Add localhost hosts to `.env.prod`:
  - `ALLOWED_HOSTS=vnengine.xyz,www.vnengine.xyz,127.0.0.1,localhost`
- Redeploy: `bash scripts/deploy_prod.sh`

### Frontend errors `ERR_TOO_MANY_REDIRECTS` for `/api/v1/*`
- Usually SSL/proxy forwarding mismatch.
- Check `X-Forwarded-Proto` handling in nginx/reverse proxy.
- Temporary workaround only for debugging: `SECURE_SSL_REDIRECT=False`

### OTP send returns `500` or `429`
- `500`: usually bad Resend config (`RESEND_API_KEY`, `RESEND_FROM_EMAIL`).
- `429`: rate limit hit; wait 60s before retry.

### SQL restore fails with `transaction_timeout` or role errors
- Strip unsupported line with `sed '/^SET transaction_timeout =/d'`
- Ensure dump roles exist, or use compatible dump strategy from source DB.

---

## 11) Routine operations

Tail logs:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml logs -f --tail=200 backend nginx
```

Restart services:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml restart backend nginx
```

Manual deploy:

```bash
cd /home/vnenginexyz/vnengine.xyz
git fetch origin && git checkout main && git pull --ff-only origin main
bash scripts/deploy_prod.sh
```

---

## 12) Security notes

- Never commit `.env.prod` or private keys.
- Use separate keys:
  - one deploy key for VPS pulling from GitHub
  - one CI key for GitHub Actions SSH into VPS
- Rotate secrets periodically:
  - DB password
  - `SECRET_KEY`
  - API keys (`EXCHANGERATE`, `RESEND`)
