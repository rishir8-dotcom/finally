# Stop FinAlly (Windows PowerShell). Safe to run repeatedly.
# The finally-data volume is NOT removed, so your portfolio persists.
# "Continue": native docker calls writing to stderr must not throw in Windows PowerShell 5.1;
# exit codes are checked explicitly instead.
$ErrorActionPreference = "Continue"
$Container = "finally"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "docker is not installed."
    exit 1
}

docker container inspect $Container *> $null
if ($LASTEXITCODE -eq 0) {
    docker rm -f $Container | Out-Null
    Write-Host "FinAlly stopped. (Data kept in Docker volume 'finally-data'.)"
} else {
    Write-Host "FinAlly is not running."
}
