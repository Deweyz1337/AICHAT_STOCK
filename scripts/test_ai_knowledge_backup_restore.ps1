param(
    [string]$ComposeFile = "infra/ai-knowledge/compose.yaml",
    [string]$Database = "tradingweb_knowledge",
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
$restoreDatabase = "tradingweb_knowledge_restore_$stamp"
if ($restoreDatabase -notmatch '^tradingweb_knowledge_restore_\d{14}$') {
    throw "Unsafe restore database name: $restoreDatabase"
}
$containerDump = "/tmp/ai_knowledge_$stamp.dump"
$backupDirectory = Join-Path $repoRoot "output/ai_knowledge_backup"
New-Item -ItemType Directory -Force -Path $backupDirectory | Out-Null
$hostDump = Join-Path $backupDirectory "ai_knowledge_$stamp.dump"

docker exec $containerId pg_dump -U $DatabaseUser -d $Database -Fc -f $containerDump
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
docker cp "${containerId}:${containerDump}" $hostDump | Out-Null
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }

$countSql = @"
SELECT
  (SELECT count(*) FROM ai_knowledge_documents),
  (SELECT count(*) FROM ai_knowledge_document_versions),
  (SELECT count(*) FROM ai_knowledge_chunks),
  (SELECT count(*) FROM ai_knowledge_chunks WHERE searchable),
  (SELECT count(*) FROM ai_knowledge_embedding_indexes),
  (SELECT count(*) FROM ai_knowledge_chunk_embeddings);
"@

try {
    docker exec $containerId createdb -U $DatabaseUser $restoreDatabase
    if ($LASTEXITCODE -ne 0) { throw "createdb failed" }
    docker exec $containerId pg_restore -U $DatabaseUser -d $restoreDatabase $containerDump
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }

    $sourceCounts = (docker exec $containerId psql -U $DatabaseUser -d $Database -At -c $countSql).Trim()
    $restoreCounts = (docker exec $containerId psql -U $DatabaseUser -d $restoreDatabase -At -c $countSql).Trim()
    if ($sourceCounts -ne $restoreCounts) {
        throw "Restore verification mismatch: source=$sourceCounts restored=$restoreCounts"
    }
    Write-Output "backup_restore_pass counts=$sourceCounts backup=$hostDump"
}
finally {
    docker exec $containerId dropdb -U $DatabaseUser --if-exists $restoreDatabase | Out-Null
    if ($containerDump -match '^/tmp/ai_knowledge_\d{14}\.dump$') {
        docker exec $containerId rm -f $containerDump | Out-Null
    }
}
