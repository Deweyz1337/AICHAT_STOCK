param(
    [int]$BackendPort = 8009,
    [int]$FrontendPort = 5179,
    [int]$EncoderPort = 8011
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendRoot = Join-Path $RepoRoot "backend"
$FrontendRoot = Join-Path $RepoRoot "frontend"
$ViteEntry = Join-Path $FrontendRoot "node_modules\vite\bin\vite.js"
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$EncoderPython = Join-Path $RepoRoot ".local-run\embedding-runtime\Scripts\python.exe"
$ModelCache = Join-Path $RepoRoot ".local-run\embedding-model-cache"
$SnapshotDb = Join-Path $RepoRoot "output\r3_g2_ui_20261005\chat-g2-test.sqlite3"
$RunRoot = Join-Path $RepoRoot "output\r3_g2_ui_20261005"
$LogRoot = Join-Path $RunRoot "resume_logs"
$StatePath = Join-Path $RunRoot "local_process_state.json"
$null = New-Item -ItemType Directory -Path $LogRoot -Force

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "The repository Python runtime is missing: $Python"
}
if (-not (Test-Path -LiteralPath $SnapshotDb -PathType Leaf)) {
    throw "The existing G2 SQLite snapshot database is missing: $SnapshotDb. It was not created or restored by this script."
}
$EncoderHealthUrl = "http://127.0.0.1:$EncoderPort/health"
$BackendHealthUrl = "http://127.0.0.1:$BackendPort/api/v2/ai/chat/capabilities"
$FrontendHealthUrl = "http://127.0.0.1:$FrontendPort/ai"

$Services = @(
    [pscustomobject]@{
        Name = "encoder"; Port = $EncoderPort; HealthUrl = $EncoderHealthUrl; TimeoutSeconds = 90
        Stdout = Join-Path $LogRoot "encoder.stdout.log"; Stderr = Join-Path $LogRoot "encoder.stderr.log"
    },
    [pscustomobject]@{
        Name = "backend"; Port = $BackendPort; HealthUrl = $BackendHealthUrl; TimeoutSeconds = 35
        Stdout = Join-Path $LogRoot "backend.stdout.log"; Stderr = Join-Path $LogRoot "backend.stderr.log"
    },
    [pscustomobject]@{
        Name = "frontend"; Port = $FrontendPort; HealthUrl = $FrontendHealthUrl; TimeoutSeconds = 35
        Stdout = Join-Path $LogRoot "frontend.stdout.log"; Stderr = Join-Path $LogRoot "frontend.stderr.log"
    }
)

$script:LastHealthDetail = "not checked"
$script:ProcessState = [ordered]@{
    schema = "g2-chat-local-process-state/v1"
    started_at_utc = [DateTime]::UtcNow.ToString("o")
    repository_root = $RepoRoot
    requested_profile = "config.settings_chat_g2_test"
    requested_flags = [ordered]@{
        AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED = "false"
        AI_CHAT_R2_HYBRID_ENABLED = "false"
        AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED = "true"
    }
    existing_snapshot_database = $SnapshotDb
    service_urls = [ordered]@{
        backend = $BackendHealthUrl
        frontend = "http://127.0.0.1:$FrontendPort/ai"
        encoder = $EncoderHealthUrl
    }
    services = [ordered]@{}
    status = "preflight"
}

function Save-ProcessState {
    $script:ProcessState.updated_at_utc = [DateTime]::UtcNow.ToString("o")
    $script:ProcessState | ConvertTo-Json -Depth 8 |
        Set-Content -LiteralPath $StatePath -Encoding utf8
}

function Test-PortListening([int]$Port) {
    $Client = [System.Net.Sockets.TcpClient]::new()
    try {
        $Connect = $Client.ConnectAsync("127.0.0.1", $Port)
        return ($Connect.Wait(800) -and $Client.Connected)
    } catch {
        return $false
    } finally {
        $Client.Dispose()
    }
}

function Get-ListenerPid([int]$Port) {
    try {
        $Connection = Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $Port -State Listen -ErrorAction Stop |
            Select-Object -First 1
        return [int]$Connection.OwningProcess
    } catch {
        return $null
    }
}

