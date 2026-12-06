# Start FinAlly in Docker (Windows PowerShell). Safe to run repeatedly.
#
# Usage: .\scripts\start_windows.ps1 [-Build] [-NoOpen]
#   -Build   rebuild the image even if it already exists
#   -NoOpen  don't open the browser
#
# Env overrides: FINALLY_PORT (default 8000)
param(
    [switch]$Build,
    [switch]$NoOpen
)

# "Continue": native docker calls writing to stderr must not throw in Windows PowerShell 5.1;
# exit codes are checked explicitly instead.
$ErrorActionPreference = "Continue"

$Image = "finally:latest"
$Container = "finally"
$Volume = "finally-data"
$Port = if ($env:FINALLY_PORT) { $env:FINALLY_PORT } else { "8000" }
$Url = "http://localhost:$Port"
$Root = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "docker is not installed (https://docs.docker.com/get-docker/)."
    exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Error "The Docker daemon is not running. Start Docker Desktop and try again."
    exit 1
}

docker image inspect $Image *> $null
$ImageExists = ($LASTEXITCODE -eq 0)
if ($Build -or -not $ImageExists) {
    Write-Host "Building $Image ..."
    docker build -t $Image $Root
    if ($LASTEXITCODE -ne 0) { Write-Error "docker build failed."; exit 1 }
    $Build = $true
}

$Running = (docker inspect -f '{{.State.Running}}' $Container 2>$null)
if (-not $Build -and $Running -eq "true") {
    Write-Host "FinAlly is already running at $Url"
    exit 0
}

# Replace any old/stopped container (the volume — and your data — is kept).
docker rm -f $Container *> $null

$RunArgs = @("run", "-d", "--name", $Container, "-p", "${Port}:8000", "-v", "${Volume}:/app/db", "--restart", "unless-stopped")
$EnvFile = Join-Path $Root ".env"
if (Test-Path $EnvFile) {
    $RunArgs += @("--env-file", $EnvFile)
} else {
    Write-Warning "No .env file found - starting with defaults (simulated market data)."
    Write-Warning "AI chat needs ANTHROPIC_API_KEY; copy .env.example to .env and set it."
}
$RunArgs += $Image

docker @RunArgs | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Error "docker run failed."; exit 1 }

Write-Host -NoNewline "Waiting for FinAlly to become healthy"
$Healthy = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "$Url/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) { $Healthy = $true; break }
    } catch { }
    if ((docker inspect -f '{{.State.Running}}' $Container 2>$null) -ne "true") {
        Write-Host ""
        docker logs --tail 50 $Container
        Write-Error "Container exited."
        exit 1
    }
    Write-Host -NoNewline "."
    Start-Sleep -Seconds 1
}
Write-Host $(if ($Healthy) { " ok" } else { "" })

Write-Host "FinAlly is running at $Url"
Write-Host "Stop it with: .\scripts\stop_windows.ps1"

if (-not $NoOpen) {
    Start-Process $Url
}
