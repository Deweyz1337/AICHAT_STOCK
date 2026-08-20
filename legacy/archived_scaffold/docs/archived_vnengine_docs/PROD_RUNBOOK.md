# VNEngine Production Runbook (`vnengine.xyz`)

## 1) Preconditions
- Server has Docker + Docker Compose plugin.
- DNS `A` record points `vnengine.xyz` (and optional `www.vnengine.xyz`) to server IP.
- Firewall opens only `22`, `80`, `443`.
- Repo is cloned on server.

## 2) Prepare production environment file
1. Copy template:
```bash
cp .env.prod.example .env.prod
```
2. Fill real secrets in `.env.prod`:
- `SECRET_KEY`
- `POSTGRES_PASSWORD`
- `EXCHANGERATE_API_KEY`
- `RESEND_API_KEY`
- `ADMIN_SLUG` (secret slug for Django admin URL)

## 3) Deploy stack
```bash
bash scripts/deploy_prod.sh
```

This script will:
- build + start `db`, `backend`, `frontend`, `nginx`
- run `migrate --noinput`
- run `check --deploy`
- verify API health endpoint

## 4) Flash Panel setup
1. Create app from this repo.
2. Select Compose file: `docker-compose.prod.yml`.
3. Add environment file values from `.env.prod`.
4. Map domain `vnengine.xyz` to service `nginx` port `80`.
5. Enable SSL in Flash Panel for `vnengine.xyz`.
6. Redeploy app.

Notes:
- Internal nginx runs HTTP only; SSL should terminate at Flash Panel.
- Keep `SECURE_SSL_REDIRECT=True` so Django enforces HTTPS based on `X-Forwarded-Proto`.

## 5) Post-deploy checks
- Homepage: `https://vnengine.xyz`
- API health: `https://vnengine.xyz/api/v1/core/health/`
- Admin/API docs if needed:
  - `https://vnengine.xyz/api/v1/<ADMIN_SLUG>/`
  - `https://vnengine.xyz/api/docs/`

## 6) Common operations
### Logs
```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml logs -f nginx backend
```

### Restart
```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml restart
```

### Rollback (by git tag/commit)
```bash
git checkout <stable-tag-or-commit>
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

## 7) Backup and restore
### Daily backup example
```bash
mkdir -p backups
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db \
  sh -lc 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "backups/vnengine_$(date +%F).sql"
```

### Restore test (staging recommended)
```bash
cat backups/vnengine_YYYY-MM-DD.sql | docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db \
  sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

## 8) CI/CD with GitHub Actions (SSH deploy)
Workflow file: `.github/workflows/deploy-prod.yml`

Server-side command used by CI:
```bash
bash scripts/deploy_from_ci.sh main
```

### One-time setup
1. Ensure repo exists at: `/home/vnenginexyz/vnengine.xyz`
2. Ensure `vnenginexyz` can run Docker (in `docker` group).
3. Add a CI SSH public key into `/home/vnenginexyz/.ssh/authorized_keys`.
4. Configure GitHub repository secrets:
   - `VPS_HOST` (example: `103.78.3.155`)
   - `VPS_PORT` (example: `22`)
   - `VPS_USER` (example: `vnenginexyz`)
   - `VPS_SSH_KEY` (private key content used by GitHub Actions)
   - `VPS_KNOWN_HOSTS` (output of `ssh-keyscan -p 22 <host>`)

### Trigger
- Auto deploy on push to `main`
- Manual deploy via `workflow_dispatch`
