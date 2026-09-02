param(
    [string]$ComposeFile = "infra/ai-knowledge/compose.pg18.yaml",
    [string]$Service = "postgres18",
    [string]$Database = "tradingweb_knowledge_r2_evaluation_1103_20260829",
    [string]$DatabaseUser = "tradingweb_knowledge",
    [string]$DumpFile = "pgdata/imports/tradingweb_r2_official_candidate_20260829.pg18.dump",
    [string]$ExpectedSha256 = "69222f5d9dd700eaceac033982fccedce172b85c24a3ef63d1dafe9e72eb9570"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$resolvedCompose = (Resolve-Path (Join-Path $repoRoot $ComposeFile)).Path
$resolvedDump = (Resolve-Path (Join-Path $repoRoot $DumpFile)).Path
$allowedDumpRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot "pgdata\imports"))

if (-not $resolvedDump.StartsWith($allowedDumpRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing dump outside the repository's ignored pgdata/imports directory: $resolvedDump"
}
if ($Database -notmatch '^tradingweb_knowledge_r2_(evaluation|candidate|handoff)_[a-z0-9_]+$') {
    throw "Unsafe restore database name: $Database"
}

$actualSha256 = (Get-FileHash -LiteralPath $resolvedDump -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualSha256 -ne $ExpectedSha256.ToLowerInvariant()) {
    throw "Dump checksum mismatch: expected=$ExpectedSha256 actual=$actualSha256"
}

$containerId = (docker compose -f $resolvedCompose ps -q $Service).Trim()
if (-not $containerId) {
    throw "PostgreSQL 18 container is not running: service=$Service"
}

$serverVersion = (docker exec $containerId psql -U $DatabaseUser -d postgres -Atc "SHOW server_version;").Trim()
$restoreVersion = (docker exec $containerId pg_restore --version).Trim()
if ($serverVersion -notmatch '^18\.') {
    throw "Expected PostgreSQL 18 server, got: $serverVersion"
}
if ($restoreVersion -notmatch ' 18\.') {
    throw "Expected pg_restore 18, got: $restoreVersion"
}

$exists = @(
    docker exec $containerId psql `
        -U $DatabaseUser `
        -d postgres `
        -At `
        -c "SELECT 1 FROM pg_database WHERE datname = '$Database';"
) -join ""
$exists = $exists.Trim()
if ($exists -eq "1") {
    throw "Database already exists; refusing to overwrite: $Database"
}

$containerDump = "/imports/$([System.IO.Path]::GetFileName($resolvedDump))"
$created = $false
try {
    docker exec $containerId createdb -U $DatabaseUser -O $DatabaseUser $Database
    if ($LASTEXITCODE -ne 0) { throw "createdb failed" }
    $created = $true

    docker exec $containerId psql `
        -U $DatabaseUser `
        -d $Database `
        -v ON_ERROR_STOP=1 `
        -c "CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;"
    if ($LASTEXITCODE -ne 0) { throw "CREATE EXTENSION vector failed" }

    docker exec $containerId pg_restore `
        -U $DatabaseUser `
        -d $Database `
        --no-owner `
        --no-acl `
        --no-comments `
        --exit-on-error `
        --single-transaction `
        $containerDump
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }

    $verificationSql = @"
SELECT json_build_object(
  'documents', (SELECT count(*) FROM ai_knowledge_documents),
  'versions', (SELECT count(*) FROM ai_knowledge_document_versions),
  'chunks', (SELECT count(*) FROM ai_knowledge_chunks),
  'embeddings', (SELECT count(*) FROM ai_knowledge_chunk_embeddings),
  'active_versions', (SELECT count(*) FROM ai_knowledge_document_versions WHERE is_active),
  'published_versions', (SELECT count(*) FROM ai_knowledge_document_versions WHERE lifecycle = 'published'),
  'searchable_chunks', (SELECT count(*) FROM ai_knowledge_chunks WHERE searchable),
  'answer_accepted_versions', (SELECT count(*) FROM ai_knowledge_document_versions WHERE answer_acceptance = 'accepted'),
  'staged_indexes', (SELECT count(*) FROM ai_knowledge_embedding_indexes WHERE status = 'staged'),
  'active_indexes', (SELECT count(*) FROM ai_knowledge_embedding_indexes WHERE status = 'active'),
  'vector_dims', (SELECT coalesce(max(vector_dims(embedding)), 0) FROM ai_knowledge_chunk_embeddings),
  'orphan_embeddings', (
      SELECT count(*)
      FROM ai_knowledge_chunk_embeddings embedding
      LEFT JOIN ai_knowledge_chunks chunk ON chunk.chunk_id = embedding.chunk_id
      WHERE chunk.chunk_id IS NULL
  ),
  'content_hash_mismatches', (
      SELECT count(*)
      FROM ai_knowledge_chunk_embeddings embedding
      JOIN ai_knowledge_chunks chunk ON chunk.chunk_id = embedding.chunk_id
      WHERE embedding.content_sha256 <> chunk.content_sha256
  ),
  'postgres_version', current_setting('server_version'),
  'pgvector_version', (SELECT extversion FROM pg_extension WHERE extname = 'vector')
);
"@
    $verificationJson = (
        docker exec $containerId psql `
            -U $DatabaseUser `
            -d $Database `
            -At `
            -v ON_ERROR_STOP=1 `
            -c $verificationSql
    ).Trim()
    if ($LASTEXITCODE -ne 0) { throw "restore verification query failed" }

    $verification = $verificationJson | ConvertFrom-Json
    $expected = @{
        documents = 1103
        versions = 1103
        chunks = 140306
        embeddings = 140306
        active_versions = 0
        published_versions = 0
        searchable_chunks = 0
        answer_accepted_versions = 0
        staged_indexes = 1
        active_indexes = 0
        vector_dims = 1024
        orphan_embeddings = 0
        content_hash_mismatches = 0
    }
    foreach ($name in $expected.Keys) {
        if ([long]$verification.$name -ne [long]$expected[$name]) {
            throw "Restore verification mismatch for ${name}: expected=$($expected[$name]) actual=$($verification.$name)"
        }
    }
    if ($verification.pgvector_version -ne "0.8.2") {
        throw "Expected pgvector 0.8.2, got: $($verification.pgvector_version)"
    }

    Write-Output "r2_official_candidate_restore_pass database=$Database"
    Write-Output $verificationJson
}
catch {
    if ($created) {
        docker exec $containerId dropdb -U $DatabaseUser --if-exists $Database | Out-Null
    }
    throw
}
