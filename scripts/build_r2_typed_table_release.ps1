[CmdletBinding()]
param(
    [string]$SourceRoot = 'D:\Q126_25Y_24Y_vn100 audited',
    [string]$SourceManifest = 'D:\Q126_25Y_24Y_vn100 audited\manifest\corpus_manifest.jsonl',
    [string]$SourceDatabase = 'tradingweb_knowledge_r2_candidate_20260724',
    [string]$TargetDatabase = 'tradingweb_knowledge_r2_typed_v2_20260724',
    [string]$CorpusId = 'vn100-r2-release-candidate-20260724-v1',
    [string]$OutputDirectory = 'output\ai_knowledge_release\r2_typed_table_v2',
    [string]$Container = 'ai-knowledge-postgres-1',
    [switch]$UseExistingDatabase,
    [switch]$ReuseTypedTables,
    [switch]$SkipDatabaseDump
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$resolvedSourceRoot = (Resolve-Path $SourceRoot).Path
$resolvedSourceManifest = (Resolve-Path $SourceManifest).Path
$resolvedOutput = [System.IO.Path]::GetFullPath(
    (Join-Path $repoRoot $OutputDirectory)
)
$embeddingSource = Join-Path $repoRoot 'contracts\ai_knowledge\v1\embedding_release_candidate_20260724.v1.json'

$manifestRows = @(
    Get-Content -LiteralPath $resolvedSourceManifest -Encoding UTF8 |
        Where-Object { $_.Trim() } |
        ForEach-Object { $_ | ConvertFrom-Json }
)
if ($manifestRows.Count -ne 293) {
    throw "Expected 293 source documents, found $($manifestRows.Count)."
}

$sourceFailures = @()
foreach ($row in $manifestRows) {
    $sourcePath = Join-Path $resolvedSourceRoot $row.package_path
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        $sourceFailures += "missing:$($row.package_path)"
        continue
    }
    $actualHash = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne [string]$row.packaged_document_hash) {
        $sourceFailures += "hash:$($row.package_path)"
    }
}
if ($sourceFailures.Count) {
    throw "Source validation failed: $($sourceFailures[0..([Math]::Min(9, $sourceFailures.Count - 1))] -join ', ')"
}

