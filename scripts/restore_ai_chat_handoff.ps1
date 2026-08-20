param(
    [string]$ComposeFile = "infra/ai-knowledge/compose.yaml",
    [string]$Database = "tradingweb_knowledge_r2_handoff",
    [string]$DatabaseUser = "tradingweb_knowledge",
    [string]$Release = "r2_typed_table_v2_20260726_rc2"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$resolvedCompose = (Resolve-Path (Join-Path $repoRoot $ComposeFile)).Path
$dump = Join-Path $repoRoot (
    "output/ai_knowledge_release/$Release/knowledge_r2_typed_table_v2.dump"
)
if (-not (Test-Path -LiteralPath $dump -PathType Leaf)) {
    throw "Missing packaged knowledge dump: $dump"
}
if ($Database -notmatch '^tradingweb_knowledge_r2_[a-z0-9_]+$') {
    throw "Unsafe handoff database name: $Database"
}

$containerId = (
    docker compose -f $resolvedCompose ps -q postgres
).Trim()
if (-not $containerId) {
    throw "AI knowledge PostgreSQL container is not running."
}

$exists = (
    docker exec $containerId psql `
        -U $DatabaseUser `
        -d postgres `
        -At `
        -c "SELECT 1 FROM pg_database WHERE datname = '$Database';"
).Trim()
if ($exists -eq "1") {
    throw "Database already exists; refusing to overwrite: $Database"
}

$containerDump = "/tmp/ai_chat_handoff.dump"
try {
    docker cp $dump "${containerId}:${containerDump}" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
    docker exec $containerId createdb -U $DatabaseUser $Database
    if ($LASTEXITCODE -ne 0) { throw "createdb failed" }
    docker exec $containerId pg_restore `
        -U $DatabaseUser `
        -d $Database `
        --exit-on-error `
        $containerDump
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }

    $counts = (
        docker exec $containerId psql `
            -U $DatabaseUser `
            -d $Database `
            -At `
            -c @"
SELECT
  (SELECT count(*) FROM ai_knowledge_documents),
  (SELECT count(*) FROM ai_knowledge_document_versions),
  (SELECT count(*) FROM ai_knowledge_chunks),
  (SELECT count(*) FROM ai_knowledge_chunk_embeddings);
"@
    ).Trim()
    Write-Output "handoff_restore_pass database=$Database counts=$counts"
}
catch {
    docker exec $containerId dropdb `
        -U $DatabaseUser `
        --if-exists `
        $Database | Out-Null
    throw
}
finally {
    docker exec $containerId rm -f $containerDump | Out-Null
}
