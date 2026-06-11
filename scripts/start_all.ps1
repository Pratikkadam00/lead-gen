param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 8501
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

& "$PSScriptRoot\setup.ps1"
& "$PSScriptRoot\start_backend.ps1" -Port $BackendPort

$backendUrl = "http://127.0.0.1:$BackendPort"
for ($i = 0; $i -lt 20; $i++) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing "$backendUrl/health" -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}

& "$PSScriptRoot\start_frontend.ps1" -Port $FrontendPort -BackendUrl $backendUrl

Write-Host ""
Write-Host "Local system is starting:"
Write-Host "Backend:  $backendUrl"
Write-Host "Frontend: http://127.0.0.1:$FrontendPort"
Write-Host "Logs:     .run\backend*.log and .run\frontend*.log"
