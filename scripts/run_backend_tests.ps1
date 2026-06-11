param(
    [switch]$VerboseOutput
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$TmpDir = Join-Path $ProjectRoot ".tmp\backend-tests"
$PytestBaseTemp = Join-Path $TmpDir "pytest"

New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null
$env:TMP = $TmpDir
$env:TEMP = $TmpDir
$env:PYTHONPYCACHEPREFIX = Join-Path $TmpDir "pycache"

Write-Host "Backend test runner"
Write-Host "Project: $ProjectRoot"
Write-Host "Temp: $TmpDir"

if (-not (Test-Path $Python)) {
    Write-Host "FAIL: .venv Python was not found at $Python" -ForegroundColor Red
    Write-Host "Run scripts\recreate_venv.ps1 first, then rerun this backend test script."
    exit 1
}

function Invoke-TestStep {
    param(
        [string]$Name,
        [string[]]$Arguments
    )

    Write-Host ""
    Write-Host "Running $Name..." -ForegroundColor Cyan
    $output = New-Object System.Collections.Generic.List[string]
    & $Python @Arguments 2>&1 | ForEach-Object {
        $line = "$_"
        $output.Add($line)
        if ($VerboseOutput) {
            Write-Host $line
        }
    }
    $exitCode = $LASTEXITCODE
    if (-not $VerboseOutput) {
        $output | Select-Object -Last 20 | ForEach-Object { Write-Host $_ }
    }
    if ($exitCode -ne 0) {
        Write-Host "$Name result: FAIL" -ForegroundColor Red
        exit $exitCode
    }
    Write-Host "$Name result: PASS" -ForegroundColor Green
    return ($output -join "`n")
}

$systemOutput = Invoke-TestStep -Name "test_system.py" -Arguments @("test_system.py")
$pytestOutput = Invoke-TestStep -Name "pytest" -Arguments @("-m", "pytest", "-q", "--basetemp", $PytestBaseTemp)

$pytestSummary = ""
if ($pytestOutput -match "([0-9]+ passed(?:, [0-9]+ warnings?)?)") {
    $pytestSummary = $Matches[1]
}

Write-Host ""
Write-Host "Backend test summary" -ForegroundColor Cyan
Write-Host "test_system result: PASS"
Write-Host "pytest result: PASS"
if ($pytestSummary) {
    Write-Host "pytest total: $pytestSummary"
}
Write-Host "PASS: backend reliability suite completed."