if (-not $UseExistingDatabase) {
    $exists = (@(& docker exec $Container psql -U tradingweb_knowledge -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='$TargetDatabase'") -join '').Trim()
    if ($exists -eq '1') {
        throw "Target database already exists: $TargetDatabase. Use -UseExistingDatabase only for an intentional incremental rebuild."
    }
    $activeConnections = [int]((& docker exec $Container psql -U tradingweb_knowledge -d postgres -Atc "SELECT count(*) FROM pg_stat_activity WHERE datname='$SourceDatabase'").Trim())
    if ($activeConnections -ne 0) {
        throw "Source database has $activeConnections active connection(s); refusing template clone."
    }
    & docker exec $Container createdb -U tradingweb_knowledge -T $SourceDatabase $TargetDatabase
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to clone local database."
    }
} else {
    $exists = (@(& docker exec $Container psql -U tradingweb_knowledge -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='$TargetDatabase'") -join '').Trim()
    if ($exists -ne '1') {
        throw "Requested existing target database does not exist: $TargetDatabase"
    }
}

New-Item -ItemType Directory -Path $resolvedOutput -Force | Out-Null
Copy-Item -LiteralPath $resolvedSourceManifest -Destination (Join-Path $resolvedOutput 'source_manifest.jsonl') -Force
Copy-Item -LiteralPath $embeddingSource -Destination (Join-Path $resolvedOutput 'embedding_manifest.json') -Force

$env:DJANGO_SETTINGS_MODULE = 'config.settings_knowledge_local'
$env:KNOWLEDGE_POSTGRES_DB = $TargetDatabase
$typedJsonl = Join-Path $resolvedOutput 'typed_tables.jsonl'
$backfillArgs = @(
    (Join-Path $repoRoot 'backend\manage.py'),
    'materialize_typed_tables_v2',
    '--tenant-key', 'public',
    '--corpus-id', $CorpusId,
    '--batch-size', '500',
    '--export-jsonl', $typedJsonl
)
if ($ReuseTypedTables) {
    $backfillArgs += '--reuse-existing'
}
$backfillOutput = & python @backfillArgs
if ($LASTEXITCODE -ne 0) {
    throw "Typed-table V2 backfill failed."
}
$backfillJson = @($backfillOutput)[-1]
$backfillSummary = $backfillJson | ConvertFrom-Json
$backfillJson | Set-Content -LiteralPath (Join-Path $resolvedOutput 'typed_table_backfill.json') -Encoding UTF8

$databaseDocumentCount = [int]((& docker exec $Container psql -U tradingweb_knowledge -d $TargetDatabase -Atc "SELECT count(*) FROM ai_knowledge_document_versions v JOIN ai_knowledge_documents d ON d.id=v.document_id WHERE d.corpus_id='$CorpusId'").Trim())
if ($databaseDocumentCount -ne 293) {
    throw "Target database contains $databaseDocumentCount document versions, expected 293."
}

if (-not $SkipDatabaseDump) {
    $containerDump = "/tmp/r2_typed_table_v2_$([Guid]::NewGuid().ToString('N')).dump"
    & docker exec $Container pg_dump -U tradingweb_knowledge -Fc -d $TargetDatabase -f $containerDump
    if ($LASTEXITCODE -ne 0) {
        throw "Database dump failed."
    }
    & docker cp "${Container}:${containerDump}" (Join-Path $resolvedOutput 'knowledge_r2_typed_table_v2.dump')
    if ($LASTEXITCODE -ne 0) {
        throw "Database dump copy failed."
    }
    & docker exec $Container rm -f $containerDump
}

'' | Set-Content -LiteralPath (Join-Path $resolvedOutput 'accepted_claims.jsonl') -Encoding UTF8
@{
    schema = 'typed-table-component-benchmark/v2'
    status = 'pending'
    reason = 'Acceptance tests have not run yet.'
} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $resolvedOutput 'benchmark_report.json') -Encoding UTF8
@{
    schema = 'typed-table-chat-e2e/v2'
    status = 'pending'
    reason = 'Chat E2E has not run yet.'
} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $resolvedOutput 'e2e_report.json') -Encoding UTF8

$sourceManifestHash = (Get-FileHash -LiteralPath (Join-Path $resolvedOutput 'source_manifest.jsonl') -Algorithm SHA256).Hash.ToLowerInvariant()
$releaseManifest = [ordered]@{
    schema = 'ai-knowledge-typed-table-release/v2'
    generated_at = [DateTimeOffset]::UtcNow.ToString('o')
    deployment_executed = $false
    production_database_modified = $false
    document_count = 293
    database = $TargetDatabase
    corpus_id = $CorpusId
    git_head = (& git -C $repoRoot rev-parse HEAD).Trim()
    source_manifest = [ordered]@{
        path = 'source_manifest.jsonl'
        sha256 = $sourceManifestHash
    }
    typed_table = [ordered]@{
        schema_version = 'typed-financial-table/v2'
        parser_version = 'canonical-financial-table-parser/v2'
        table_count = [int]$backfillSummary.typed_table_count
        searchable_count = [int]$backfillSummary.searchable_table_count
        unresolved_count = [int]$backfillSummary.unresolved_table_count
        chunk_content_rebuilt = $false
        embeddings_rebuilt = $false
    }
    embedding = [ordered]@{
        included = $true
        manifest_path = 'embedding_manifest.json'
        model_id = 'BAAI/bge-m3'
        revision = '5617a9f61b028005a4858fdac845db406aefb181'
        dimension = 1024
        reused_without_reencoding = $true
    }
    benchmark_report = 'benchmark_report.json'
    e2e_report = 'e2e_report.json'
    accepted_claims = 'accepted_claims.jsonl'
    database_dump = if ($SkipDatabaseDump) { $null } else { 'knowledge_r2_typed_table_v2.dump' }
}
$releaseManifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $resolvedOutput 'release_manifest.json') -Encoding UTF8

$releaseManifest | ConvertTo-Json -Depth 8
