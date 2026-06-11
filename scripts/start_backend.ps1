param(
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot
$processPath = [System.Environment]::GetEnvironmentVariable("Path", "Process")
if ($processPath) {
    [System.Environment]::SetEnvironmentVariable("PATH", $null, "Process")
    [System.Environment]::SetEnvironmentVariable("Path", $processPath, "Process")
}

$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Missing .venv. Run scripts/setup.ps1 first."
}

New-Item -ItemType Directory -Force -Path ".run" | Out-Null
$logPath = Join-Path $ProjectRoot ".run\backend.log"
$errPath = Join-Path $ProjectRoot ".run\backend.err.log"
$pidPath = Join-Path $ProjectRoot ".run\backend.pid"
$portPath = Join-Path $ProjectRoot ".run\backend.port"
$arguments = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
$process = Start-Process -FilePath $venvPython -ArgumentList $arguments -WorkingDirectory $ProjectRoot -RedirectStandardOutput $logPath -RedirectStandardError $errPath -WindowStyle Hidden -PassThru
$process.Id | Set-Content $pidPath
$Port | Set-Content $portPath
Start-Sleep -Milliseconds 800
$line = netstat -ano | Select-String ":$Port\s+.*LISTENING" | Select-Object -First 1
if ($line) {
    $parts = ($line.ToString() -split "\s+") | Where-Object { $_ }
    if ($parts.Count -ge 5) {
        $parts[-1] | Set-Content $pidPath
    }
}

Write-Host "Backend starting on http://127.0.0.1:$Port"
Write-Host "PID: $(Get-Content $pidPath)"
Write-Host "Log: $logPath"
Write-Host "Error log: $errPath"
