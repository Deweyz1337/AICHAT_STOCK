param(
    [string]$Database = "tradingweb_knowledge_r2_candidate_20260724",
    [string]$IndexId = "vn100-bge-m3-r2-release-candidate-20260724-v1",
    [string]$CorpusId = "vn100-r2-release-candidate-20260724-v1",
    [string]$ComposeFile = "infra/ai-knowledge/compose.yaml",
    [int]$PollSeconds = 60,
    [int]$MaximumWorkerRestarts = 3
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$compose = (Resolve-Path (Join-Path $repoRoot $ComposeFile)).Path
$python = (Resolve-Path (Join-Path $repoRoot ".venv/Scripts/python.exe")).Path
$manage = (Resolve-Path (Join-Path $repoRoot "backend/manage.py")).Path
$manifest = (Resolve-Path (
    Join-Path $repoRoot "contracts/ai_knowledge/v1/embedding_release_candidate_20260724.v1.json"
)).Path
$validator = (Resolve-Path (
    Join-Path $repoRoot "scripts/validate_r2_embedding_release_candidate.py"
)).Path
$validationOutput = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/embedding_validation_ready.json"
)
$packageScript = (Resolve-Path (
    Join-Path $repoRoot "scripts/package_r2_knowledge_release.ps1"
)).Path

if ($Database -notmatch '^tradingweb_knowledge_r2_candidate_\d{8}$') {
    throw "Unsafe candidate database name: $Database"
}
if ($PollSeconds -lt 15) {
    throw "PollSeconds must be at least 15"
}

$containerId = (docker compose -f $compose ps -q postgres).Trim()
if (-not $containerId) {
    throw "AI knowledge PostgreSQL container is not running."
}

function Get-IndexState {
    $row = (
        docker exec $containerId psql `
            -U tradingweb_knowledge `
            -d $Database `
            -At `
            -F "|" `
            -c "SELECT status,expected_chunk_count,embedded_chunk_count,COALESCE(error_message,'') FROM ai_knowledge_embedding_indexes WHERE index_id='$IndexId'"
    ).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $row) {
        throw "Unable to read candidate index state"
    }
    $parts = $row.Split("|", 4)
    return [pscustomobject]@{
        Status = $parts[0]
        Expected = [int]$parts[1]
        Embedded = [int]$parts[2]
        ErrorMessage = $parts[3]
    }
}

function Test-EmbeddingWorker {
    $match = Get-CimInstance Win32_Process |
        Where-Object {
            $_.Name -match '^python(?:\.exe)?$' -and
            $_.CommandLine -like "*build_knowledge_embedding_index*" -and
            $_.CommandLine -like "*$IndexId*"
        } |
        Select-Object -First 1
    return $null -ne $match
}

function Start-EmbeddingWorker {
    $workerOut = Join-Path $repoRoot (
        "output/ai_knowledge_eval/r2_release_candidate_20260724/embedding_build.resume.stdout.log"
    )
    $workerErr = Join-Path $repoRoot (
        "output/ai_knowledge_eval/r2_release_candidate_20260724/embedding_build.resume.stderr.log"
    )
    $arguments = @(
        $manage,
        "build_knowledge_embedding_index",
        "--manifest", $manifest,
        "--model", "bge_m3",
        "--index-id", $IndexId,
        "--tenant-key", "public",
        "--corpus-id", $CorpusId,
        "--cache-dir", "D:\TRADINGWEB_R2_HF_CACHE",
        "--checkpoint-size", "64",
        "--source-mode", "staged",
        "--offline-candidate-only",
        "--reuse-database", "tradingweb_knowledge_simulation_eval",
        "--reuse-index-id", "vn100-bge-m3-20260722-simulation-eval-v1"
    )
    $env:KNOWLEDGE_POSTGRES_DB = $Database
    $env:DJANGO_SETTINGS_MODULE = "config.settings_knowledge_local"
    $env:HF_HOME = "D:\TRADINGWEB_R2_HF_CACHE"
    $env:HF_HUB_OFFLINE = "1"
    $env:TRANSFORMERS_OFFLINE = "1"
    Start-Process `
        -FilePath $python `
        -ArgumentList $arguments `
        -WorkingDirectory $repoRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $workerOut `
        -RedirectStandardError $workerErr
}

$restartCount = 0
while ($true) {
    $state = Get-IndexState
    Write-Output (
        "candidate_progress timestamp={0} status={1} embedded={2}/{3}" -f
        (Get-Date).ToUniversalTime().ToString("o"),
        $state.Status,
        $state.Embedded,
        $state.Expected
    )
    if ($state.Status -eq "failed") {
        throw "Embedding index failed: $($state.ErrorMessage)"
    }
    if ($state.Status -eq "staged" -and $state.Embedded -eq $state.Expected) {
        break
    }
    if (-not (Test-EmbeddingWorker)) {
        if ($restartCount -ge $MaximumWorkerRestarts) {
            throw "Embedding worker disappeared and restart limit was reached"
        }
        $restartCount += 1
        Write-Output "embedding_worker_restart attempt=$restartCount"
        Start-EmbeddingWorker
    }
    Start-Sleep -Seconds $PollSeconds
}

$env:KNOWLEDGE_POSTGRES_DB = $Database
$env:DJANGO_SETTINGS_MODULE = "config.settings_knowledge_local"
& $python $validator `
    --corpus-id $CorpusId `
    --index-id $IndexId `
    --manifest $manifest `
    --output $validationOutput `
    --require-ready
if ($LASTEXITCODE -ne 0) {
    throw "Final embedding validation failed"
}

$evaluationDatabase = "tradingweb_knowledge_r2_candidate_eval_20260724"
$evaluationExists = ((
    docker exec $containerId psql `
        -U tradingweb_knowledge `
        -d postgres `
        -At `
        -c "SELECT 1 FROM pg_database WHERE datname='$evaluationDatabase'"
) | Out-String).Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Evaluation database preflight failed"
}
if ($evaluationExists) {
    throw "Evaluation database already exists; refusing to overwrite: $evaluationDatabase"
}
docker exec $containerId createdb `
    -U tradingweb_knowledge `
    -T $Database `
    $evaluationDatabase
if ($LASTEXITCODE -ne 0) {
    throw "Creating isolated evaluation clone failed"
}

$rebasedDataset = (Resolve-Path (
    Join-Path $repoRoot "output/ai_knowledge_eval/r2_release_candidate_20260724/simulated_benchmark_preview.rebased.json"
)).Path
$enableReport = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/evaluation_corpus_enable.json"
)
$env:KNOWLEDGE_POSTGRES_DB = $evaluationDatabase
$env:DJANGO_SETTINGS_MODULE = "config.settings_knowledge_local"
& $python $manage enable_simulated_retrieval_corpus `
    $rebasedDataset `
    --execute `
    --output $enableReport
if ($LASTEXITCODE -ne 0) {
    throw "Enabling the isolated simulation corpus failed"
}

$retrievalEvaluator = (Resolve-Path (
    Join-Path $repoRoot "scripts/evaluate_r2_simulation_preview_retrieval.py"
)).Path
$denseReport = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/retrieval_dense_development.json"
)
$hybridReport = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/retrieval_hybrid_route_alias_development.json"
)
$env:HF_HOME = "D:\TRADINGWEB_R2_HF_CACHE"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
& $python $retrievalEvaluator `
    --dataset $rebasedDataset `
    --embedding-manifest $manifest `
    --index-id $IndexId `
    --cache-dir "D:\TRADINGWEB_R2_HF_CACHE" `
    --mode dense `
    --split development `
    --output $denseReport
if ($LASTEXITCODE -ne 0) {
    throw "Candidate dense retrieval evaluation failed"
}
& $python $retrievalEvaluator `
    --dataset $rebasedDataset `
    --embedding-manifest $manifest `
    --index-id $IndexId `
    --cache-dir "D:\TRADINGWEB_R2_HF_CACHE" `
    --mode hybrid `
    --split development `
    --lexical-weight 0.5 `
    --vector-weight 1.0 `
    --rrf-k 60 `
    --channel-limit 20 `
    --route-aware-aliases `
    --output $hybridReport
if ($LASTEXITCODE -ne 0) {
    throw "Candidate hybrid retrieval evaluation failed"
}

$retrievalValidator = (Resolve-Path (
    Join-Path $repoRoot "scripts/validate_r2_candidate_retrieval_reports.py"
)).Path
$baselineDense = (Resolve-Path (
    Join-Path $repoRoot "output/ai_knowledge_eval/vn100_blind_reviewer_assignments_20260722/simulated_preview_dense_development.json"
)).Path
$baselineHybrid = (Resolve-Path (
    Join-Path $repoRoot "output/ai_knowledge_eval/vn100_blind_reviewer_assignments_20260722/simulated_preview_hybrid_development_route_aliases.json"
)).Path
$retrievalValidation = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/retrieval_validation.json"
)
& $python $retrievalValidator `
    --dense $denseReport `
    --hybrid $hybridReport `
    --baseline-dense $baselineDense `
    --baseline-hybrid $baselineHybrid `
    --index-id $IndexId `
    --expected-embeddings 48149 `
    --output $retrievalValidation
