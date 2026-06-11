param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

$python = Get-Command python -ErrorAction SilentlyContinue
if ($python -and ($python.Source -notmatch "WindowsApps")) {
    $pythonExe = $python.Source
} else {
    $candidateRoots = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python"),
        "C:\Program Files"
    )
    $pythonExe = $null
    foreach ($root in $candidateRoots) {
        if (Test-Path $root) {
            $candidate = Get-ChildItem -Path $root -Recurse -Filter python.exe -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match "Python3(10|11|12|13)" } |
                Select-Object -First 1
            if ($candidate) {
                $pythonExe = $candidate.FullName
                break
            }
        }
    }
    if (-not $pythonExe) {
        throw "Python 3.10+ is required but was not found. Install Python, reopen PowerShell, then run scripts/setup.ps1 again."
    }
}

if (-not (Test-Path ".venv")) {
    & $pythonExe -m venv .venv
}

$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw ".venv exists but .venv\Scripts\python.exe is missing. Run: powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1"
}

try {
    & $venvPython --version | Out-Null
} catch {
    throw ".venv appears broken because its Python launcher cannot run. Run: powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1"
}
if ($LASTEXITCODE -ne 0) {
    throw ".venv appears broken because its Python launcher returned exit code $LASTEXITCODE. Run: powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1"
}

& $venvPython -m pip install --upgrade pip

if (-not $SkipInstall) {
    & $venvPython -m pip install -r requirements.txt
}

Write-Host "Setup complete. Virtual environment: $venvPython"
