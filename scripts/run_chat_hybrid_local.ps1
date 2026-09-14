# Persistent local corpus profile: start the encoder, verify it, then start Chat.
param([int]$Port = 8008, [string]$TraceDir = "output/chat_hybrid_live/traces")
$ErrorActionPreference = "Stop"
$chatRoot = Split-Path -Parent $PSScriptRoot
Set-Location $chatRoot
$chatLogDir = Join-Path $chatRoot "output/chat_hybrid_live"
New-Item -ItemType Directory -Force $chatLogDir | Out-Null
$env:AI_CHAT_R2_HYBRID_ENABLED = "true"
$env:AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED = "true"
$env:AI_CHAT_LOCAL_FIXTURES = "false"
$env:AI_CHAT_EMBEDDING_URL = "http://127.0.0.1:8011"
try { $encoderHealth = Invoke-RestMethod "$env:AI_CHAT_EMBEDDING_URL/health" -TimeoutSec 2 }
catch { $encoderHealth = $null }
if (-not $encoderHealth) {
    $encoderPython = Join-Path $chatRoot ".local-run/embedding-runtime/Scripts/python.exe"
    if (-not (Test-Path -LiteralPath $encoderPython)) { throw "Missing isolated embedding runtime. See docs/CHAT_HYBRID_LOCAL.md." }
    Start-Process -FilePath $encoderPython -ArgumentList 'scripts/serve_chat_embeddings.py' -WorkingDirectory $chatRoot -WindowStyle Hidden -RedirectStandardOutput "$chatLogDir/encoder.stdout.log" -RedirectStandardError "$chatLogDir/encoder.stderr.log"
    $encoderDeadline = (Get-Date).AddSeconds(60)
    while (-not $encoderHealth -and (Get-Date) -lt $encoderDeadline) {
        Start-Sleep -Seconds 2
        try { $encoderHealth = Invoke-RestMethod "$env:AI_CHAT_EMBEDDING_URL/health" -TimeoutSec 2 }
        catch { $encoderHealth = $null }
    }
    if (-not $encoderHealth) { throw "Embedding worker failed to become ready. See $chatLogDir/encoder.stderr.log" }
}
# The diagnostics server verifies the active DB index and encoder contract.
& .venv/Scripts/python.exe -X utf8 scripts/serve_investor_diagnostics.py --port $Port --trace-dir $TraceDir
