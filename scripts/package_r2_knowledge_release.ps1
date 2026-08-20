param(
    [string]$Database = "tradingweb_knowledge_r2_candidate_20260724",
    [string]$ComposeFile = "infra/ai-knowledge/compose.yaml",
    [string]$ValidationReport = "output/ai_knowledge_eval/r2_release_candidate_20260724/embedding_validation_ready.json",
    [string]$RetrievalValidationReport = "output/ai_knowledge_eval/r2_release_candidate_20260724/retrieval_validation.json",
    [string]$InvestorNoteReport = "output/ai_knowledge_eval/r2_release_candidate_20260724/investor_note_retrieval_development.json",
    [string]$FreezeManifest = "output/ai_knowledge_eval/r2_release_candidate_20260724/corpus_freeze_manifest.json",
    [string]$EmbeddingManifest = "contracts/ai_knowledge/v1/embedding_release_candidate_20260724.v1.json",
    [string]$OutputDirectory = "output/ai_knowledge_release/r2_candidate_20260724",
    [string]$RestoreRehearsalDatabase = "tradingweb_knowledge_r2_restore_rehearsal_20260724"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$resolvedCompose = (Resolve-Path (Join-Path $repoRoot $ComposeFile)).Path
$resolvedValidation = (Resolve-Path (Join-Path $repoRoot $ValidationReport)).Path
$resolvedRetrievalValidation = (Resolve-Path (
    Join-Path $repoRoot $RetrievalValidationReport
)).Path
$resolvedInvestorNote = (Resolve-Path (Join-Path $repoRoot $InvestorNoteReport)).Path
$resolvedFreeze = (Resolve-Path (Join-Path $repoRoot $FreezeManifest)).Path
$resolvedEmbedding = (Resolve-Path (Join-Path $repoRoot $EmbeddingManifest)).Path

if ($Database -notmatch '^tradingweb_knowledge_r2_candidate_\d{8}$') {
    throw "Unsafe candidate database name: $Database"
}
if ($RestoreRehearsalDatabase -notmatch '^tradingweb_knowledge_r2_restore_rehearsal_\d{8}$') {
    throw "Unsafe restore rehearsal database name: $RestoreRehearsalDatabase"
}
$validation = Get-Content -Raw -LiteralPath $resolvedValidation | ConvertFrom-Json
if ($validation.status -ne "ready") {
    throw "Embedding validation is not ready: $($validation.status)"
}
if ($validation.gates.deployment_executed -ne $false) {
    throw "Validation report unexpectedly records deployment."
}
$retrievalValidation = Get-Content -Raw -LiteralPath $resolvedRetrievalValidation | ConvertFrom-Json
if ($retrievalValidation.status -ne "pass") {
    throw "Retrieval regression validation did not pass."
}
$investorNoteValidation = Get-Content -Raw -LiteralPath $resolvedInvestorNote | ConvertFrom-Json
if ($investorNoteValidation.status -ne "pass") {
    throw "Investor-note retrieval validation did not pass."
}

$output = Join-Path $repoRoot $OutputDirectory
New-Item -ItemType Directory -Path $output -Force | Out-Null
$containerId = (docker compose -f $resolvedCompose ps -q postgres).Trim()
if (-not $containerId) {
    throw "AI knowledge PostgreSQL container is not running."
}

$dumpName = "knowledge_r2_candidate_20260724.dump"
$containerDump = "/tmp/$dumpName"
$hostDump = Join-Path $output $dumpName
docker exec $containerId pg_dump `
    -U tradingweb_knowledge `
    -d $Database `
    -Fc `
    --no-owner `
    --no-acl `
    -f $containerDump
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
docker cp "${containerId}:$containerDump" $hostDump
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
docker exec $containerId rm -f $containerDump

Copy-Item -LiteralPath $resolvedValidation -Destination (Join-Path $output "embedding_validation.json") -Force
Copy-Item -LiteralPath $resolvedRetrievalValidation -Destination (Join-Path $output "retrieval_validation.json") -Force
Copy-Item -LiteralPath $resolvedInvestorNote -Destination (Join-Path $output "investor_note_retrieval_validation.json") -Force
Copy-Item -LiteralPath $resolvedFreeze -Destination (Join-Path $output "corpus_freeze_manifest.json") -Force
Copy-Item -LiteralPath $resolvedEmbedding -Destination (Join-Path $output "embedding_manifest.json") -Force

$restoreExists = ((
    docker exec $containerId psql `
        -U tradingweb_knowledge `
        -d postgres `
        -At `
        -c "SELECT 1 FROM pg_database WHERE datname='$RestoreRehearsalDatabase'"
) | Out-String).Trim()
if ($LASTEXITCODE -ne 0) { throw "Restore rehearsal database preflight failed" }
if ($restoreExists) {
    throw "Restore rehearsal database already exists; refusing to overwrite: $RestoreRehearsalDatabase"
}
docker exec $containerId createdb `
    -U tradingweb_knowledge `
    $RestoreRehearsalDatabase
if ($LASTEXITCODE -ne 0) { throw "Restore rehearsal createdb failed" }
$containerRestoreDump = "/tmp/$dumpName"
docker cp $hostDump "${containerId}:$containerRestoreDump"
if ($LASTEXITCODE -ne 0) { throw "Copying dump for restore rehearsal failed" }
docker exec $containerId pg_restore `
    -U tradingweb_knowledge `
    -d $RestoreRehearsalDatabase `
    --no-owner `
    --no-acl `
    --exit-on-error `
    $containerRestoreDump
if ($LASTEXITCODE -ne 0) { throw "Restore rehearsal pg_restore failed" }
docker exec $containerId rm -f $containerRestoreDump

$python = (Resolve-Path (Join-Path $repoRoot ".venv/Scripts/python.exe")).Path
$validator = (Resolve-Path (Join-Path $repoRoot "scripts/validate_r2_embedding_release_candidate.py")).Path
$restoreValidationPath = Join-Path $output "restore_rehearsal_validation.json"
$previousDatabase = $env:KNOWLEDGE_POSTGRES_DB
$previousSettings = $env:DJANGO_SETTINGS_MODULE
try {
    $env:KNOWLEDGE_POSTGRES_DB = $RestoreRehearsalDatabase
    $env:DJANGO_SETTINGS_MODULE = "config.settings_knowledge_local"
    & $python $validator `
        --corpus-id $validation.corpus_id `
        --index-id $validation.index_id `
        --manifest $resolvedEmbedding `
        --output $restoreValidationPath `
        --require-ready
    if ($LASTEXITCODE -ne 0) { throw "Restore rehearsal validation failed" }
}
finally {
    if ($null -eq $previousDatabase) {
        Remove-Item Env:KNOWLEDGE_POSTGRES_DB -ErrorAction SilentlyContinue
    }
    else {
        $env:KNOWLEDGE_POSTGRES_DB = $previousDatabase
    }
    if ($null -eq $previousSettings) {
        Remove-Item Env:DJANGO_SETTINGS_MODULE -ErrorAction SilentlyContinue
    }
    else {
        $env:DJANGO_SETTINGS_MODULE = $previousSettings
    }
}
$restoreValidation = Get-Content -Raw -LiteralPath $restoreValidationPath | ConvertFrom-Json
if ($restoreValidation.status -ne "ready") {
    throw "Restored database is not ready: $($restoreValidation.status)"
}

$gitHead = (git -C $repoRoot rev-parse HEAD).Trim()
$gitStatus = @(git -C $repoRoot status --porcelain)
$artifacts = Get-ChildItem -LiteralPath $output -File | Sort-Object Name | ForEach-Object {
    [ordered]@{
        name = $_.Name
        bytes = $_.Length
        sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.ToLowerInvariant()
    }
}
$manifest = [ordered]@{
    schema = "ai-knowledge-r2-local-release-bundle/v1"
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    status = "offline_preproduction_candidate"
    promotion_eligible = $false
    deployment_authorized = $false
    database = $Database
    corpus_id = $validation.corpus_id
    index_id = $validation.index_id
    git_head = $gitHead
    working_tree_clean = ($gitStatus.Count -eq 0)
    validation = $validation.summary
    artifacts = @($artifacts)
    restore_contract = [ordered]@{
        postgres = "16"
        pgvector = "0.8.2"
        restore_into_new_database = $true
        restore_over_existing_database = $false
        activate_after_restore = $false
    }
    restore_rehearsal = [ordered]@{
        database = $RestoreRehearsalDatabase
        status = $restoreValidation.status
        validation_failure_count = $restoreValidation.summary.failure_count
        retained_for_inspection = $true
    }
    remaining_gates = @(
        "independent_human_review",
        "approved_holdout",
        "source_rights_and_retention",
        "staging_concurrent_load",
        "product_ops_signoff"
    )
}
$manifestPath = Join-Path $output "release_manifest.json"
$manifest | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $manifestPath -Encoding utf8

$checksums = Get-ChildItem -LiteralPath $output -File |
    Sort-Object Name |
    ForEach-Object {
        "$( (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.ToLowerInvariant() )  $($_.Name)"
    }
$checksums | Set-Content -LiteralPath (Join-Path $output "SHA256SUMS") -Encoding ascii

Write-Output "r2_release_bundle_ready path=$output dump=$hostDump deployment_authorized=false"
