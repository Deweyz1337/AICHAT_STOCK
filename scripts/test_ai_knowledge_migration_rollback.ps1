param(
    [string]$ComposeFile = "infra/ai-knowledge/compose.yaml",
    [string]$DatabaseUser = "tradingweb_knowledge"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$resolvedCompose = (Resolve-Path (Join-Path $repoRoot $ComposeFile)).Path
$containerId = (docker compose -f $resolvedCompose ps -q postgres).Trim()
if (-not $containerId) {
    throw "AI knowledge PostgreSQL container is not running."
}

$stamp = Get-Date -Format "yyyyMMddHHmmss"
$drillDatabase = "tradingweb_knowledge_migration_$stamp"
if ($drillDatabase -notmatch '^tradingweb_knowledge_migration_\d{14}$') {
    throw "Unsafe migration drill database name: $drillDatabase"
}

docker exec $containerId createdb -U $DatabaseUser $drillDatabase
if ($LASTEXITCODE -ne 0) { throw "createdb failed" }

$previousDatabase = $env:KNOWLEDGE_POSTGRES_DB
$env:KNOWLEDGE_POSTGRES_DB = $drillDatabase
$env:DJANGO_SETTINGS_MODULE = "config.settings_knowledge_local"

try {
    Push-Location (Join-Path $repoRoot "backend")
    python manage.py migrate --noinput --verbosity 0
    if ($LASTEXITCODE -ne 0) { throw "forward migration failed" }
    python manage.py migrate ai_knowledge zero --noinput --verbosity 0
    if ($LASTEXITCODE -ne 0) { throw "rollback migration failed" }

    $afterRollback = (docker exec $containerId psql -U $DatabaseUser -d $drillDatabase -At -c "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'ai_knowledge_%';").Trim()
    if ($afterRollback -ne "0") { throw "Rollback left $afterRollback AI knowledge tables" }

    python manage.py migrate ai_knowledge --noinput --verbosity 0
    if ($LASTEXITCODE -ne 0) { throw "re-apply migration failed" }
    $afterReapply = (docker exec $containerId psql -U $DatabaseUser -d $drillDatabase -At -c "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'ai_knowledge_%';").Trim()
    if ($afterReapply -ne "6") { throw "Expected 6 AI knowledge tables after re-apply, got $afterReapply" }

    Write-Output "migration_rollback_pass rollback_tables=$afterRollback reapplied_tables=$afterReapply"
}
finally {
    Pop-Location
    if ($null -eq $previousDatabase) {
        Remove-Item Env:KNOWLEDGE_POSTGRES_DB -ErrorAction SilentlyContinue
    }
    else {
        $env:KNOWLEDGE_POSTGRES_DB = $previousDatabase
    }
    docker exec $containerId dropdb -U $DatabaseUser --if-exists $drillDatabase | Out-Null
}
