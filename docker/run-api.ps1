# Windows PowerShell — start the REST API in Docker
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Docker is not installed. Install Docker Desktop for Windows:"
    Write-Host "  https://docs.docker.com/desktop/setup/install/windows-install/"
    exit 1
}

New-Item -ItemType Directory -Force -Path "data\resumes", "data\logs", "resume" | Out-Null

$Port = if ($env:HCM_API_PORT) { $env:HCM_API_PORT } else { "8080" }

Write-Host "Building image..."
docker compose build api

Write-Host "Initializing config and resume templates..."
docker compose --profile tools run --rm init

Write-Host "Starting API on http://localhost:$Port"
docker compose up api -d

Write-Host ""
Write-Host "Ready!"
Write-Host "  Health:  curl http://localhost:$Port/health"
Write-Host "  Docs:    http://localhost:$Port/docs"
Write-Host "  Logs:    docker compose logs -f api"
Write-Host "  Stop:    docker compose down"
Write-Host ""
Write-Host 'Run pipeline (PowerShell):'
Write-Host @"
  Invoke-RestMethod -Method POST `
    -Uri "http://localhost:$Port/api/v1/pipeline" `
    -ContentType "application/json" `
    -Body '{"steps":{"fetch":true,"prepare_resumes":true,"apply":true}}'
"@