function Test-ServiceHealthy($Service) {
    try {
        if ($Service.Name -eq "encoder") {
            $Response = Invoke-RestMethod -Uri $Service.HealthUrl -TimeoutSec 3
            $Healthy = (
                $Response.model_id -eq "BAAI/bge-m3" -and
                $Response.revision -eq "5617a9f61b028005a4858fdac845db406aefb181" -and
                [int]$Response.dimension -eq 1024
            )
            $script:LastHealthDetail = if ($Healthy) { "encoder model contract matched" } else { "encoder health contract mismatch" }
            return $Healthy
        }

        $Response = Invoke-WebRequest -Uri $Service.HealthUrl -TimeoutSec 3 -UseBasicParsing
        $Healthy = [int]$Response.StatusCode -eq 200
        if ($Service.Name -eq "backend") {
            try {
                $Payload = $Response.Content | ConvertFrom-Json -ErrorAction Stop
                $Capabilities = @($Payload.capabilities)
                $SchemaValid = (
                    $Payload.version -eq "capability_catalog.v1" -and
                    $Capabilities.Count -gt 0 -and
                    @($Capabilities | Where-Object {
                        [string]::IsNullOrWhiteSpace([string]$_.capability_id) -or
                        [string]::IsNullOrWhiteSpace([string]$_.status)
                    }).Count -eq 0
                )
                $Healthy = $Healthy -and $SchemaValid
                $script:LastHealthDetail = if ($Healthy) {
                    "capability_catalog.v1 schema matched ($($Capabilities.Count) capabilities)"
                } else {
                    "capabilities endpoint did not match capability_catalog.v1 schema"
                }
            } catch {
                $Healthy = $false
                $script:LastHealthDetail = "capabilities JSON/schema invalid: $($_.Exception.Message)"
            }
            return $Healthy
        }
        if ($Service.Name -eq "frontend") {
            $Healthy = $Healthy -and $Response.Content.Contains('<div id="root"></div>') -and
                $Response.Content.Contains("/src/main.tsx")
        }
        $script:LastHealthDetail = "HTTP $($Response.StatusCode)"
        return $Healthy
    } catch {
        $script:LastHealthDetail = $_.Exception.Message
        return $false
    }
}

function Set-ChildEnvironment([hashtable]$Values, [scriptblock]$StartAction) {
    $Previous = @{}
    foreach ($Name in $Values.Keys) {
        $Item = Get-Item -LiteralPath "Env:$Name" -ErrorAction SilentlyContinue
        $Previous[$Name] = if ($Item) { [string]$Item.Value } else { $null }
        Set-Item -LiteralPath "Env:$Name" -Value ([string]$Values[$Name])
    }
    try {
        return & $StartAction
    } finally {
        foreach ($Name in $Values.Keys) {
            if ($null -eq $Previous[$Name]) {
                Remove-Item -LiteralPath "Env:$Name" -ErrorAction SilentlyContinue
            } else {
                Set-Item -LiteralPath "Env:$Name" -Value $Previous[$Name]
            }
        }
    }
}

