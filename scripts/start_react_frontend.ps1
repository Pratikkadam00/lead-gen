param(
    [int]$Port = 5173,
    [string]$BackendUrl = "http://127.0.0.1:8000",
    [ValidateSet("preview", "dev")]
    [string]$Mode = "preview"
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$FrontendRoot = Join-Path $ProjectRoot "frontend"
$RunDir = Join-Path $ProjectRoot ".run"
$LogPath = Join-Path $RunDir "react_frontend.log"
$ErrPath = Join-Path $RunDir "react_frontend.err.log"
$PidPath = Join-Path $RunDir "react_frontend.pid"
$PortPath = Join-Path $RunDir "react_frontend.port"
$processPath = [System.Environment]::GetEnvironmentVariable("Path", "Process")
if ($processPath) {
    [System.Environment]::SetEnvironmentVariable("PATH", $null, "Process")
    [System.Environment]::SetEnvironmentVariable("Path", $processPath, "Process")
}

if (!(Test-Path $FrontendRoot)) {
    Write-Error "frontend folder not found. Run this from the project root."
    exit 1
}

if (!(Test-Path (Join-Path $FrontendRoot "node_modules"))) {
    Write-Error "frontend node_modules not found. Run: cd frontend; npm.cmd install"
    exit 1
}

New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
$env:VITE_API_BASE_URL = $BackendUrl

$commandArgs = @("run", "preview", "--", "--host", "127.0.0.1", "--port", "$Port")
if ($Mode -eq "preview") {
    Push-Location $FrontendRoot
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) {
            Write-Error "React dashboard build failed."
            exit $LASTEXITCODE
        }
    }
    finally {
        Pop-Location
    }
} else {
    $commandArgs = @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$Port")
}

$process = Start-Process -FilePath "npm.cmd" `
    -ArgumentList $commandArgs `
    -WorkingDirectory $FrontendRoot `
    -RedirectStandardOutput $LogPath `
    -RedirectStandardError $ErrPath `
    -WindowStyle Hidden `
    -PassThru

Set-Content -Path $PidPath -Value $process.Id
Set-Content -Path $PortPath -Value $Port

Write-Host "React dashboard starting on http://127.0.0.1:$Port ($Mode mode)"
Write-Host "FastAPI backend expected at $BackendUrl"
Write-Host "Logs: $LogPath and $ErrPath"