if ($LASTEXITCODE -ne 0) {
    throw "Candidate retrieval regression validation failed"
}

$noteRetrievalEvaluator = (Resolve-Path (
    Join-Path $repoRoot "scripts/evaluate_r2_candidate_note_retrieval.py"
)).Path
$noteDataset = (Resolve-Path (
    Join-Path $repoRoot "output/ai_knowledge_eval/r2_note_table_v2/investor_note_exploratory_uat.v1.json"
)).Path
$noteRetrievalReport = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/investor_note_retrieval_development.json"
)
& $python $noteRetrievalEvaluator `
    --dataset $noteDataset `
    --embedding-manifest $manifest `
    --index-id $IndexId `
    --corpus-id $CorpusId `
    --cache-dir "D:\TRADINGWEB_R2_HF_CACHE" `
    --lexical-weight 1.0 `
    --vector-weight 1.0 `
    --output $noteRetrievalReport
if ($LASTEXITCODE -ne 0) {
    throw "Candidate investor-note retrieval validation failed"
}

& $packageScript -Database $Database
if ($LASTEXITCODE -ne 0) {
    throw "Release packaging or restore rehearsal failed"
}

$bundleAuditor = (Resolve-Path (
    Join-Path $repoRoot "scripts/audit_r2_local_release_bundle.py"
)).Path
$bundleDirectory = Join-Path $repoRoot "output/ai_knowledge_release/r2_candidate_20260724"
$bundleAuditOutput = Join-Path $repoRoot (
    "output/ai_knowledge_eval/r2_release_candidate_20260724/release_bundle_audit.json"
)
& $python $bundleAuditor `
    --bundle $bundleDirectory `
    --output $bundleAuditOutput
if ($LASTEXITCODE -ne 0) {
    throw "Final release bundle audit failed"
}

Write-Output "r2_candidate_finalized deployment_executed=false"
