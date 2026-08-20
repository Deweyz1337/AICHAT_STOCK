# Start Django chat process on :8001 for local dual-process dogfood.
# Pair with main API on :8000 and (optional) Vite VITE_CHAT_PROXY=1.
#
# Prerequisites:
#   - Repo-root .env with AI_CHAT_ENABLED=true (local only; default remains false)
#   - Redis for inflight (REDIS_URL, default redis://127.0.0.1:6379/0)
#   - SSH tunnel / DB already reachable if using VPS Postgres
#
# Usage (from repo root):
#   .\scripts\run_chat_local.ps1
#   .\scripts\run_chat_local.ps1 -Bind 127.0.0.1 -Port 8001

param(
    [string]$Bind = "127.0.0.1",
    [int]$Port = 8001
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
    Write-Warning "No .venv python found; using '$Python' from PATH."
}

Write-Host "AI chat dogfood process: http://${Bind}:${Port}/"
Write-Host "  - Main API should stay on :8000"
Write-Host "  - Vite: set VITE_CHAT_PROXY=1 so /api/v1/ai/chat -> :${Port}"
Write-Host "  - Docs: docs/LOCAL_DEV_RUNBOOK.md (AI Chat dual-process dogfood)"
Write-Host ""

& $Python "backend\manage.py" runserver "${Bind}:${Port}"