function Start-HiddenService($Service) {
    $WorkingDirectory = $RepoRoot
    $FilePath = $Python
    $Arguments = @()
    $Environment = @{}

    switch ($Service.Name) {
        "encoder" {
            if (-not (Test-Path -LiteralPath $EncoderPython -PathType Leaf)) {
                throw "Cached encoder runtime is missing: $EncoderPython"
            }
            if (-not (Test-Path -LiteralPath $ModelCache -PathType Container)) {
                throw "Cached encoder model directory is missing: $ModelCache. This script will not download a model."
            }
            $FilePath = $EncoderPython
            $Arguments = @(
                "-X", "utf8", "-B", "scripts/serve_chat_embeddings.py",
                "--port", [string]$EncoderPort, "--model-cache", $ModelCache
            )
            $Environment = @{
                HF_HUB_OFFLINE = "1"
                HF_HUB_DISABLE_TELEMETRY = "1"
                TOKENIZERS_PARALLELISM = "false"
                HF_HOME = $ModelCache
                TRANSFORMERS_CACHE = $ModelCache
            }
        }
        "backend" {
            $WorkingDirectory = $BackendRoot
            $Arguments = @(
                "-X", "utf8", "-B", "-m", "uvicorn", "config.asgi_chat:application",
                "--host", "127.0.0.1", "--port", [string]$BackendPort
            )
            $Environment = @{
                DJANGO_SETTINGS_MODULE = "config.settings_chat_g2_test"
                AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED = "false"
                AI_CHAT_R2_HYBRID_ENABLED = "false"
                AI_CHAT_EMBEDDING_URL = "http://127.0.0.1:$EncoderPort"
            }
        }
        "frontend" {
            if (-not (Test-Path -LiteralPath $ViteEntry -PathType Leaf)) {
                throw "Frontend dependencies are missing. This script will not install packages."
            }
            $NodeCommand = Get-Command "node.exe" -ErrorAction SilentlyContinue
            if (-not $NodeCommand) {
                throw "node.exe was not found on PATH. This script will not install packages."
            }
            $WorkingDirectory = $FrontendRoot
            $FilePath = $NodeCommand.Source
            $Arguments = @($ViteEntry, "--host", "127.0.0.1", "--port", [string]$FrontendPort, "--strictPort")
            $Environment = @{
                VITE_CHAT_PROXY = "1"
                VITE_CHAT_TARGET = "http://127.0.0.1:$BackendPort"
            }
        }
        default { throw "Unknown local service: $($Service.Name)" }
    }

    $StartAction = {
        Start-Process -FilePath $FilePath -ArgumentList $Arguments -WorkingDirectory $WorkingDirectory `
            -WindowStyle Hidden -RedirectStandardOutput $Service.Stdout -RedirectStandardError $Service.Stderr -PassThru
    }.GetNewClosure()
    return Set-ChildEnvironment $Environment $StartAction
}

try {
    # Preflight every occupied port before starting anything. Healthy processes
    # are reused; an occupied but unhealthy port stops the script without killing it.
    foreach ($Service in $Services) {
        $Healthy = Test-ServiceHealthy $Service
        if ($Healthy) {
            $script:ProcessState.services[$Service.Name] = [ordered]@{
                status = "reused_healthy"
                port = $Service.Port
                pid = Get-ListenerPid $Service.Port
                health_url = $Service.HealthUrl
                stdout_log = $null
                stderr_log = $null
                log_note = "reused process; logs are not managed by this launcher"
                launch_configuration_applied = $false
                configuration_note = "existing process reused; requested profile and flags were not applied to it"
            }
        } elseif (Test-PortListening $Service.Port) {
            throw "Port $($Service.Port) is occupied, but $($Service.Name) did not pass its health check ($script:LastHealthDetail). No process was started or stopped."
        } else {
            $script:ProcessState.services[$Service.Name] = [ordered]@{
                status = "ready_to_start"
                port = $Service.Port
                pid = $null
                health_url = $Service.HealthUrl
                stdout_log = $Service.Stdout
                stderr_log = $Service.Stderr
                launch_configuration_applied = $false
            }
        }
    }
    Save-ProcessState

    foreach ($Service in $Services) {
        if ($script:ProcessState.services[$Service.Name].status -eq "reused_healthy") {
            continue
        }
        $Process = Start-HiddenService $Service
        $script:ProcessState.services[$Service.Name].status = "started_waiting_for_health"
        $script:ProcessState.services[$Service.Name].pid = $Process.Id
        $script:ProcessState.services[$Service.Name].launch_configuration_applied = $true
        Save-ProcessState

        $Deadline = [DateTime]::UtcNow.AddSeconds($Service.TimeoutSeconds)
        $Healthy = $false
        while ([DateTime]::UtcNow -lt $Deadline) {
            if (Test-ServiceHealthy $Service) {
                $Healthy = $true
                break
            }
            Start-Sleep -Seconds 2
        }
        if (-not $Healthy) {
            $script:ProcessState.services[$Service.Name].status = "started_but_unhealthy"
            $script:ProcessState.services[$Service.Name].health_error = $script:LastHealthDetail
            Save-ProcessState
            throw "$($Service.Name) did not become healthy within $($Service.TimeoutSeconds) seconds. See $($Service.Stderr). No process was killed."
        }
        $script:ProcessState.services[$Service.Name].status = "started_healthy"
        Save-ProcessState
    }

    $script:ProcessState.status = "ready"
    Save-ProcessState
    Write-Host "Chat UI: http://127.0.0.1:$FrontendPort/ai"
    Write-Host "Backend: http://127.0.0.1:$BackendPort/api/v2/ai/chat/capabilities"
    Write-Host "Encoder: $EncoderHealthUrl"
    Write-Host "Process manifest: $StatePath"
} catch {
    $script:ProcessState.status = "failed"
    $script:ProcessState.error = $_.Exception.Message
    Save-ProcessState
    throw
}
